# Ruta para aprender ML con Wiwi y Ayaya

Hay dos formas de usar esta guía:
- **Experimentar con el laboratorio** (`ml/laboratorio.ipynb`): ya hace el trabajo pesado, y tú decides los parámetros y sacas conclusiones. Cada etapa te dice qué concepto estás tocando.
- **Escribirlo tú desde cero** en un notebook nuevo, usando las pistas de cada etapa. `ml/comedero_ml.py` sirve como solución de referencia para comparar al final.

Cada etapa tiene un **objetivo**, los **conceptos** que aparecen, **qué buscar** en la documentación y una **pregunta** que responder.

**Entorno:**
```bash
cd ~/Documentos/Comedero-Automatico-Gatos
ml/.venv/bin/jupyter lab ml/
```
Ya están instalados TensorFlow, Pillow, OpenCV, matplotlib, scikit-learn y JupyterLab. Trabaja en notebooks (`ml/notebooks/01-explorar.ipynb`, etc.), una por etapa.

**Datos:** tus fotos en `fotos-gatos/wiwi/`, `fotos-gatos/ayaya/` y `fotos-gatos/vacio/`.

**Límites que impone la placa** (medidos con `nn-bench/`):
- entrada de 96×96×3;
- modelo int8 de menos de unos 300 KB;
- área de trabajo de menos de unos 100 KB, para que corra en ~100 ms.

---

## 1 · Mirar los datos
**Objetivo:** cargar las fotos, contarlas por clase y verlas en 96×96.
- **Conceptos:** dataset, clases, desbalance.
- **Buscar:** `PIL.Image.open`, `Image.resize`, `matplotlib.pyplot.imshow`, `subplots`.
- **Pregunta:** ¿tú distingues a Wiwi de Ayaya en 96×96? ¿Y en 32×32? Si tú no puedes, el modelo tampoco.

## 2 · Separar entrenamiento y prueba
**Objetivo:** apartar fotos que el modelo nunca verá al entrenar, para medir de verdad.
- **Conceptos:** train / validación / test, sobreajuste, *data leakage* (fuga de datos).
- **Buscar:** `sklearn.model_selection.train_test_split`, `GroupShuffleSplit`.
- **Pregunta:** si sacas 30 fotogramas de un mismo video, ¿qué pasa si unos quedan en entrenamiento y otros en prueba? Mídelo de las dos formas y compara.

## 3 · Línea base sin red neuronal (opcional, muy instructiva)
**Objetivo:** un clasificador "tonto" basado en el color, para tener un número contra el cual comparar.
- **Conceptos:** *features* hechos a mano, histograma de color, espacio HSV, *accuracy*, matriz de confusión.
- **Buscar:** `cv2.cvtColor` con `COLOR_RGB2HSV`, `numpy.histogram`, `sklearn.metrics.confusion_matrix`, `KNeighborsClassifier`.
- **Pregunta:** ¿cuánto acierta solo con el color? ¿En qué fotos falla, y por qué?

## 4 · Tu primera red neuronal, desde cero
**Objetivo:** una CNN pequeña en Keras (pocas capas `Conv2D` y `MaxPooling2D`, y una `Dense` al final), entrenada con tus fotos.
- **Conceptos:** capa, época, *batch*, función de pérdida, *learning rate*, curvas de entrenamiento y validación.
- **Buscar:** `tf.keras.Sequential`, `Conv2D`, `model.compile`, `model.fit`, `SparseCategoricalCrossentropy`, `history.history`.
- **Pregunta:** grafica el acierto de entrenamiento y el de validación. ¿En qué época se separan? Eso es sobreajuste.

## 5 · Aumentar datos
**Objetivo:** generar variaciones de cada foto (volteo, brillo, zoom) para que el modelo generalice mejor.
- **Conceptos:** *data augmentation*, invariancia.
- **Buscar:** `tf.keras.layers.RandomFlip`, `RandomBrightness`, `RandomZoom`, `RandomContrast`, `tf.image.random_jpeg_quality`.
- **Pregunta:** ¿qué aumento NO debes usar mucho, considerando que el color es lo que separa a tus gatos? Pruébalo.
- **Extra:** simula la ESP32-CAM: achica a 40 px y vuelve a agrandar, comprime en JPEG fuerte, añade ruido. ¿Mejora con fotos reales de la placa?

## 6 · Transfer learning
**Objetivo:** usar una MobileNet ya entrenada con millones de fotos y enseñarle solo lo tuyo.
- **Conceptos:** *backbone*, congelar capas, *fine-tuning*, BatchNorm.
- **Buscar:** `tf.keras.applications.MobileNet` (`alpha=0.25`, `include_top=False`, `weights="imagenet"`, `pooling="avg"`), `layer.trainable`, `Rescaling`.
- **Pregunta:** compara con tu red de la etapa 4: ¿cuánto acierto ganas, y con cuántas menos fotos?

## 7 · Cuantizar para la placa
**Objetivo:** convertir el modelo a int8 y comprobar que no pierde acierto.
- **Conceptos:** cuantización, *representative dataset*, escala y punto cero.
- **Buscar:** `tf.lite.TFLiteConverter.from_keras_model`, `representative_dataset`, `inference_input_type = tf.int8`, `tf.lite.Interpreter`.
- **Pregunta:** ¿cuánto pesa el modelo? ¿Cuánto acierto pierde respecto al float?
- **Trampa conocida:** una capa `softmax` dentro del modelo puede romper la cuantización. Pista: `nn-bench/` y `ml/modelos_prueba.py`.

## 8 · A la placa
**Objetivo:** que la ESP32-CAM clasifique sola.
- **Conceptos:** TFLite Micro, área de trabajo (*arena*), convertir RGB565 de la cámara a la entrada int8.
- **Punto de partida:** `nn-bench/src/main.cc` ya carga un `.tflite` y lo ejecuta. Falta conectarle la cámara.
- **Pregunta:** ¿cuánto tarda y cuánto acierta en el comedero real, frente a tus fotos del celular? Esa diferencia se llama *domain shift*.

---

**Cómo pedir ayuda sin que te den la solución:**
- "Dame una pista para la etapa 5."
- "Revisa mi notebook y dime qué está mal, sin arreglarlo."
- "Explícame qué es la escala y el punto cero en la cuantización."
