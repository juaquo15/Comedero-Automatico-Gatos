# Comedero automático para gatos

**Wiwi** (naranja) y **Ayaya** (carey) tienen dietas distintas, y cada uno se come la comida del otro sin mesura. Este proyecto añade a cada dispensador automático una **capota con compuerta** que solo se abre cuando la cámara reconoce al dueño de ese comedero. El reconocimiento corre **dentro de la ESP32-CAM**, sin depender del PC ni de la WiFi.

<p align="center">
  <a href="https://juaquo15.github.io/Comedero-Automatico-Gatos/capota-3d.html">
    <img src="docs/img/simulacion-3d.png" alt="Simulación 3D: dispensador con la capota translúcida, la compuerta naranja cerrada, el servo en el techo y la ESP32-CAM mirando hacia donde llega el gato" width="860">
  </a>
  <br>
  <sub><a href="https://juaquo15.github.io/Comedero-Automatico-Gatos/capota-3d.html"><b>Abrir la simulación 3D interactiva</b></a>: gira el modelo, simula visitas de Wiwi y Ayaya y ajusta las medidas.</sub>
</p>

## Cómo funciona

<p align="center"><img src="docs/img/arquitectura.svg" alt="Flujo: cámara, detección de movimiento, red neuronal que distingue wiwi, ayaya o vacío, decisión y compuerta; la WiFi hacia el PC es opcional" width="900"></p>

- **El dispensador sigue haciendo lo suyo:** porciones y horarios de cada dieta. Nuestro sistema solo protege el plato.
- **La compuerta está cerrada por defecto.** Se abre cuando la cámara reconoce varias veces seguidas al dueño, y se cierra cuando se va. Un fallo de reconocimiento nunca deja comer al intruso.
- **Movimiento lateral:** la compuerta curva gira de lado, con el servo en el techo de la capota. No cae sobre la cabeza del gato, y no se abre haciendo palanca.

El plan completo, las fases y los requisitos para el diseño físico están en **[PLAN.md](PLAN.md)**.

## Estado

| Parte | Estado |
|---|---|
| Servo controlado desde el UNO (`uno-servo-test/`) | ✅ Probado |
| Firmware de la ESP32-CAM: WiFi, `/capture`, `/status` (`esp32cam-fw/`) | ✅ Probado |
| `/open` y `/close` moviendo el servo desde la ESP32-CAM | ⏳ Esperando los capacitores |
| Collector de fotos para el entrenamiento (`collector/`) | ✅ Probado contra la placa |
| Prueba de velocidad de una red neuronal en la ESP32-CAM (`nn-bench/`) | ✅ Factible: **97 ms** por foto |
| Reconocimiento de Wiwi y Ayaya | 📋 Falta reunir fotos |
| Capota y compuerta impresas en 3D | 📋 En diseño |

## Estructura

```
uno-servo-test/   Sketch del UNO para mover el servo por serial y calibrar ángulos
esp32cam-fw/      Firmware de la ESP32-CAM (Arduino): WiFi, cámara, servo, HTTP
collector/        Script Python que guarda fotos de /capture, con detección de cambios
nn-bench/         Prueba de factibilidad (ESP-IDF + TFLite Micro + ESP-NN)
ml/               Scripts de TensorFlow en el PC (modelos de prueba; luego, entrenamiento)
docs/             Simulación 3D (capota-3d.html) y diagramas
PLAN.md           Plan por fases, riesgos y requisitos del diseño
```

## Hardware

- **ESP32-CAM AI-Thinker** (OV2640, 4 MB de PSRAM).
- **Servo MG90S.**
- **Arduino UNO R3,** usado para probar el servo y como adaptador USB-serial para grabar la ESP32-CAM. El del kit trae chip USB **FT232R**, aunque el kit decía CH340.
- **Dispensador automático** de 3,5 L con plato de acero.
- **Fuente de 5V y 2 A,** y capacitores de 470–1000 µF y 100 µF (por llegar).

---

## Cableado

### 1 · Probar el servo con el UNO

<p align="center"><img src="docs/img/cableado-servo-uno.svg" alt="UNO: GND al cable marrón del servo, 5V al rojo y el pin 9 al naranja" width="760"></p>

| Cable del servo | Pin del UNO |
|---|---|
| Marrón (GND) | GND |
| Rojo (5V) | 5V |
| Naranja (señal) | 9 |

