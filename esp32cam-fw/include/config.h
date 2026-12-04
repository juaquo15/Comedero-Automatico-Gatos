#pragma once

// --- Servo (MG90S en GPIO14) ---
// Ángulos medidos con uno-servo-test. CAMBIAR tras calibrar con la tapa montada.
constexpr int SERVO_PIN = 14;
constexpr int ANGLE_CLOSED = 10;
constexpr int ANGLE_OPEN = 100;
constexpr int PULSE_MIN_US = 500;   // mismos valores que en uno-servo-test
constexpr int PULSE_MAX_US = 2400;
constexpr unsigned STEP_MS = 15;     // 1° cada 15 ms: ~1.4 s para 90°, picos de corriente bajos
constexpr unsigned HOLD_MS = 400;    // tiempo con pulso tras llegar, antes de soltar
constexpr bool DETACH_WHEN_IDLE = true;  // soltar el servo en reposo (sin temblores, menos consumo)

// --- Cámara ---
// FRAMESIZE_VGA (640x480) es un buen equilibrio; SVGA/XGA si quieres más detalle.
#define CAM_FRAMESIZE FRAMESIZE_VGA
constexpr int CAM_JPEG_QUALITY = 12;  // 10-63, menor = mejor calidad

constexpr const char *HOSTNAME = "comedero";
