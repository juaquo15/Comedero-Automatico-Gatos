// Calibración del MG90S en el pin 9 del UNO.
// Comandos por serial (115200, terminados en Enter):
//   a<ángulo>  mueve al ángulo (0-180), p. ej. a90
//   s<ángulo>  igual, pero despacio (1° cada 15 ms), como hará la ESP32-CAM
//   d          suelta el servo (sin pulso, deja de hacer fuerza)
//   ?          muestra el ángulo actual
#include <Arduino.h>
#include <Servo.h>

const uint8_t SERVO_PIN = 9;
// Pulsos mín/máx del MG90S. Si a 0° o 180° zumba contra el tope, acércalos (p. ej. 600/2300).
const int PULSE_MIN_US = 500;
const int PULSE_MAX_US = 2400;
const uint8_t SLOW_STEP_MS = 15;

Servo servo;
int current = 90;

void ensureAttached() {
  if (!servo.attached()) servo.attach(SERVO_PIN, PULSE_MIN_US, PULSE_MAX_US);
}

void moveTo(int target, bool slow) {
  ensureAttached();
  if (!slow) {
    servo.write(target);
  } else {
    int step = target > current ? 1 : -1;
    for (int a = current; a != target; a += step) {
      servo.write(a);
      delay(SLOW_STEP_MS);
    }
    servo.write(target);
  }
  current = target;
  Serial.print(F("Ángulo: "));
  Serial.print(current);
  Serial.print(F("  (pulso "));
  Serial.print(servo.readMicroseconds());
  Serial.println(F(" us)"));
}

void handle(String line) {
  line.trim();
  if (line.length() == 0) return;
  char cmd = line.charAt(0);

  if (cmd == '?') {
    Serial.print(F("Ángulo actual: "));
    Serial.print(current);
    Serial.println(servo.attached() ? F("") : F(" (suelto)"));
    return;
  }
  if (cmd == 'd') {
    servo.detach();
    Serial.println(F("Servo suelto"));
    return;
  }
  if ((cmd == 'a' || cmd == 's') && line.length() > 1) {
    String num = line.substring(1);
    num.trim();
    int angle = num.toInt();
    // toInt() devuelve 0 si no es un número: solo aceptamos 0 si se escribió "0"
    if ((angle == 0 && num != "0") || angle < 0 || angle > 180) {
      Serial.println(F("Ángulo inválido: usa 0-180, p. ej. a90"));
      return;
    }
    moveTo(angle, cmd == 's');
    return;
  }
  Serial.println(F("Comandos: a<0-180>, s<0-180>, d, ?"));
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  // Arranca en 90° sin mover bruscamente: write antes de attach evita el salto a la posición por defecto
  servo.write(current);
  servo.attach(SERVO_PIN, PULSE_MIN_US, PULSE_MAX_US);
  Serial.println(F("Calibración MG90S lista. Comandos: a<0-180>, s<0-180>, d, ?"));
}

void loop() {
  if (Serial.available()) handle(Serial.readStringUntil('\n'));
}