```bash
cd uno-servo-test
pio run -t upload && pio device monitor
```

| Comando | Qué hace |
|---|---|
| `a90` | Va a 90° de golpe |
| `s20` | Va a 20° despacio (1° cada 15 ms), igual que la ESP32-CAM |
| `d` | Suelta el servo, que deja de hacer fuerza |
| `?` | Muestra el ángulo actual |

> Si el servo se mueve solo a ratos, revisa que no haya un **falso contacto**: nos pasó por una patita mal metida en el conector.

### 2 · Grabar la ESP32-CAM con el UNO como adaptador USB

<p align="center"><img src="docs/img/cableado-flasheo-esp32cam.svg" alt="UNO con puente RESET–GND; 5V y GND a la ESP32-CAM; D0 a U0R y D1 a U0T sin cruzar; puente IO0–GND en la ESP32-CAM solo para grabar" width="860"></p>

| UNO | ESP32-CAM |
|---|---|
| RESET | GND del mismo UNO (puente) |
| 5V | 5V |
| GND | GND |
| 0 (RX) | U0R |
| 1 (TX) | U0T |
| — | IO0 a GND de la misma ESP32-CAM (puente, solo para grabar) |

D0 va a U0R y D1 a U0T, **sin cruzar**. Con el chip del UNO dormido, su chip USB habla directo con la ESP32-CAM.

**Pasos:**
1. Copia `esp32cam-fw/include/secrets.example.h` como `secrets.h` y escribe tu WiFi. Tiene que ser de **2,4 GHz**. El archivo está en `.gitignore`.
2. Pon el puente **IO0–GND**, enchufa el USB y pulsa **RST** en la ESP32-CAM.
3. Graba:
   ```bash
   cd esp32cam-fw
   pio run -t upload
   ```
   Si se queda en `Connecting....`, vuelve a pulsar RST.
4. **Quita el puente IO0–GND,** abre el monitor con `pio device monitor` y pulsa RST. Debería salir la IP.

> **El 5V del UNO sirve para grabar, pero no para la WiFi.** La placa conecta, pero la WiFi se cae al poco rato por falta de corriente. Para usarla de verdad, aliméntala con una fuente de 5V y 2 A, como en el diagrama 3.
>
> **El loader ESP32-CAM-MB no funcionó:** dos unidades, varios cables y puertos, siempre con `error -71` en `dmesg`. Si te pasa, graba con el UNO. El loader sí sirve como fuente: enchufado a un cargador de móvil, la placa funciona estable.

### 3 · Montaje final: ESP32-CAM y servo con fuente propia

<p align="center"><img src="docs/img/cableado-final.svg" alt="Fuente de 5V y 2 A con C1 de 470–1000 µF; ESP32-CAM y servo en paralelo a los 5V y GND; la señal del servo a IO14; C2 de 100 µF junto al servo" width="900"></p>

| Desde | Hasta |
|---|---|
| Fuente +5V | 5V de la ESP32-CAM y cable rojo del servo |
| Fuente GND | GND de la ESP32-CAM y cable marrón del servo (GND común) |
| ESP32-CAM IO14 | Cable naranja del servo |
| C1 de 470–1000 µF | Entre +5V y GND, junto a la entrada de la fuente |
| C2 de 100 µF | Entre +5V y GND, lo más cerca posible del servo |

> **Sin probar todavía:** faltan los capacitores. El firmware ya mueve el servo despacio (1° cada 15 ms) y lo suelta al llegar, para reducir los picos de corriente. La cámara usa el timer LEDC 0 y el servo, el timer 1.

---

## Probar el firmware

```bash
curl http://<ip>/status                  # estado, ángulo, señal WiFi, uptime
curl -o foto.jpg http://<ip>/capture     # foto JPEG de 640x480
curl http://<ip>/open                    # abre la compuerta despacio
curl http://<ip>/close                   # la cierra
```

Los ángulos `ANGLE_OPEN` y `ANGLE_CLOSED` están en `esp32cam-fw/include/config.h`. Se calibran con `uno-servo-test` cuando la compuerta esté montada.

## Reunir fotos para el entrenamiento

```bash
cd collector
python3 collector.py --url http://<ip> --intervalo 3 --solo-cambios --salida fotos
```

- Las fotos se guardan como `fotos/AAAA-MM-DD/HHMMSS.jpg`.
- Con `--solo-cambios`, solo se guardan si cambia más del 5 % de la imagen respecto a la anterior. Se ajusta con `--umbral`.
- `comedero-collector.service` es una plantilla de servicio de systemd para dejarlo corriendo en un servidor.

