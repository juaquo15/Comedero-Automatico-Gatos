"""Genera modelos MobileNet 96x96x3 int8 con pesos aleatorios para medir velocidad en la ESP32.

La precisión no importa aquí (pesos al azar): solo el tamaño y el costo de cálculo,
que son los mismos que tendrá el modelo entrenado con fotos de Wiwi y Ayaya.
Uso: ml/.venv/bin/python ml/modelos_prueba.py nn-bench/modelos
"""
import sys
from pathlib import Path

import numpy as np
import tensorflow as tf

SIZE = 96
CLASES = 3  # wiwi, ayaya, vacio


def build(kind: str, alpha: float) -> tf.keras.Model:
    app = tf.keras.applications.MobileNet if kind == "v1" else tf.keras.applications.MobileNetV2
    base = app(input_shape=(SIZE, SIZE, 3), alpha=alpha, include_top=False, weights=None, pooling="avg")
    # Sin softmax: con pesos al azar su cuantización da una escala inválida y TFLM aborta.
    # Es una operación trivial (3 valores) que se puede aplicar después en C.
    out = tf.keras.layers.Dense(CLASES)(base.output)
    return tf.keras.Model(base.input, out)


def to_int8(model: tf.keras.Model) -> bytes:
    def rep():
        rng = np.random.default_rng(0)
        for _ in range(50):
            yield [rng.uniform(-1, 1, (1, SIZE, SIZE, 3)).astype(np.float32)]

    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.representative_dataset = rep
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    conv.inference_input_type = tf.int8
    conv.inference_output_type = tf.int8
    return conv.convert()


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "nn-bench/modelos")
    out.mkdir(parents=True, exist_ok=True)
    for name, kind, alpha in [("v1_025", "v1", 0.25), ("v1_050", "v1", 0.5), ("v2_035", "v2", 0.35)]:
        data = to_int8(build(kind, alpha))
        (out / f"{name}.tflite").write_bytes(data)
        print(f"{name}: {len(data) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
