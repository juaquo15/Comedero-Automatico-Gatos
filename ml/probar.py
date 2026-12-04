"""Prueba el modelo int8 con fotos sueltas o en vivo desde la ESP32-CAM.

  ml/.venv/bin/python ml/probar.py foto1.jpg foto2.jpg      clasifica fotos
  ml/.venv/bin/python ml/probar.py --url http://192.168.1.212   en vivo, una foto por segundo

Usa el experimento más reciente de ml/experimentos/ (o el que indiques con --modelo), con la misma cuantización
que en la placa.
"""
import argparse
import io
import os
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
import numpy as np
import tensorflow as tf
from PIL import Image, ImageOps

SIZE = 96


def preparar(img: Image.Image) -> np.ndarray:
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    lado = min(w, h)
    img = img.crop(((w - lado) // 2, (h - lado) // 2, (w + lado) // 2, (h + lado) // 2))
    return np.asarray(img.resize((SIZE, SIZE), Image.LANCZOS), dtype=np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fotos", nargs="*", type=Path)
    ap.add_argument("--url", help="dirección de la ESP32-CAM para probar en vivo")
    ap.add_argument("--modelo", type=Path, help="carpeta de ml/experimentos/ (def.: el más reciente)")
    args = ap.parse_args()

    carpeta = args.modelo or max(Path("ml/experimentos").glob("*/"), default=None)
    if not carpeta or not (carpeta / "modelo_int8.tflite").exists():
        sys.exit("No hay modelo entrenado: corre un experimento en ml/laboratorio.ipynb primero.")
    clases = (carpeta / "etiquetas.txt").read_text().split()
    it = tf.lite.Interpreter(model_path=str(carpeta / "modelo_int8.tflite"))
    it.allocate_tensors()
    i_d, o_d = it.get_input_details()[0], it.get_output_details()[0]
    (s_in, z_in), (s_out, z_out) = i_d["quantization"], o_d["quantization"]

    def clasificar(img):
        q = np.clip(np.round(preparar(img) / s_in + z_in), -128, 127).astype(np.int8)[None]
        t0 = time.perf_counter()
        it.set_tensor(i_d["index"], q); it.invoke()
        logits = (it.get_tensor(o_d["index"])[0].astype(np.float32) - z_out) * s_out
        p = np.exp(logits - logits.max()); p /= p.sum()  # softmax, igual que se hará en la placa
        k = int(np.argmax(p))
        barras = "  ".join(f"{c} {v:4.0%}" for c, v in zip(clases, p))
        return f"{clases[k].upper():6s} ({p[k]:.0%})  |  {barras}  [{(time.perf_counter() - t0) * 1000:.0f} ms en el PC]"

    print(f"Modelo: {carpeta}")
    for f in args.fotos:
        with Image.open(f) as im:
            print(f"{f.name}: {clasificar(im)}")
    if args.url:
        print("En vivo (Ctrl+C para salir)")
        while True:
            try:
                with urllib.request.urlopen(args.url.rstrip("/") + "/capture", timeout=20) as r:
                    print(time.strftime("%H:%M:%S"), clasificar(Image.open(io.BytesIO(r.read()))), flush=True)
            except KeyboardInterrupt:
                return 0
            except Exception as e:
                print("fallo al capturar:", e)
            time.sleep(1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
