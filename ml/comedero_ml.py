"""Laboratorio de experimentos del clasificador wiwi / ayaya / vacio.

Se usa desde ml/laboratorio.ipynb: se cambian los parámetros en `Config`, se llama a `experimentar(cfg)`,
y cada corrida queda guardada en ml/experimentos/ con su configuración, métricas, modelo int8 e informe.

Los números "en la placa" son ESTIMACIONES calibradas con nn-bench (MobileNetV1 α0.25 96x96 = 97 ms en RAM
interna, 98 KB de arena). Para el valor real, hay que correr el modelo en la ESP32-CAM.
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import random
import warnings
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
warnings.filterwarnings("ignore")

import matplotlib.pyplot as plt
import numpy as np
import tensorflow as tf

tf.get_logger().setLevel("ERROR")
tf.autograph.set_verbosity(0)

RAIZ = Path(__file__).resolve().parent.parent
EXPERIMENTOS = RAIZ / "ml" / "experimentos"

# Calibración con nn-bench (ESP32 a 240 MHz, ESP-NN)
MS_POR_MMAC_RAM = 97 / 7.49      # MobileNetV1 α0.25: 7,49 millones de MACs -> 97 ms
MS_POR_MMAC_PSRAM = 120.0        # entre 95 y 143 según el modelo
ARENA_FACTOR, ARENA_EXTRA_KB = 1.6, 12
RAM_INTERNA_KB = 110             # lo que razonablemente queda libre con WiFi y cámara funcionando
COLORES = {"wiwi": "#e8731a", "ayaya": "#5a3a28", "vacio": "#9aa3ad"}


@dataclass
class Config:
    """Todos los parámetros de un experimento. Cambia los que quieras al crearla: Config(alpha=0.5, ruido=0)."""
    nombre: str = "base"
    # --- datos ---
    datos: str = "ml/datos"
    separar_por_origen: bool = True   # False = mezcla fotogramas de un mismo video entre entrenamiento y prueba
    frac_validacion: float = 0.15
    frac_prueba: float = 0.15
    # --- modelo ---
    modelo: str = "mobilenet_v1"      # "mobilenet_v1" | "mobilenet_v2" | "cnn_propia"
    alpha: float = 0.25               # ancho de la MobileNet. v1: 0.25 0.5 0.75 1.0 · v2: 0.35 0.5 0.75 1.0
    tam: int = 96                     # lado de la imagen de entrada (la placa está medida con 96)
    preentrenado: bool = True         # pesos de ImageNet (solo MobileNet)
    dropout: float = 0.3
    cnn_filtros: tuple = (16, 32, 64) # solo para "cnn_propia": filtros de cada bloque Conv+Pool
    # --- aumentos de datos (0 o False = desactivado) ---
    volteo: bool = True
    recorte_min: float = 0.6          # fracción mínima del lado al recortar al azar (1.0 = sin recorte)
    brillo: float = 40                # ± niveles (0-255)
    contraste: float = 0.3            # factor entre 1-x y 1+x
    saturacion: float = 0.25
    tono: float = 0.02                # ojo: el color es lo que distingue a tus gatos
    baja_resolucion: int = 40         # achica hasta este lado y vuelve a agrandar (0 = no)
    jpeg_min: int = 15                # calidad JPEG mínima al recomprimir (0 = no)
    ruido: float = 8                  # desviación máxima del ruido gaussiano
    # --- entrenamiento ---
    epocas_base: int = 12             # fase 1: solo la capa final (base congelada)
    epocas_fino: int = 30             # fase 2: toda la red (se corta sola si no mejora)
    lr_base: float = 1e-3
    lr_fino: float = 1e-4
    batch: int = 32
    pesos_por_clase: bool = True      # compensa si una clase tiene menos fotos
    paciencia: int = 6
    seed: int = 7
    clases: list = field(default_factory=list)  # se rellena sola


# ---------------------------------------------------------------- datos
def _ruta(p):
    p = Path(p)
    return p if p.is_absolute() else RAIZ / p


def listar(cfg: Config):
    datos = _ruta(cfg.datos)
    if not datos.is_dir():
        raise FileNotFoundError(f"No existe {datos}. Corre primero: ml/.venv/bin/python ml/preparar.py")
    clases = sorted(p.name for p in datos.iterdir() if p.is_dir() and any(p.glob("*.jpg")))
    items = [(str(f), i, c + "/" + f.stem.split("__")[0]) for i, c in enumerate(clases) for f in sorted((datos / c).glob("*.jpg"))]
    return clases, items


def dividir(items, n_clases, cfg: Config):
    rng = random.Random(cfg.seed)
    split = {"train": [], "val": [], "test": []}
    for k in range(n_clases):
        grupos = defaultdict(list)
        for it in items:
            if it[1] == k:
                grupos[it[2] if cfg.separar_por_origen else it[0]].append(it)
        gs = list(grupos.values())
        rng.shuffle(gs)
        total = sum(map(len, gs))
        n = {"test": 0, "val": 0}
        for g in gs:
            if n["test"] < total * cfg.frac_prueba:
                split["test"] += g; n["test"] += len(g)
            elif n["val"] < total * cfg.frac_validacion:
                split["val"] += g; n["val"] += len(g)
            else:
                split["train"] += g
    return split


def cargar(ruta):
    return tf.cast(tf.io.decode_jpeg(tf.io.read_file(ruta), channels=3), tf.float32)


def recorte_centro(img, tam):
    s = tf.shape(img)
    lado = tf.minimum(s[0], s[1])
    img = tf.image.crop_to_bounding_box(img, (s[0] - lado) // 2, (s[1] - lado) // 2, lado, lado)
    return tf.image.resize(img, (tam, tam), antialias=True)


def aumentar(img, cfg: Config):
    t = cfg.tam
    s = tf.shape(img)
    if cfg.recorte_min < 1:
        lado = tf.cast(tf.cast(tf.minimum(s[0], s[1]), tf.float32) * tf.random.uniform([], cfg.recorte_min, 1.0), tf.int32)
        img = tf.image.random_crop(img, tf.stack([lado, lado, 3]))
        img = tf.image.resize(img, (t, t), antialias=True)
    else:
        img = recorte_centro(img, t)
    if cfg.volteo:
        img = tf.image.random_flip_left_right(img)
    if cfg.brillo:
        img = tf.image.random_brightness(img, cfg.brillo)
    if cfg.contraste:
        img = tf.image.random_contrast(img, 1 - cfg.contraste, 1 + cfg.contraste)
    if cfg.saturacion:
        img = tf.image.random_saturation(img, 1 - cfg.saturacion, 1 + cfg.saturacion)
    if cfg.tono:
        img = tf.image.random_hue(img, cfg.tono)
    if cfg.baja_resolucion:
        chico = tf.random.uniform([], cfg.baja_resolucion, t + 1, dtype=tf.int32)
        img = tf.image.resize(tf.image.resize(img, (chico, chico)), (t, t))
    img = tf.clip_by_value(img, 0, 255)
    if cfg.jpeg_min:
        img = tf.cast(tf.image.random_jpeg_quality(tf.cast(img, tf.uint8), cfg.jpeg_min, 95), tf.float32)
    if cfg.ruido:
        img = img + tf.random.normal(tf.shape(img), stddev=tf.random.uniform([], 0, cfg.ruido))
    return tf.clip_by_value(img, 0, 255)


def dataset(items, cfg: Config, entrenar: bool):
    ds = tf.data.Dataset.from_tensor_slices(([r for r, _, _ in items], [y for _, y, _ in items]))
    if entrenar:
        ds = ds.shuffle(len(items), seed=cfg.seed, reshuffle_each_iteration=True)
    def preparar(ruta, y):
        img = cargar(ruta)
        return (aumentar(img, cfg) if entrenar else recorte_centro(img, cfg.tam)), y
    ds = ds.map(preparar, num_parallel_calls=tf.data.AUTOTUNE)
    return ds.batch(cfg.batch).prefetch(tf.data.AUTOTUNE)


# ---------------------------------------------------------------- modelos
def construir(cfg: Config, n_clases: int):
    t = cfg.tam
    inp = tf.keras.Input((t, t, 3))  # píxeles 0..255, como los entrega la cámara
    base = None
    if cfg.modelo == "cnn_propia":
        x = tf.keras.layers.Rescaling(1 / 255.0)(inp)
        for f in cfg.cnn_filtros:
            x = tf.keras.layers.Conv2D(f, 3, padding="same", activation="relu")(x)
            x = tf.keras.layers.MaxPooling2D()(x)
        x = tf.keras.layers.GlobalAveragePooling2D()(x)
    else:
        validos = {"mobilenet_v1": (0.25, 0.5, 0.75, 1.0), "mobilenet_v2": (0.35, 0.5, 0.75, 1.0)}
        if cfg.modelo not in validos:
            raise ValueError(f"modelo desconocido: {cfg.modelo}")
        if cfg.preentrenado and cfg.alpha not in validos[cfg.modelo]:
            raise ValueError(f"{cfg.modelo} preentrenado solo admite alpha {validos[cfg.modelo]}")
        app = tf.keras.applications.MobileNet if cfg.modelo == "mobilenet_v1" else tf.keras.applications.MobileNetV2
        x = tf.keras.layers.Rescaling(1 / 127.5, offset=-1)(inp)
        base = app(input_shape=(t, t, 3), alpha=cfg.alpha, include_top=False,
                   weights="imagenet" if cfg.preentrenado else None, pooling="avg")
        x = base(x, training=False)
    if cfg.dropout:
        x = tf.keras.layers.Dropout(cfg.dropout)(x)
    out = tf.keras.layers.Dense(n_clases)(x)  # logits: el softmax va fuera del modelo (rompe la cuantización)
    return tf.keras.Model(inp, out), base


class _Progreso(tf.keras.callbacks.Callback):
    def __init__(self, fase, total):
        super().__init__(); self.fase, self.total = fase, total

    def on_epoch_end(self, epoch, logs=None):
        v = logs.get("val_accuracy", 0)
        print(f"  {self.fase} {epoch + 1:2d}/{self.total}  pérdida {logs['loss']:.3f}  "
              f"entren. {logs.get('accuracy', 0):5.1%}  valid. {v:5.1%} {'█' * round(v * 20)}{'·' * (20 - round(v * 20))}", flush=True)


# ---------------------------------------------------------------- int8 y estimaciones de placa
def a_int8(model, items, cfg: Config):
    def rep():
        for r, _, _ in items[:200]:
            yield [recorte_centro(cargar(r), cfg.tam)[None].numpy()]
    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.representative_dataset = rep
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    conv.inference_input_type = conv.inference_output_type = tf.int8
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return conv.convert()  # el conversor imprime cientos de líneas internas: se silencian


def estimar_placa(tflite: bytes) -> dict:
    """MACs y memoria de activaciones del modelo -> tiempo y arena estimados en la ESP32-CAM."""
    it = tf.lite.Interpreter(model_content=tflite)
    it.allocate_tensors()
    T = {t["index"]: t for t in it.get_tensor_details()}
    ops = it._get_ops_details()
    pesos = {i for op in ops if op["op_name"] in ("CONV_2D", "DEPTHWISE_CONV_2D", "FULLY_CONNECTED") for i in op["inputs"][1:] if i >= 0}
    macs, pico = 0, 0
    for op in ops:
        o = T[op["outputs"][0]]["shape"]
        if op["op_name"] in ("CONV_2D", "DEPTHWISE_CONV_2D", "FULLY_CONNECTED"):
            w = T[op["inputs"][1]]["shape"]
            macs += {"CONV_2D": lambda: int(np.prod(o)) * w[1] * w[2] * w[3],
                     "DEPTHWISE_CONV_2D": lambda: int(np.prod(o)) * w[1] * w[2],
                     "FULLY_CONNECTED": lambda: int(np.prod(w))}[op["op_name"]]()
        act = sum(int(np.prod(T[i]["shape"])) for i in list(op["inputs"]) + list(op["outputs"]) if i >= 0 and i not in pesos)
        pico = max(pico, act)
    arena = pico / 1024 * ARENA_FACTOR + ARENA_EXTRA_KB
    ram = arena <= RAM_INTERNA_KB
    mmacs = macs / 1e6
    return {"mmacs": round(mmacs, 2), "arena_kb": round(arena), "cabe_ram": ram,
            "ms_placa": round(mmacs * (MS_POR_MMAC_RAM if ram else MS_POR_MMAC_PSRAM))}


def predecir_int8(tflite, items, cfg: Config):
    it = tf.lite.Interpreter(model_content=tflite)
    it.allocate_tensors()
    i_d, o_d = it.get_input_details()[0], it.get_output_details()[0]
    s, z = i_d["quantization"]
    out = []
    for r, _, _ in items:
        q = np.clip(np.round(recorte_centro(cargar(r), cfg.tam).numpy() / s + z), -128, 127).astype(np.int8)[None]
        it.set_tensor(i_d["index"], q); it.invoke()
        out.append(int(np.argmax(it.get_tensor(o_d["index"])[0])))
    return np.array(out)


def cabecera_c(data, nombre="modelo_gatos"):
    filas = [", ".join(f"0x{b:02x}" for b in data[i:i + 16]) for i in range(0, len(data), 16)]
    return (f"// Generado por ml/comedero_ml.py. {len(data)} bytes.\n#pragma once\n#include <cstdint>\n"
            f"alignas(16) const uint8_t {nombre}[] = {{\n  " + ",\n  ".join(filas) + f"\n}};\nconst unsigned int {nombre}_len = {len(data)};\n")


# ---------------------------------------------------------------- experimento
def experimentar(cfg: Config) -> dict:
    """Entrena, cuantiza, evalúa y guarda todo. Devuelve un dict con resultados (para graficar)."""
    tf.keras.backend.clear_session()
    tf.keras.utils.set_random_seed(cfg.seed)
    clases, items = listar(cfg)
    cfg.clases = clases
    split = dividir(items, len(clases), cfg)
    print(f"[{cfg.nombre}] {cfg.modelo} α{cfg.alpha} {cfg.tam}px · clases {clases} · "
          f"entren. {len(split['train'])} / valid. {len(split['val'])} / prueba {len(split['test'])}")
    cuenta = Counter(y for _, y, _ in split["train"])
    pesos = {k: len(split["train"]) / (len(clases) * cuenta[k]) for k in cuenta} if cfg.pesos_por_clase else None
    tr, va = dataset(split["train"], cfg, True), dataset(split["val"], cfg, False)
    model, base = construir(cfg, len(clases))
    perdida = tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True)
    parar = tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=cfg.paciencia, restore_best_weights=True)
    historia = []
    if base is not None and cfg.preentrenado:
        base.trainable = False
        model.compile(tf.keras.optimizers.Adam(cfg.lr_base), perdida, metrics=["accuracy"])
        historia.append(model.fit(tr, validation_data=va, epochs=cfg.epocas_base, class_weight=pesos, verbose=0,
                                  callbacks=[_Progreso("base", cfg.epocas_base)]).history)
        base.trainable = True
        model.compile(tf.keras.optimizers.Adam(cfg.lr_fino), perdida, metrics=["accuracy"])
        historia.append(model.fit(tr, validation_data=va, epochs=cfg.epocas_fino, class_weight=pesos, verbose=0,
                                  callbacks=[_Progreso("fino", cfg.epocas_fino), parar]).history)
    else:  # desde cero: una sola fase
        n = cfg.epocas_base + cfg.epocas_fino
        model.compile(tf.keras.optimizers.Adam(cfg.lr_base), perdida, metrics=["accuracy"])
        historia.append(model.fit(tr, validation_data=va, epochs=n, class_weight=pesos, verbose=0,
                                  callbacks=[_Progreso("todo", n), parar]).history)

    y = np.array([c for _, c, _ in split["test"]])
    p_float = np.argmax(model.predict(dataset(split["test"], cfg, False), verbose=0), axis=1)
    tfl = a_int8(model, split["train"], cfg)
    p_int8 = predecir_int8(tfl, split["test"], cfg)
    placa = estimar_placa(tfl)

    carpeta = EXPERIMENTOS / f"{datetime.now():%Y%m%d-%H%M%S}-{cfg.nombre}"
    carpeta.mkdir(parents=True)
    model.save(carpeta / "modelo.keras")
    (carpeta / "modelo_int8.tflite").write_bytes(tfl)
    (carpeta / "modelo_int8.h").write_text(cabecera_c(tfl))
    (carpeta / "etiquetas.txt").write_text("\n".join(clases) + "\n")
    met = {"acierto_int8": round(float(np.mean(p_int8 == y)), 4), "acierto_float": round(float(np.mean(p_float == y)), 4),
           "kb_modelo": round(len(tfl) / 1024), "epocas": sum(len(h["loss"]) for h in historia), **placa}
    (carpeta / "config.json").write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False))
    (carpeta / "metricas.json").write_text(json.dumps(met, indent=2))
    _registrar(carpeta.name, cfg, met)
    print(f"→ acierto int8 {met['acierto_int8']:.1%} · {met['kb_modelo']} KB · ~{met['ms_placa']} ms en la placa "
          f"({'RAM interna' if met['cabe_ram'] else 'PSRAM'}, arena ~{met['arena_kb']} KB) · {carpeta.name}")
    return {"cfg": cfg, "metricas": met, "historia": historia, "split": split, "y": y, "pred": p_int8,
            "clases": clases, "carpeta": carpeta}


CAMPOS_REGISTRO = ["experimento", "nombre", "modelo", "alpha", "tam", "preentrenado", "separar_por_origen",
                   "acierto_int8", "acierto_float", "kb_modelo", "ms_placa", "arena_kb", "cabe_ram", "epocas", "cambios"]


def _registrar(exp, cfg, met):
    EXPERIMENTOS.mkdir(parents=True, exist_ok=True)
    reg = EXPERIMENTOS / "registro.csv"
    defecto = asdict(Config())
    cambios = {k: v for k, v in asdict(cfg).items() if k not in ("nombre", "clases", "datos") and defecto.get(k) != v}
    fila = {"experimento": exp, **{k: getattr(cfg, k) for k in ("nombre", "modelo", "alpha", "tam", "preentrenado", "separar_por_origen")},
            **{k: met[k] for k in ("acierto_int8", "acierto_float", "kb_modelo", "ms_placa", "arena_kb", "cabe_ram", "epocas")},
            "cambios": json.dumps(cambios, ensure_ascii=False, default=str)}
    nuevo = not reg.exists()
    with reg.open("a", newline="") as f:
        w = csv.DictWriter(f, CAMPOS_REGISTRO)
        if nuevo:
            w.writeheader()
        w.writerow(fila)


# ---------------------------------------------------------------- visualización (para el notebook)
def resumen_datos(cfg: Config = Config()):
    clases, items = listar(cfg)
    cuenta = Counter(c for _, c, _ in items)
    origenes = {c: len({g for _, k, g in items if k == i}) for i, c in enumerate(clases)}
    for i, c in enumerate(clases):
        print(f"  {c:8s} {cuenta[i]:5d} imágenes de {origenes[c]} fotos/videos de origen")


def ver_aumentos(cfg: Config = Config(), n: int = 8, clase: str | None = None):
    """Muestra fotos tal como las verá el modelo al entrenar: la original arriba, los aumentos abajo."""
    clases, items = listar(cfg)
    if clase:
        items = [it for it in items if clases[it[1]] == clase]
    sel = random.Random(cfg.seed).sample(items, min(n, len(items)))
    fig, ax = plt.subplots(2, len(sel), figsize=(1.6 * len(sel), 3.6))
    for j, (r, k, _) in enumerate(sel):
        img = cargar(r)
        ax[0, j].imshow(recorte_centro(img, cfg.tam).numpy().astype("uint8")); ax[0, j].set_title(clases[k], fontsize=9)
        ax[1, j].imshow(aumentar(img, cfg).numpy().astype("uint8"))
        ax[0, j].axis("off"); ax[1, j].axis("off")
    ax[0, 0].text(-0.15, 0.5, "original", transform=ax[0, 0].transAxes, rotation=90, va="center", ha="right")
    ax[1, 0].text(-0.15, 0.5, "aumentada", transform=ax[1, 0].transAxes, rotation=90, va="center", ha="right")
    plt.tight_layout(); plt.show()


def curvas(res: dict):
    h = defaultdict(list)
    for hh in res["historia"]:
        for k, v in hh.items():
            h[k] += v
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.3))
    ax[0].plot(h["loss"], color="#141414", label="entrenamiento"); ax[0].plot(h["val_loss"], color="#e8731a", label="validación")
    ax[1].plot(h["accuracy"], color="#141414"); ax[1].plot(h["val_accuracy"], color="#e8731a")
    ax[0].set_title("Pérdida"); ax[1].set_title("Acierto"); ax[1].set_ylim(0, 1.02); ax[0].legend(frameon=False)
    if len(res["historia"]) > 1:
        for a in ax:
            a.axvline(len(res["historia"][0]["loss"]) - 0.5, color="#9aa3ad", ls="--", lw=1)
    for a in ax:
        a.spines[["top", "right"]].set_visible(False); a.set_xlabel("época")
    plt.show()


def confusion(res: dict):
    c = res["clases"]; m = np.zeros((len(c), len(c)), int)
    for a, b in zip(res["y"], res["pred"]):
        m[a, b] += 1
    fig, ax = plt.subplots(figsize=(1.3 * len(c) + 1, 1.2 * len(c) + 0.6))
    ax.imshow(m, cmap="Oranges")
    for i in range(len(c)):
        for j in range(len(c)):
            ax.text(j, i, m[i, j], ha="center", va="center", fontsize=13, fontweight="bold")
    ax.set_xticks(range(len(c)), c); ax.set_yticks(range(len(c)), c)
    ax.set_xlabel("predicho"); ax.set_ylabel("real"); ax.set_title("Matriz de confusión (prueba, int8)")
    plt.show()


def errores(res: dict, n: int = 12):
    """Fotos de prueba donde el modelo se equivocó (si no hay, muestra aciertos)."""
    test, y, p, c = res["split"]["test"], res["y"], res["pred"], res["clases"]
    idx = [i for i in range(len(test)) if p[i] != y[i]] or list(range(len(test)))
    idx = idx[:n]
    if not idx:
        return print("No hay fotos de prueba.")
    fig, ax = plt.subplots(1, len(idx), figsize=(1.7 * len(idx), 2.2), squeeze=False)
    for j, i in enumerate(idx):
        ax[0, j].imshow(recorte_centro(cargar(test[i][0]), res["cfg"].tam).numpy().astype("uint8")); ax[0, j].axis("off")
        ax[0, j].set_title(f"{c[p[i]]}\n(real: {c[y[i]]})", fontsize=8, color="#c0392b" if p[i] != y[i] else "#1e8449")
    plt.tight_layout(); plt.show()


def tabla():
    """Todos los experimentos, del mejor al peor (acierto int8, luego más rápido)."""
    import pandas as pd
    reg = EXPERIMENTOS / "registro.csv"
    if not reg.exists():
        return print("Aún no hay experimentos.")
    df = pd.read_csv(reg)
    return df.sort_values(["acierto_int8", "ms_placa"], ascending=[False, True]).reset_index(drop=True)


def comparar():
    """Acierto frente a tiempo estimado en la placa: arriba a la izquierda es lo mejor."""
    df = tabla()
    if df is None or len(df) == 0:
        return
    fig, ax = plt.subplots(figsize=(8, 4.5))
    col = ["#e8731a" if r else "#9aa3ad" for r in df["cabe_ram"]]
    ax.scatter(df["ms_placa"], df["acierto_int8"], s=df["kb_modelo"] / 2 + 20, c=col, edgecolor="#141414", alpha=0.85)
    for _, r in df.iterrows():
        ax.annotate(r["nombre"], (r["ms_placa"], r["acierto_int8"]), xytext=(6, 4), textcoords="offset points", fontsize=9)
    ax.axvline(2000, color="#c0392b", ls="--", lw=1); ax.text(2000, ax.get_ylim()[0], " meta 2 s", color="#c0392b", va="bottom")
    ax.set_xscale("log"); ax.set_xlabel("ms estimados por foto en la ESP32-CAM (escala log)"); ax.set_ylabel("acierto en prueba (int8)")
    ax.set_title("Naranja: cabe en RAM interna · gris: va a PSRAM · tamaño del punto: KB del modelo")
    ax.spines[["top", "right"]].set_visible(False)
    plt.show()
