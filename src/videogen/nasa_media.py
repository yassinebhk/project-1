"""B-roll REAL de la NASA (Image and Video Library) para canales de espacio.

El stock genérico (Pexels) casi nunca tiene lo que cuenta un vídeo de astronomía:
para "Titán" o "cuásar" devuelve paisajes o gente. La biblioteca pública de la NASA
(images-api.nasa.gov: gratis, sin clave) sí tiene la imagen exacta, y al ser
material real refuerza la veracidad del canal.

Cada imagen se convierte en un clip vertical con movimiento (paneo si es
apaisada, zoom suave si no). Si la NASA no devuelve nada útil, el llamador sigue
con el stock de siempre: este módulo nunca rompe un vídeo.

Activo por defecto en NASA_CHANNELS; NASA_BROLL=0 lo apaga, NASA_BROLL=1 lo
fuerza en cualquier canal.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import requests

from .models import VideoClip

SEARCH = "https://images-api.nasa.gov/search"
NASA_CHANNELS = {"YT_ESPACIO"}
CLIP_SECONDS = 8.0
W, H = 1080, 1920
MAX_PAN_ASPECT = 1.25   # una imagen más ancha se recorta al centro antes del paneo
MIN_SCORE = 1.5        # por debajo, mejor el stock de siempre
CREDIT_LINE = "Imágenes: NASA (images.nasa.gov)"
# Material de terceros alojado por la NASA: no es de dominio público → se salta.
_THIRD_PARTY = ("©", "copyright", "getty", "all rights reserved")
# Fotos de actos, ruedas de prensa y retratos: reales pero sin interés visual.
_BORING = ("portrait", "press conference", "briefing", "ceremony", "employees",
           "administrator", "visit", "tour", "award", "meeting", "podium", "logo")


def enabled() -> bool:
    flag = os.environ.get("NASA_BROLL", "").strip().lower()
    if flag in ("0", "false", "no"):
        return False
    if flag in ("1", "true", "yes"):
        return True
    return os.environ.get("YT_CHANNEL_PREFIX", "").strip() in NASA_CHANNELS


# Lo que suele ser espectacular a pantalla completa frente a lo que es material
# técnico (mapas rotulados, gráficas) o fotos de gente.
_GOOD = ("artist", "concept", "illustration", "hubble", "webb", "jwst", "nebula",
         "galaxy", "view of", "image of", "close-up", "surface", "storm", "aurora")
_BAD = ("team", "engineer", "control room", "mission control", "members", "scientists",
        "technician", "annotated", "labeled", "labelled", "chart", "graph", "diagram",
        "spectrum", "map", "radar", "infographic", "poster", "plot", "data", "model of",
        "workers", "crew", "astronaut candidates", "students")


def _score(text: str, query: str) -> float:
    words = [w for w in query.lower().split() if len(w) > 2]
    hits = sum(1 for w in words if w in text)
    score = 3.0 * hits / max(1, len(words))          # relevancia con lo que se narra
    score += sum(0.6 for g in _GOOD if g in text)
    score -= sum(1.2 for b in _BAD if b in text)
    return score


def _candidates(query: str, limit: int = 25) -> list[dict]:
    """Imágenes NASA para `query`, de más a menos aprovechable."""
    r = requests.get(SEARCH, params={"q": query, "media_type": "image",
                                     "page_size": limit}, timeout=20)
    if r.status_code != 200:
        return []
    out = []
    for it in r.json().get("collection", {}).get("items", []):
        data = (it.get("data") or [{}])[0]
        title = data.get("title", "")
        text = f"{title} {data.get('description', '')[:400]} {' '.join(data.get('keywords') or [])}".lower()
        if any(m in text for m in _THIRD_PARTY) or any(b in text for b in _BORING):
            continue
        hrefs = [l.get("href", "") for l in it.get("links", []) if l.get("render") == "image"]
        if data.get("nasa_id") and hrefs:
            out.append({"id": data["nasa_id"], "title": title, "thumb": hrefs[0],
                        "score": _score(text, query)})
    out.sort(key=lambda c: -c["score"])
    return [c for c in out if c["score"] >= MIN_SCORE]


def _download(item: dict, dest: Path) -> Path | None:
    """Baja la variante grande (la miniatura como último recurso)."""
    base = item["thumb"].rsplit("~", 1)[0]
    for url in (f"{base}~large.jpg", f"{base}~medium.jpg", item["thumb"]):
        try:
            r = requests.get(url, timeout=40)
        except requests.RequestException:
            continue
        if r.status_code == 200 and len(r.content) > 40_000:
            dest.write_bytes(r.content)
            return dest
    return None


def _image_to_clip(img: Path, dest: Path, keyword: str) -> VideoClip | None:
    from PIL import Image
    with Image.open(img) as im:
        iw, ih = im.size
    if min(iw, ih) < 600:
        return None  # demasiado pequeña: se vería pixelada a pantalla completa
    frames = int(CLIP_SECONDS * 30)
    if iw / ih > 0.75:
        # Apaisada o cuadrada: se ajusta al alto y la cámara la recorre de lado a lado.
        vf = (f"crop='min(iw,ih*{MAX_PAN_ASPECT})':ih,scale=-2:{H},"
              f"crop={W}:{H}:'(iw-{W})*t/{CLIP_SECONDS}':0,fps=30,format=yuv420p")
    else:
        # Vertical: recorte a pantalla completa + zoom suave (2x para evitar temblor).
        vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,"
              f"crop={W * 2}:{H * 2},"
              f"zoompan=z='min(1+0.10*on/{frames},1.10)':d={frames}:"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30,format=yuv420p")
    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(img), "-vf", vf,
           "-t", f"{CLIP_SECONDS:.2f}", "-c:v", "libx264", "-preset", "medium",
           "-crf", "20", "-pix_fmt", "yuv420p", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"  nasa: ffmpeg falló para '{keyword}': {proc.stderr[-200:]}")
        return None
    return VideoClip(path=str(dest), duration_seconds=CLIP_SECONDS, width=W, height=H,
                     keyword=f"nasa:{keyword}")


def search_clip(keyword: str, dest_dir: Path, used: set[str] | None = None) -> VideoClip | None:
    """Clip vertical a partir de la mejor imagen NASA para `keyword`, o None.
    `used` evita repetir la misma imagen dentro de un vídeo."""
    used = used if used is not None else set()
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        items = _candidates(keyword)
    except (requests.RequestException, ValueError) as e:
        print(f"  nasa: búsqueda falló para '{keyword}': {type(e).__name__}")
        return None
    for item in items:
        if item["id"] in used:
            continue
        key = hashlib.sha1(item["id"].encode()).hexdigest()[:12]
        img = _download(item, dest_dir / f"nasa_{key}.jpg")
        if not img:
            continue
        clip = _image_to_clip(img, dest_dir / f"nasa_{key}.mp4", keyword)
        if clip:
            used.add(item["id"])
            print(f"  nasa: '{keyword}' → {item['id']} «{item['title'][:50]}»")
            return clip
    return None
