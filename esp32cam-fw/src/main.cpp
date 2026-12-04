// Firmware de la tapa del comedero (ESP32-CAM AI-Thinker).
// HTTP: /capture (JPEG), /open, /close, /status (JSON).
#include <Arduino.h>
#include <ESP32Servo.h>
#include <ESPmDNS.h>
#include <WebServer.h>
#include <WiFi.h>

#include "esp_camera.h"
#include "config.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Falta include/secrets.h: copia include/secrets.example.h y pon tu WiFi"
#endif

// Pines de la cámara del AI-Thinker
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22
#define FLASH_LED_PIN 4

WebServer server(80);
Servo servo;

int currentAngle = ANGLE_CLOSED;
int targetAngle = ANGLE_CLOSED;
unsigned long lastStepAt = 0;
unsigned long arrivedAt = 0;
bool cameraOk = false;

bool initCamera() {
  camera_config_t c = {};
  // La cámara genera XCLK con LEDC timer 0 / canal 0; el servo usa el timer 1 (ver setup)
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM;
  c.pin_d1 = Y3_GPIO_NUM;
  c.pin_d2 = Y4_GPIO_NUM;
  c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM;
  c.pin_d5 = Y7_GPIO_NUM;
  c.pin_d6 = Y8_GPIO_NUM;
  c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM;
  c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM;
  c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM;
  c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM;
  c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = CAM_FRAMESIZE;
  c.jpeg_quality = CAM_JPEG_QUALITY;
  if (psramFound()) {
    c.fb_count = 2;
    c.fb_location = CAMERA_FB_IN_PSRAM;
    c.grab_mode = CAMERA_GRAB_LATEST;  // /capture devuelve una foto reciente, no una vieja del búfer
  } else {
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_DRAM;
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
    if (c.frame_size > FRAMESIZE_SVGA) c.frame_size = FRAMESIZE_SVGA;
  }
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("Error al iniciar la cámara: 0x%x\n", err);
    return false;
  }
  return true;
}

bool moving() { return currentAngle != targetAngle; }

const char *stateName() {
  if (moving()) return targetAngle == ANGLE_OPEN ? "abriendo" : "cerrando";
  if (currentAngle == ANGLE_OPEN) return "abierta";
  if (currentAngle == ANGLE_CLOSED) return "cerrada";
  return "intermedia";
}

void startMove(int angle) {
  targetAngle = angle;
  if (!moving()) return;
  if (!servo.attached()) {
    // ESP32Servo arranca cada attach en 1500 us (90°): escribir enseguida la última posición conocida
    servo.attach(SERVO_PIN, PULSE_MIN_US, PULSE_MAX_US);
    servo.write(currentAngle);
  }
  lastStepAt = millis();
}

// Avanza 1° cada STEP_MS sin bloquear el servidor; suelta el servo al terminar
void updateServo() {
  unsigned long now = millis();
  if (moving()) {
    if (now - lastStepAt >= STEP_MS) {
      lastStepAt = now;
      currentAngle += targetAngle > currentAngle ? 1 : -1;
      servo.write(currentAngle);
      if (!moving()) arrivedAt = now;
    }
  } else if (DETACH_WHEN_IDLE && servo.attached() && now - arrivedAt >= HOLD_MS) {
    servo.detach();
  }
}

void sendStatus(int code = 200) {
  char json[256];
  snprintf(json, sizeof json,
           "{\"estado\":\"%s\",\"angulo\":%d,\"objetivo\":%d,\"moviendo\":%s,"
           "\"camara\":%s,\"rssi\":%d,\"uptime_s\":%lu,\"heap_libre\":%lu}",
           stateName(), currentAngle, targetAngle, moving() ? "true" : "false",
           cameraOk ? "true" : "false", WiFi.RSSI(), (unsigned long)(millis() / 1000),
           (unsigned long)ESP.getFreeHeap());
  server.send(code, "application/json", json);
}

void handleCapture() {
  if (!cameraOk) {
    server.send(503, "text/plain", "camara no disponible\n");
    return;
  }
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    server.send(500, "text/plain", "fallo al capturar\n");
    return;
  }
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "image/jpeg", (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(HOSTNAME);
  WiFi.setSleep(false);  // respuesta HTTP más rápida y estable
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("Conectando a %s", WIFI_SSID);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print('.');
  }
  Serial.printf("\nIP: %s  (http://%s.local)\n", WiFi.localIP().toString().c_str(), HOSTNAME);
}

void setup() {
  Serial.begin(115200);
  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  cameraOk = initCamera();
  Serial.println(cameraOk ? "Cámara OK" : "Cámara NO detectada: revisa el cable plano y la alimentación");

  // Reserva solo el timer LEDC 1 para el servo (el 0 es de la cámara)
  ESP32PWM::allocateTimer(1);
  servo.setPeriodHertz(50);
  // Al arrancar la posición real es desconocida: se lleva a cerrada (puede dar un salto una vez)
  servo.attach(SERVO_PIN, PULSE_MIN_US, PULSE_MAX_US);
  servo.write(ANGLE_CLOSED);
  arrivedAt = millis();

  connectWifi();
  MDNS.begin(HOSTNAME);

  server.on("/capture", HTTP_GET, handleCapture);
  server.on("/open", [] { startMove(ANGLE_OPEN); sendStatus(); });
  server.on("/close", [] { startMove(ANGLE_CLOSED); sendStatus(); });
  server.on("/status", HTTP_GET, [] { sendStatus(); });
  server.onNotFound([] { server.send(404, "text/plain", "rutas: /capture /open /close /status\n"); });
  server.begin();
  MDNS.addService("http", "tcp", 80);
}

void loop() {
  server.handleClient();
  updateServo();
  // El core reconecta solo (autoReconnect); llamar a reconnect() mientras conecta solo genera errores
  static bool wasConnected = true;
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected != wasConnected) {
    wasConnected = connected;
    if (connected) Serial.printf("WiFi reconectado: %s\n", WiFi.localIP().toString().c_str());
    else Serial.println("WiFi desconectado, reintentando...");
  }
}
