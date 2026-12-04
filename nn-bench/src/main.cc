// Mide el tiempo de inferencia de varios modelos MobileNet 96x96 RGB int8 en la ESP32-CAM.
// Prueba cada modelo con el arena en RAM interna (rápida) y en PSRAM (grande pero lenta).
#include <cstdio>
#include <cstring>

#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/schema/schema_generated.h"

#define EMBED(name)                                                   \
  extern const uint8_t name##_start[] asm("_binary_" #name "_start"); \
  extern const uint8_t name##_end[] asm("_binary_" #name "_end");
EMBED(v1_025_tflite)
EMBED(v1_050_tflite)
EMBED(v2_035_tflite)

struct Model { const char *name; const uint8_t *data; const uint8_t *end; };
static const Model kModels[] = {
    {"MobileNetV1 alpha 0.25", v1_025_tflite_start, v1_025_tflite_end},
    {"MobileNetV1 alpha 0.50", v1_050_tflite_start, v1_050_tflite_end},
    {"MobileNetV2 alpha 0.35", v2_035_tflite_start, v2_035_tflite_end},
};

constexpr size_t kInternalArena = 120 * 1024;
constexpr size_t kPsramArena = 1024 * 1024;
constexpr int kRuns = 5;

static void bench(const Model &m, bool psram) {
  const size_t size = psram ? kPsramArena : kInternalArena;
  uint8_t *arena = (uint8_t *)heap_caps_malloc(size, psram ? MALLOC_CAP_SPIRAM : (MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
  if (!arena) { printf("  %-6s: sin memoria para el arena (%u KB)\n", psram ? "PSRAM" : "RAM", size / 1024); return; }

  const tflite::Model *model = tflite::GetModel(m.data);
  static tflite::MicroMutableOpResolver<12> resolver;
  static bool init = false;
  if (!init) {
    resolver.AddConv2D(); resolver.AddDepthwiseConv2D(); resolver.AddPad(); resolver.AddAdd();
    resolver.AddMean(); resolver.AddAveragePool2D(); resolver.AddReshape(); resolver.AddFullyConnected();
    resolver.AddSoftmax(); resolver.AddQuantize(); resolver.AddDequantize(); resolver.AddRelu6();
    init = true;
  }
  {
    tflite::MicroInterpreter interp(model, resolver, arena, size);
    if (interp.AllocateTensors() != kTfLiteOk) {
      printf("  %-6s: no cabe (arena %u KB)\n", psram ? "PSRAM" : "RAM", size / 1024);
    } else {
      TfLiteTensor *in = interp.input(0);
      for (size_t i = 0; i < in->bytes; i++) in->data.int8[i] = (int8_t)((i * 37) & 0xff);
      interp.Invoke();  // calentamiento
      int64_t t0 = esp_timer_get_time();
      for (int r = 0; r < kRuns; r++) interp.Invoke();
      int64_t us = (esp_timer_get_time() - t0) / kRuns;
      TfLiteTensor *out = interp.output(0);
      printf("  %-6s: %5lld ms por inferencia | arena usado %u KB | salida %d,%d,%d\n",
             psram ? "PSRAM" : "RAM", us / 1000, interp.arena_used_bytes() / 1024,
             out->data.int8[0], out->data.int8[1], out->data.int8[2]);
    }
  }
  heap_caps_free(arena);
}

extern "C" void app_main(void) {
  vTaskDelay(pdMS_TO_TICKS(1500));
  printf("\n=== nn-bench: MobileNet 96x96x3 int8, %d corridas ===\n", kRuns);
  printf("RAM interna libre: %u KB (mayor bloque %u KB) | PSRAM libre: %u KB\n",
         heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024,
         heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) / 1024,
         heap_caps_get_free_size(MALLOC_CAP_SPIRAM) / 1024);
  for (const auto &m : kModels) {
    printf("%s (%u KB de modelo)\n", m.name, (unsigned)((m.end - m.data) / 1024));
    bench(m, false);
    bench(m, true);
  }
  printf("=== fin ===\n");
  while (true) vTaskDelay(pdMS_TO_TICKS(10000));
}
