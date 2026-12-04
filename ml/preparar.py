"""Prepara el dataset: lee fotos-gatos/<clase>/ (fotos y videos) y deja imágenes chicas en ml/datos/<clase>/.

- Fotos: JPG, PNG, WEBP, HEIC (iPhone).
- Videos: MP4, MOV, MKV, WEBM, AVI. Se saca un fotograma cada --cada segundos (hasta --max-por-video).
- Cada imagen se reduce a --lado píxeles en el lado corto (el entrenamiento recorta y achica a 96x96).
- El nombre de cada archivo lleva su "grupo" (la foto o el video de origen), para que los fotogramas de un
  mismo video no queden repartidos entre entrenamiento y prueba (eso inflaría la precisión).

Uso: ml/.venv/bin/python ml/preparar.py
"""
import argparse
import shutil
import sys
from pathlib import Path

import cv2
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

FOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp"}
VIDEOS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".3gp"}


def achicar(img: Image.Image, lado: int) -> Image.Image:
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    s = lado / min(w, h)
    if s < 1:
        img = img.resize((round(w * s), round(h * s)), Image.LANCZOS)
    return img


def grupo_de(path: Path) -> str:
    return "".join(c if c.isalnum() else "-" for c in path.stem)[:40]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--origen", type=Path, default=Path("fotos-gatos"))
    ap.add_argument("--destino", type=Path, default=Path("ml/datos"))
    ap.add_argument("--lado", type=int, default=160, help="lado corto de las imágenes guardadas (def.: %(default)s)")
    ap.add_argument("--cada", type=float, default=0.4, help="segundos entre fotogramas de video (def.: %(default)s)")
    ap.add_argument("--max-por-video", type=int, default=60)
    args = ap.parse_args()

    clases = sorted(p.name for p in args.origen.iterdir() if p.is_dir()) if args.origen.is_dir() else []
    if not clases:
        print(f"No hay carpetas de clases en {args.origen}/ (p. ej. wiwi/, ayaya/, vacio/)")
        return 1
    if args.destino.exists():
        shutil.rmtree(args.destino)

    resumen = {}
    for clase in clases:
        out = args.destino / clase
        out.mkdir(parents=True)
        n_img, n_vid, n_err = 0, 0, 0
        for f in sorted((args.origen / clase).rglob("*")):
            ext = f.suffix.lower()
            g = grupo_de(f)
            try:
                if ext in FOTOS:
                    with Image.open(f) as im:
                        achicar(im, args.lado).save(out / f"{g}__0.jpg", quality=92)
                    n_img += 1
                elif ext in VIDEOS:
                    cap = cv2.VideoCapture(str(f))
                    fps = cap.get(cv2.CAP_PROP_FPS) or 30
                    paso = max(1, round(fps * args.cada))
                    i = guardados = 0
                    while guardados < args.max_por_video:
                        ok, frame = cap.read()
                        if not ok:
                            break
                        if i % paso == 0:
                            im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                            achicar(im, args.lado).save(out / f"{g}__{guardados}.jpg", quality=92)
                            guardados += 1
                        i += 1
                    cap.release()
                    n_vid += 1
                    n_img += guardados
            except Exception as e:  # una foto rota no debe parar todo
                n_err += 1
                print(f"  ⚠ {f.name}: {e}")
        resumen[clase] = (n_img, n_vid, n_err)

    print(f"Dataset en {args.destino}/")
    for clase, (n, v, e) in resumen.items():
        extra = f" (de {v} videos)" if v else ""
        print(f"  {clase:8s} {n:5d} imágenes{extra}" + (f", {e} con error" if e else ""))
    pocas = [c for c, (n, _, _) in resumen.items() if n < 20]
    if pocas:
        print(f"Ojo: pocas imágenes en {', '.join(pocas)}. Lo ideal son 50 o más por clase.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
