# Plan: comedero que distingue a Wiwi y Ayaya

**Objetivo:** Wiwi (naranja) y Ayaya (carey) tienen dietas distintas y cada uno se come la comida del otro. Cada uno tendrá su dispensador automático, que ya maneja las porciones y los horarios, y encima una **capota con compuerta** que solo se abre cuando la cámara reconoce al dueño de ese comedero.

## Decisiones tomadas
- **Autónomo (IA en el borde):** la ESP32-CAM reconoce al gato y mueve la compuerta sin depender del PC ni de la WiFi. La WiFi solo sirve para ver eventos, sacar fotos y actualizar el firmware. El PC solo se usa para reunir fotos y entrenar.
- **Cerrada por defecto:** abre al reconocer a su dueño y cierra cuando se va. Los gatos aprenderán a esperar 1–2 s. Un fallo de reconocimiento nunca deja comer al intruso.
- **Mecanismo:** capota fija que encierra el plato y la salida del pienso, con una compuerta curva que gira de lado (eje vertical, servo en el techo).
- **Simulación 3D, guía del mecanismo:** https://juaquo15.github.io/Comedero-Automatico-Gatos/capota-3d.html (copia local: `docs/capota-3d.html`, se abre en el navegador). Muestra la capota, la compuerta, el servo, la cámara con su campo de visión, y simula visitas de Wiwi y Ayaya con medidas ajustables.
- **Diseño físico:** lo hace una diseñadora de productos. Este repo define los requisitos (sección al final), no la forma.
- **Grabado del firmware:** con el UNO como adaptador USB-serial (RESET a GND). Los dos loaders ESP32-CAM-MB dan error USB -71.

## Estado
| Pieza | Estado |
|---|---|
| `uno-servo-test/` | ✅ Probado: el servo se mueve |
| `esp32cam-fw/` | ✅ WiFi, `/capture` y `/status` probados. ⏳ `/open` y `/close` con el servo, sin probar |
| `collector/` | ✅ Probado contra la placa: guarda fotos y detecta cambios |
| `nn-bench/` | ✅ Red neuronal factible: MobileNetV1 α 0.25, 96×96 RGB int8, **97 ms** en RAM interna y 715 ms en PSRAM |
| `docs/capota-3d.html` | ✅ Simulación 3D del mecanismo (medidas estimadas) |
| Capacitores | ⏳ Por llegar |
| Medidas reales del dispensador | ⏳ Pendiente |

**Comprobado:** el 5V del UNO no alcanza para la WiFi de la ESP32-CAM. Con un cargador de móvil va estable.

---

## Fase 1: fotos y firmware (ya, sin capacitores)
Las fotos son lo que más tarda, porque dependen de los gatos. Por eso van primero.

1. **Montaje provisorio de la cámara** en un comedero, con cinta o cartón, en la posición aproximada final: sobre el plato, mirando hacia donde llega el gato, inclinada unos 25° hacia abajo. Sin servo ni tapa. Alimentación por el loader conectado a un cargador.
2. **Collector en el PC, días seguidos:** `--solo-cambios`, con un intervalo de 2–3 s mientras haya gatos. Conviene una luz tenue fija de noche.
3. **Herramienta para etiquetar** (`collector/etiquetar.py`): muestra cada foto y se clasifica con una tecla en `wiwi/`, `ayaya/`, `vacio/` o `descartar/`.
4. **Firmware, versión 2.** Se puede probar sin servo, viendo los estados por `/status`:
   - **Dueño del comedero** guardado en la placa (NVS), configurable por `/config?dueno=wiwi`.
   - **Máquina de estados cerrada por defecto:** `cerrada → reconociendo → abierta → esperando que se vaya → cerrada`.
   - **Detección de presencia** comparando fotos pequeñas, sin IA.
   - **`/eventos`** con las últimas visitas: quién vino, cuándo y qué se decidió.
   - **Actualización por WiFi (OTA)**, para no desmontar el comedero cada vez que hay que grabar.
   - **Modo seguro:** si la cámara falla, la compuerta queda cerrada y se informa en `/status`.

## Fase 2: reconocimiento
Cuando haya unas 100–200 fotos etiquetadas de cada gato:

1. **Línea base por color, en el PC:** porcentaje de píxeles naranjas frente a oscuros en la zona del gato. Medir la precisión con las fotos etiquetadas.
2. **Si no alcanza, MobileNet pequeño:** 96×96 en RGB, cuantizado a int8, entrenado en el PC y convertido a TensorFlow Lite Micro.
3. **Pasarlo al firmware** y medir en la placa cuánto tarda cada inferencia.
   - **Meta:** menos de 2 s por decisión y **ningún** intruso aceptado en las fotos de prueba.
   - **Si la ESP32-CAM no alcanza:** pasar a una ESP32-S3 con cámara (XIAO ESP32S3 Sense). Es el mismo código, más rápido, y tiene USB nativo.

