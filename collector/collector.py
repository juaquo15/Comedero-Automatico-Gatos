#!/usr/bin/env python3
"""Pide /capture a la ESP32-CAM cada N segundos y guarda las fotos con timestamp.

Con --solo-cambios guarda una foto solo si difiere lo bastante de la anterior.
Uso: python3 collector.py --url http://192.168.1.212 --intervalo 10 --solo-cambios
"""
import argparse
import io
import logging
import signal
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

log = logging.getLogger("collector")

# Tamaño reducido para comparar: ignora ruido fino del sensor y es rápido
SIZE_DIFF = (64, 48)


def capture(url: str, timeout: float) -> bytes:
    with urllib.request.urlopen(f"{url}/capture", timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        data = r.read()
    if not data.startswith(b"\xff\xd8"):
        raise RuntimeError("la respuesta no es un JPEG")
    return data


def thumbnail(jpeg: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(jpeg)).convert("L")
    return img.resize(SIZE_DIFF, Image.BILINEAR).filter(ImageFilter.GaussianBlur(1))


def percent_changed(a: Image.Image, b: Image.Image, pixel_delta: int) -> float:
    """Porcentaje de píxeles cuya luminosidad cambió más de pixel_delta (0-255)."""
    diff = ImageChops.difference(a, b)
    changed = sum(diff.histogram()[pixel_delta + 1:])
    return 100.0 * changed / (SIZE_DIFF[0] * SIZE_DIFF[1])


def save(out: Path, jpeg: bytes, now: datetime) -> Path:
    folder = out / now.strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{now.strftime('%H%M%S')}.jpg"
    # Escribe a .tmp y renombra para no dejar fotos a medias si se corta
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(jpeg)
    tmp.replace(path)
    return path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://comedero.local", help="dirección de la ESP32-CAM (def.: %(default)s)")
    p.add_argument("--intervalo", type=float, default=10, help="segundos entre capturas (def.: %(default)s)")
    p.add_argument("--salida", type=Path, default=Path("fotos"), help="carpeta de fotos (def.: %(default)s)")
    p.add_argument("--solo-cambios", action="store_true", help="guardar solo si la foto cambió respecto a la anterior")
    p.add_argument("--umbral", type=float, default=5.0,
                   help="%% de píxeles que deben cambiar para guardar (def.: %(default)s)")
    p.add_argument("--delta-pixel", type=int, default=25,
                   help="cambio mínimo de luminosidad (0-255) para contar un píxel como cambiado (def.: %(default)s)")
    p.add_argument("--timeout", type=float, default=30, help="timeout HTTP en segundos (def.: %(default)s)")
    p.add_argument("--una-vez", action="store_true", help="hacer una sola captura y salir (para probar)")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    url = args.url.rstrip("/")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # systemd stop: salida limpia

    log.info("Capturando %s cada %ss en %s%s", url, args.intervalo, args.salida.resolve(),
             f" (solo cambios > {args.umbral}%)" if args.solo_cambios else "")
    previous = None
    failures = 0
    while True:
        started = time.monotonic()
        try:
            jpeg = capture(url, args.timeout)
            failures = 0
            now = datetime.now()
            if args.solo_cambios:
                thumb = thumbnail(jpeg)
                if previous is None:
                    reason = "primera foto"
                else:
                    pct = percent_changed(previous, thumb, args.delta_pixel)
                    reason = f"cambio {pct:.1f}%"
                    if pct < args.umbral:
                        log.debug("sin cambios (%.1f%%)", pct)
                        reason = None
                previous = thumb
                if reason:
                    log.info("guardada %s (%s)", save(args.salida, jpeg, now), reason)
            else:
                log.info("guardada %s", save(args.salida, jpeg, now))
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as e:
            failures += 1
            log.warning("fallo al capturar (%d seguidos): %s", failures, e)
        if args.una_vez:
            return 0 if failures == 0 else 1
        # Si falla repetidamente, espera más (hasta 5 min) para no saturar
        wait = args.intervalo if failures < 3 else min(300, args.intervalo * failures)
        time.sleep(max(0, wait - (time.monotonic() - started)))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