## Prueba de factibilidad de la red neuronal

`nn-bench/` mide en la placa cuánto tarda una MobileNet de 96×96 en color, cuantizada a int8, y cuánta memoria usa. Prueba tres tamaños, con el área de trabajo en RAM interna y en PSRAM.

- **Pesos aleatorios:** los modelos tienen pesos al azar, porque lo que se mide es la velocidad, no la precisión.
- **Por qué ESP-IDF:** se usa ESP-IDF en vez de Arduino para aprovechar **ESP-NN**, los kernels optimizados de Espressif.

**Resultados** en la ESP32-CAM, 240 MHz, ESP-IDF 6.1 con ESP-NN y entrada de 96×96×3 en int8:

| Modelo | Tamaño | Área de trabajo | En RAM interna | En PSRAM |
|---|---|---|---|---|
| **MobileNetV1 α 0.25** | 287 KB | 98 KB | **97 ms** | 715 ms |
| MobileNetV1 α 0.50 | 940 KB | 171 KB | no cabe | 3930 ms |
| MobileNetV2 α 0.35 | 586 KB | 215 KB | no cabe | 1315 ms |

**Conclusión:** la IA en la placa es factible.
- **El modelo elegido:** la MobileNetV1 α 0.25 decide en una décima de segundo, muy por debajo de la meta de 2 s.
- **Si no cabe en la RAM interna:** en el firmware final la WiFi y la cámara también ocupan esa memoria. Aun así, en PSRAM tarda 0,7 s, que también sirve.
- **Lo que falta medir:** la precisión, que depende de las fotos reales de Wiwi y Ayaya.
- **Por qué no se usa softmax:** los modelos de prueba no llevan esa capa, porque con pesos al azar su cuantización aborta TFLite Micro. Es un cálculo trivial que se aplica en C.

```bash
uv venv -p 3.13 ml/.venv && uv pip install -p ml/.venv/bin/python tensorflow-cpu
ml/.venv/bin/python ml/modelos_prueba.py nn-bench/modelos
cd nn-bench && pio run -t upload && pio device monitor
```

## Laboratorio de entrenamiento

Para elegir el modelo experimentando, en un notebook de Jupyter:

1. Pon las fotos y los videos de cada gato en `fotos-gatos/wiwi/`, `fotos-gatos/ayaya/` y `fotos-gatos/vacio/`. La carpeta no se sube a git.
2. Prepara el dataset y abre el laboratorio:
   ```bash
   ml/.venv/bin/python ml/preparar.py     # saca fotogramas de los videos y achica todo
   ml/.venv/bin/jupyter lab ml/laboratorio.ipynb
   ```
3. En el notebook:
   - **Una celda con todos los parámetros:** tipo de modelo, `alpha`, resolución, cada aumento de datos, épocas, *learning rate* y separación por origen.
   - **Cada corrida se guarda** en `ml/experimentos/`, con su modelo int8 y su `.h` para el firmware.
   - **Comparación de todas las corridas:** una tabla y un gráfico de acierto frente a tiempo estimado en la ESP32-CAM, que indica si el modelo cabe o no en la RAM interna.
4. Prueba el modelo elegido con fotos sueltas o en vivo desde la placa:
   ```bash
   ml/.venv/bin/python ml/probar.py foto.jpg
   ml/.venv/bin/python ml/probar.py --url http://<ip>
   ```

La lógica está en `ml/comedero_ml.py`. `ml/APRENDER.md` explica los conceptos que aparecen en cada experimento.

## Lo que aprendimos en el camino

- **Alimentación:** el 5V del UNO conectado a un portátil no alcanza para la WiFi de la ESP32-CAM. La placa no se reinicia, pero la WiFi se cae. Con un cargador de móvil va estable.
- **Red mesh:** algunas fotos tardaban hasta 20 s en llegar al PC (ping de 30–300 ms), aunque siempre llegaban completas. Es otro motivo para decidir dentro de la placa.
- **Lente de la cámara:** las lentes nuevas traen una película protectora transparente que deja las fotos lechosas. Hay que quitarla.
- **ESP-IDF en un repo sin commits:** ESP-IDF falla al pedirle la versión a git. `nn-bench/CMakeLists.txt` fija `PROJECT_VER` para evitarlo.