## Fase 3: hardware definitivo (cuando lleguen los capacitores)
1. **Alimentación:** revisar la etiqueta del adaptador del dispensador. Si es de 5V y 1,5–2 A o más, puede alimentar también la ESP32-CAM y el servo. Si no, usar un cargador de 5V y 2 A aparte.
   - 470–1000 µF en la entrada de 5V.
   - 100 µF junto al servo.
   - GND común.
2. **Probar `/open` y `/close` con el servo** alimentado así. Si sale `Brownout` en el serial, revisar los capacitores y el cable.
3. **Calibrar `ANGLE_OPEN` y `ANGLE_CLOSED`** con la compuerta del prototipo impreso, usando `uno-servo-test` o directamente la ESP32-CAM.
4. **Firmware:** con la compuerta cerrada, el servo sigue haciendo fuerza para que no la puedan girar a mano. Solo se suelta cuando está abierta.

## Fase 4: acostumbrar a los gatos (unas 2 semanas)
Si los gatos le toman miedo al comedero, el plan de alimentación falla igual. Por eso hay que ir de a poco:
1. **Semana 1:** capota sin compuerta, o con la compuerta fija abierta. Comen como siempre con el aparato puesto. Sirve además para reunir más fotos.
2. **Después:** compuerta activa con el modelo, pero con **un solo gato** en casa o en esa habitación. Aprende que la compuerta se abre para él.
3. **Al final:** los dos gatos juntos. Revisar `/eventos` cada día: intrusos aceptados, dueños rechazados y tiempos de espera.

## Fase 5: segundo comedero y cierre
- Mismo firmware y mismo modelo, con `dueno=ayaya`.
- README con el cableado definitivo, cómo grabar el firmware (UNO u OTA) y cómo reentrenar el modelo.

## Riesgos
- **Velocidad en la ESP32 original:** si tarda más de 2 s, el gato se impacienta. Mitigaciones: modelo más pequeño o ESP32-S3.
- **Ayaya tiene manchas naranjas:** puede confundir un clasificador por color. Se mide antes de confiar en él.
- **Luz nocturna:** sin luz, la cámara no ve. Usar una luz tenue fija junto al comedero, no el flash.
- **El intruso empuja al dueño mientras come:** la compuerta debe cerrarse si aparece el intruso, aunque haya un gato delante. Cierre lento y sin pellizco.
- **Plan B si la cámara no alcanza:** etiquetas RFID en el collar. Hay que comprar el lector.

---

## Requisitos para el diseño físico
La simulación (https://juaquo15.github.io/Comedero-Automatico-Gatos/capota-3d.html o `docs/capota-3d.html`) muestra **un** concepto para entender el mecanismo, no el diseño. Lo que sí debe cumplir:

**Funcionales**
- **El dispensador sigue sirviendo con la compuerta cerrada:** la salida del pienso queda dentro de la capota y cae al plato.
- **La abertura deja pasar cómodamente la cabeza de cada gato:** unos 12–14 cm de ancho, midiendo a Wiwi y Ayaya. La compuerta la cierra entera, sin rendijas por donde meter la pata.
- **La compuerta se mueve de lado**, no de arriba abajo:
  - Que la gravedad no la abra ni la cierre.
  - Que no caiga sobre la cabeza del gato.
  - Que un gato no pueda abrirla haciendo palanca con la pata o el hocico.
- **Recorrido de la compuerta:** 90–120° de giro del servo como máximo (el MG90S llega a 180°).
- **El plato se sigue sacando para lavarlo**, sin desmontar la electrónica.
- **La capota se fija a la base del dispensador sin modificarlo**, o con modificaciones mínimas.

**Servo MG90S**
- **Cuerpo:** unos 22,5 × 12,2 × 28,5 mm; con las orejetas de montaje, unos 32,5 mm.
- **Fuerza:** poca, unos 2 kg·cm. La compuerta debe ser liviana (decenas de gramos), con poco roce y equilibrada respecto al eje.
- **Guía:** conviene una guía o un apoyo en el otro extremo de la compuerta, para que no se tambalee ni cargue todo el peso en el eje del servo.

**ESP32-CAM**
- **Placa:** unos 27 × 40,5 mm. Con la cámara y el cable plano, unos 12 mm de grosor.
- **Posición:** sobre la abertura o cerca de ella, mirando hacia donde llega el gato e inclinada unos 20–30° hacia abajo. El ángulo de visión del lente estándar es de unos 60–65°. Tiene que ver al gato **antes** de que llegue al plato.
- **La cámara debe quedar siempre en el mismo sitio y ángulo:** el modelo aprende esa escena. Si se mueve, hay que reentrenar.
- **Acceso a los pines** U0R, U0T, IO0, GND y 5V, y al botón RST, para regrabar sin desarmar todo. Puede ser con una tapa removible.

**Seguridad y uso**
- **Sin puntos de pellizco** en la bisagra ni entre la compuerta y la capota, con bordes redondeados. Holgura de 2–3 mm entre las piezas móviles.
- **Electrónica protegida de migas, agua y bigotes curiosos**, con algo de ventilación.
- **Paso para un cable de 5V** hasta la placa.
- **Fácil de limpiar,** sin rincones donde se acumule pienso.
- **Una luz tenue** para que la cámara vea de noche.
