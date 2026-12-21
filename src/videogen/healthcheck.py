"""Health-check preventivo del ecosistema.

Chequea cada 6h el estado de TODOS los servicios externos y creds:
  - LLMs: Gemini, OpenRouter, Groq
  - Media APIs: Pixabay, Pollinations, Pexels
  - Social: IG, Threads, Bluesky, Mastodon
  - YouTube: los 9 canales (creds válidas + token no expirado)

Notif Telegram con estado ✅/❌ + acción sugerida cuando algo huele mal.

Objetivo: detectar problemas ANTES de que un cron real falle y perdamos
un slot de publicación. Filosofía: cada fallo hoy = video perdido mañana.
"""
from __future__ import annotations

import os
from typing import Any, Callable

# Timeout corto — health-check debe ser rápido. Si algo tarda >10s ya
# lo consideramos degradado.
_TIMEOUT = 10


def _safe(fn: Callable[[], tuple[bool, str]], name: str) -> dict:
    """Ejecuta el check protegido. Devuelve dict con status/detail."""
    try:
        ok, detail = fn()
        return {"ok": ok, "detail": detail[:200] if detail else ""}
    except Exception as e:
        return {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:150]}"}


# ─── LLMs ───

def _check_gemini() -> tuple[bool, str]:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return False, "no GEMINI_API_KEY"
    import requests
    r = requests.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        params={"key": key}, timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        n = len(r.json().get("models", []))
        return True, f"{n} modelos disponibles"
    return False, f"HTTP {r.status_code}: {r.text[:80]}"


def _check_openrouter() -> tuple[bool, str]:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        return False, "no OPENROUTER_API_KEY"
    import requests
    r = requests.get(
        "https://openrouter.ai/api/v1/auth/key",
        headers={"Authorization": f"Bearer {key}"}, timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        return True, "auth OK"
    return False, f"HTTP {r.status_code}"


def _check_groq() -> tuple[bool, str]:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return False, "no GROQ_API_KEY"
    import requests
    r = requests.get(
        "https://api.groq.com/openai/v1/models",
        headers={"Authorization": f"Bearer {key}"}, timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        return True, "auth OK"
    return False, f"HTTP {r.status_code}"


# ─── Media APIs ───

def _check_pixabay() -> tuple[bool, str]:
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return False, "no PIXABAY_API_KEY"
    import requests
    _UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
    # OJO 20/09: Pixabay CERRÓ su API de audio (403). Su uso real ahora es sólo
    # imágenes (fallback de Pexels), así que chequeamos ESE endpoint. La música
    # se sirve por Freesound (ver _check_freesound). Body es text/html con JSON dentro.
    try:
        r = requests.get("https://pixabay.com/api/",
                         params={"key": key, "q": "nature", "per_page": 3, "image_type": "photo"},
                         headers={"User-Agent": _UA}, timeout=_TIMEOUT)
        data = r.json()
    except Exception as e:
        return False, f"error: {str(e)[:50]}"
    if r.status_code == 200 and isinstance(data, dict) and "hits" in data:
        return True, f"imágenes OK ({data.get('totalHits', 0)} hits)"
    return False, f"HTTP {r.status_code}: {str(data)[:50]}"


def _check_r2() -> tuple[bool, str]:
    """Uso de R2 (host IG). Alerta si nos acercamos a los 10GB gratis (no debería,
    con la auto-limpieza de mp4 > 2 días). Si no está configurado → ok (usa catbox)."""
    acct = os.environ.get("R2_ACCOUNT_ID", "").strip()
    akey = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    skey = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    bucket = os.environ.get("R2_BUCKET", "").strip()
    if not all([acct, akey, skey, bucket]):
        return True, "no configurado (IG usa catbox)"
    try:
        import boto3
        from botocore.config import Config
        s3 = boto3.client("s3", endpoint_url=f"https://{acct}.r2.cloudflarestorage.com",
                          aws_access_key_id=akey, aws_secret_access_key=skey,
                          config=Config(signature_version="s3v4"), region_name="auto")
        total = n = 0
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for obj in page.get("Contents", []):
                total += obj["Size"]; n += 1
        gb = total / 1e9
        return (gb < 8.0), f"{gb:.2f}GB / 10GB gratis · {n} objetos"
    except Exception as e:
        return False, f"error: {str(e)[:50]}"


def _check_freesound() -> tuple[bool, str]:
    key = os.environ.get("FREESOUND_API_KEY", "").strip()
    if not key:
        return False, "no FREESOUND_API_KEY"
    import requests
    try:
        r = requests.get("https://freesound.org/apiv2/search/text/",
                         headers={"Authorization": f"Token {key}"},
                         params={"query": "upbeat", "page_size": 3, "fields": "id"},
                         timeout=_TIMEOUT)
        data = r.json()
        if r.status_code == 200 and "results" in data:
            return True, f"música OK ({data.get('count', 0)} results)"
        return False, f"HTTP {r.status_code}: {str(data)[:50]}"
    except Exception as e:
        return False, f"error: {str(e)[:50]}"


def _check_pollinations() -> tuple[bool, str]:
    import requests
    r = requests.get(
        "https://image.pollinations.ai/prompt/test",
        params={"width": 128, "height": 128, "nologo": "true"},
        timeout=_TIMEOUT,
    )
    ct = r.headers.get("content-type", "")
    if r.status_code == 200 and "image" in ct:
        return True, f"servicio OK ({len(r.content)}b)"
    return False, f"HTTP {r.status_code} ct={ct[:30]}"


def _check_pexels() -> tuple[bool, str]:
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return False, "no PEXELS_API_KEY (fallback Pollinations aún operativo)"
    import requests
    r = requests.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": key},
        params={"query": "test", "per_page": 1}, timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        return True, "auth OK"
    return False, f"HTTP {r.status_code}"


# ─── Social ───

def _check_instagram() -> tuple[bool, str]:
    tok = os.environ.get("IG_TOKEN", "").strip()
    uid = os.environ.get("IG_USER_ID", "").strip()
    if not tok or not uid:
        return False, "no IG_TOKEN / IG_USER_ID"
    import requests
    r = requests.get(
        f"https://graph.instagram.com/v21.0/{uid}",
        params={"fields": "username", "access_token": tok},
        timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        return True, f"@{r.json().get('username','?')}"
    return False, f"HTTP {r.status_code} — token quizá caducado (IG dura 60d)"


def _check_threads() -> tuple[bool, str]:
    tok = os.environ.get("THREADS_TOKEN", "").strip() or \
          os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not tok:
        return False, "no THREADS_TOKEN"
    import requests
    r = requests.get(
        "https://graph.threads.net/v1.0/me",
        params={"fields": "username", "access_token": tok},
        timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        return True, f"@{r.json().get('username','?')}"
    return False, f"HTTP {r.status_code} — token quizá caducado"


def _check_bluesky() -> tuple[bool, str]:
    handle = os.environ.get("BLUESKY_HANDLE", "").strip()
    pwd = os.environ.get("BLUESKY_APP_PASSWORD", "").strip()
    if not handle or not pwd:
        return False, "no BLUESKY_HANDLE/APP_PASSWORD"
    try:
        from atproto import Client
        c = Client()
        c.login(handle, pwd)
        return True, f"@{handle}"
    except Exception as e:
        return False, f"login fail: {str(e)[:80]}"


def _check_cronjob_pat_expiry() -> tuple[bool, str]:
    """Alerta si el PAT de cron-job.org está cerca de expirar.

    El PAT actual expira 2027-09-16 (memoria: `Renovar PAT cron-job.org
    antes de 16/09/2027`). Sin renovar → los cron externos que triggean
    los workflows GH via API dejan de funcionar y el ecosistema queda en
    silencio.

    Devuelve:
      - ok=True  · verde si >30 días de margen
      - ok=True  · amarillo (con detail alertando) si 14-30 días
      - ok=False · rojo si <=14 días (aparece en 'Servicios caídos')
    """
    from datetime import date
    EXPIRY = date(2027, 9, 16)
    today = date.today()
    days_left = (EXPIRY - today).days
    if days_left <= 0:
        return False, f"⚠️ EXPIRADO hace {-days_left}d — renovar YA en cron-job.org"
    if days_left <= 14:
        return False, f"⚠️ EXPIRA en {days_left}d ({EXPIRY.isoformat()}) — renovar PAT"
    if days_left <= 30:
        return True, f"⚠ {days_left}d hasta expirar ({EXPIRY.isoformat()})"
    return True, f"{days_left}d hasta expirar"


def _check_mastodon() -> tuple[bool, str]:
    tok = os.environ.get("MASTODON_ACCESS_TOKEN", "").strip()
    inst = os.environ.get("MASTODON_INSTANCE", "https://mastodon.social").rstrip("/")
    if not tok:
        return False, "no MASTODON_ACCESS_TOKEN"
    import requests
    r = requests.get(
        f"{inst}/api/v1/accounts/verify_credentials",
        headers={"Authorization": f"Bearer {tok}"}, timeout=_TIMEOUT,
    )
    if r.status_code == 200:
        return True, f"@{r.json().get('username','?')}@{inst.split('//')[-1]}"
    return False, f"HTTP {r.status_code}"


# ─── YouTube (9 canales) ───

YT_CHANNELS = [
    ("", "WaitWhy"),
    ("YT_LEGAL", "TusDerechos ES"),
    ("YT_AYUDAS", "AyudaGob"),
    ("YT_POV", "TiempoAtrás ES"),
    ("YT_RANKING", "TopRanking ES"),
    ("YT_AMBIENT", "MenteEnCalma"),
    ("YT_IA", "Datos Increíbles ES"),
    ("YT_MISTERIOS", "Enigmas ES"),
    ("YT_SESGOS", "Mente Racional"),
    ("YT_CURIOSIDADES", "¿Qué Pasaría Si?"),
    ("YT_ESPACIO", "Cosmos Videos ES"),
    ("YT_STOIC", "Stoic Mind"),
    ("YT_AITOOLS", "AI Tools Weekly"),
    ("YT_PADEL", "Pádel Pro ES"),
    ("YT_SCAMS", "Alerta Estafas"),
    ("YT_AINEWS", "Tu Cuerpo Increíble"),
    ("YT_BUSINESS", "Historia Oscura"),
    ("YT_GEOGRAPHY", "Reino Salvaje"),
    ("YT_COMPARE", "Scale Compare"),
    ("YT_TRUECRIME", "Convicted (True Crime EN)"),
    ("YT_HOWMADE", "Factory Decoded"),
    ("YT_PERSUASION", "Mind Signals"),
]


# Identidad real (channel id/título/handle) a la que apunta el token de cada
# prefijo, rellenada por _check_youtube_channel en cada run.
_YT_IDENTITY: dict[str, dict] = {}

# Vídeos de referencia: subidos por cada canal ANTES del reauth masivo del
# 24/11/2026 y exclusivos de su platform key en stats_history. El canal dueño de
# ese vídeo es el canal CORRECTO del prefijo, aunque hoy su token apunte a otro.
_REF_VIDEOS: dict[str, str] = {
    "YT_BUSINESS": "G4GytWJ2fRY",
    "YT_GEOGRAPHY": "FKCkbQa7Gro",
    "YT_CURIOSIDADES": "i9W2wTNRu9s",
    "YT_ESPACIO": "dF11svZ0Ygg",
    "YT_RANKING": "zipgNFVR5xk",
    "YT_LEGAL": "pnkPiGdixmQ",
    "YT_STOIC": "FC7PDcrpaTQ",
    "YT_AYUDAS": "AodmIv2_ooc",
    "YT_SESGOS": "P_FlJdsC1PQ",
}


def _crossed_tokens() -> dict[str, list[str]]:
    """channel_id -> [nombres] cuando ≥2 prefijos apuntan al MISMO canal físico."""
    names = {prefix: name for prefix, name in YT_CHANNELS}
    by_id: dict[str, list[str]] = {}
    for prefix, ident in _YT_IDENTITY.items():
        by_id.setdefault(ident["id"], []).append(names.get(prefix, prefix))
    return {cid: ns for cid, ns in by_id.items() if len(ns) > 1}


def _print_reference_owners() -> None:
    """Diagnóstico: a qué canal pertenece el vídeo de referencia de cada prefijo."""
    if not _YT_IDENTITY:
        return
    prev = os.environ.get("YT_CHANNEL_PREFIX", "")
    try:
        prefix = next(iter(_YT_IDENTITY))
        if prefix:
            os.environ["YT_CHANNEL_PREFIX"] = prefix
        else:
            os.environ.pop("YT_CHANNEL_PREFIX", None)
        from .upload_youtube import _get_credentials
        import googleapiclient.discovery
        yt = googleapiclient.discovery.build("youtube", "v3", credentials=_get_credentials())
        r = yt.videos().list(part="snippet", id=",".join(_REF_VIDEOS.values())).execute()
        owner = {it["id"]: it.get("snippet", {}) for it in r.get("items", [])}
        for pfx, vid in _REF_VIDEOS.items():
            sn = owner.get(vid)
            cur = _YT_IDENTITY.get(pfx, {})
            if not sn:
                print(f"  YT-REF {pfx}: vídeo {vid} no encontrado (¿borrado/privado?)")
                continue
            ok = "OK" if cur.get("id") == sn.get("channelId") else "CRUZADO"
            print(f"  YT-REF {pfx}: canal correcto «{sn.get('channelTitle')}» "
                  f"{sn.get('channelId')} | token actual «{cur.get('title')}» "
                  f"{cur.get('id')} -> {ok}")
    except Exception as e:
        print(f"  YT-REF diagnóstico falló (no crítico): {e}")
    finally:
        if prev:
            os.environ["YT_CHANNEL_PREFIX"] = prev
        else:
            os.environ.pop("YT_CHANNEL_PREFIX", None)


def send_reauth_all(only: list[str] | None = None) -> int:
    """Fuerza el envío de los botones de reautorización de los canales indicados
    (aunque el token esté válido). Útil para añadir un scope nuevo, p.ej.
    yt-analytics.readonly. `only` = lista de nombres (ej. ['WaitWhy']); None = todos."""
    chans = YT_CHANNELS
    if only:
        chans = [(p, n) for (p, n) in YT_CHANNELS if n in only]
    return _send_reauth_buttons({name: {"ok": False} for _p, name in chans})


def _check_youtube_channel(prefix: str, name: str) -> tuple[bool, str]:
    prev = os.environ.get("YT_CHANNEL_PREFIX", "")
    if prefix:
        os.environ["YT_CHANNEL_PREFIX"] = prefix
    else:
        os.environ.pop("YT_CHANNEL_PREFIX", None)
    try:
        from .upload_youtube import _get_credentials
        import googleapiclient.discovery
        creds = _get_credentials()
        yt = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
        r = yt.channels().list(part="id,snippet", mine=True).execute()
        items = r.get("items", [])
        if items:
            sn = items[0].get("snippet", {}) or {}
            ident = {"id": items[0]["id"], "title": sn.get("title", ""),
                     "handle": sn.get("customUrl", "")}
            _YT_IDENTITY[prefix] = ident
            # Nombre REAL en YouTube (el que Google enseña al autorizar): puede no
            # coincidir con nuestra etiqueta interna si el canal se renombró o no.
            print(f"  YT-IDENT {prefix or 'YT(principal)'} [{name}] -> "
                  f"«{ident['title']}» {ident['handle']} {ident['id']}")
            return True, f"«{ident['title']}» {ident['handle']}"
        return False, "channels.list vacío"
    finally:
        if prev:
            os.environ["YT_CHANNEL_PREFIX"] = prev
        else:
            os.environ.pop("YT_CHANNEL_PREFIX", None)


# ─── Runner principal ───

def _send_reauth_buttons(yt_results: dict) -> int:
    """Por CADA canal YT con token caído, manda a Telegram un BOTÓN de reauth
    específico de ese canal (abre el OAuth del canal y actualiza SU secret).

    Requiere WEBHOOK_URL (flujo web OAuth por-canal) + TELEGRAM_BOT_TOKEN/CHAT_ID.
    """
    import requests
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    webhook = os.environ.get("WEBHOOK_URL", "").rstrip("/")
    if not (token and chat and webhook):
        print("  reauth: falta WEBHOOK_URL/TELEGRAM_* — no puedo mandar botones")
        return 0
    def _post(text, kb):
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": text, "parse_mode": "HTML",
                                "reply_markup": kb}, timeout=15)
            return True
        except Exception as e:
            print(f"  reauth button post fail: {e}")
            return False

    name_to_prefix = {name: prefix for prefix, name in YT_CHANNELS}
    down = [(name, name_to_prefix.get(name, "")) for name, r in yt_results.items() if not r.get("ok")]
    down_prefixed = [(n, p) for (n, p) in down if p]  # el principal (prefix "") va aparte
    sent = 0

    # 🔐 Con ≥2 caídos: UN SOLO mensaje con "RENOVAR TODOS" + el fix permanente.
    # Antes se mandaba 1 consolidado + N individuales = hasta 11 msg/run × 4 runs/día
    # = ~44 msg/día → fatiga de notificaciones (el user los ignoraba o muteaba el
    # chat). Ahora 1 claro y accionable. El aviso ENSEÑA la causa raíz: estos canales
    # caen cada 7 días porque su proyecto OAuth está en "Testing"; publicarlo a
    # "In production" acaba con el problema (ver memoria oauth-testing-mode-caduca-tokens-7d).
    if len(down_prefixed) >= 2:
        allp = ",".join(p for _, p in down_prefixed)
        url = f"{webhook}/api/yt-auth?t={chat}&channels={allp}"
        lst = "\n".join(f"• {n}" for n, _ in down_prefixed)
        kb = {"inline_keyboard": [[{"text": f"🔐 RENOVAR TODOS ({len(down_prefixed)})", "url": url}]]}
        text = (f"🚨 <b>{len(down_prefixed)} tokens YT caducados</b>\n"
                f"Toca para renovarlos TODOS en cadena (Google te pedirá elegir cada canal, "
                f"uno tras otro):\n{lst}\n\n"
                f"💡 <b>Para que dejen de caducar</b>: su proyecto OAuth está en modo "
                f"<i>Testing</i> (Google revoca el token cada 7 días). En Google Cloud "
                f"Console → <i>OAuth consent screen</i> → <b>PUBLISH APP</b> (In production) "
                f"y no habrá que renovar más.")
        if _post(text, kb):
            sent += 1
        return sent  # con varios caídos, evita el flood de botones individuales

    # Solo 1 caído → botón individual (incluye el principal, prefix "")
    for name, prefix in down:
        url = f"{webhook}/api/yt-auth?t={chat}"
        if prefix:
            url += f"&channel={prefix}"
        kb = {"inline_keyboard": [[{"text": f"🔐 Renovar · {name}", "url": url}]]}
        text = (f"🔸 <b>{name}</b> — token YT caducado. Toca para renovar "
                f"(elige <b>{name}</b> en Google).")
        if _post(text, kb):
            sent += 1
    return sent


def check_all() -> dict[str, Any]:
    """Ejecuta todos los checks y notifica Telegram con resumen."""
    from .notify_batch import add

    print("🩺 healthcheck: iniciando…")

    llms = {
        "Gemini":       _safe(_check_gemini, "Gemini"),
        "OpenRouter":   _safe(_check_openrouter, "OpenRouter"),
        "Groq":         _safe(_check_groq, "Groq"),
    }
    # Pexels 429 = rate-limit transitorio (una tanda de catchup acaba de agotar
    # el límite 200 req/h), NO una caída: el pipeline ya reintenta con backoff y
    # Pollinations cubre imágenes. Lo marcamos 🟡 pendiente para no tumbar el run
    # entero (exit!=0) ni disparar auto-retries por una falsa alarma.
    _pexels = _safe(_check_pexels, "Pexels")
    if not _pexels["ok"] and "429" in _pexels["detail"]:
        _pexels = {
            "ok": True,
            "pending": True,
            "detail": "429 rate-limit (transitorio; pipeline reintenta + fallback Pollinations)",
        }
    media = {
        "Pixabay(img)": _safe(_check_pixabay, "Pixabay"),
        "Pollinations": _safe(_check_pollinations, "Pollinations"),
        "Pexels":       _pexels,
        "Freesound(música)": _safe(_check_freesound, "Freesound"),
        "R2(IG host)":  _safe(_check_r2, "R2"),
    }
    social = {
        "Instagram":    _safe(_check_instagram, "Instagram"),
        "Threads":      _safe(_check_threads, "Threads"),
        "Bluesky":      _safe(_check_bluesky, "Bluesky"),
        "Mastodon":     _safe(_check_mastodon, "Mastodon"),
    }
    ops = {
        "cron-job.org PAT": _safe(_check_cronjob_pat_expiry, "PAT"),
    }
    yt = {}
    for prefix, name in YT_CHANNELS:
        # Canal pre-cableado SIN token todavía → pendiente de configurar, NO caducado.
        # (Sin esta guarda, los canales NO-OP salían como ❌ y disparaban reauth falso.)
        tok_var = (prefix + "_REFRESH_TOKEN") if prefix else "YT_REFRESH_TOKEN"
        if not os.environ.get(tok_var, "").strip():
            yt[name] = {"ok": True, "detail": "pendiente (sin token aún)", "pending": True}
            continue
        yt[name] = _safe(lambda p=prefix, n=name: _check_youtube_channel(p, n), name)

    def _fmt_group(title: str, items: dict) -> list[str]:
        lines = [f"<b>{title}</b>"]
        for name, r in items.items():
            icon = "🟡" if r.get("pending") else ("✅" if r["ok"] else "❌")
            detail = r["detail"] if r["detail"] else ""
            lines.append(f"  {icon} {name}: {detail[:80]}")
        return lines

    lines = ["🩺 <b>Health-check ecosistema</b>", ""]
    lines += _fmt_group("LLMs", llms) + [""]
    lines += _fmt_group("Media", media) + [""]
    lines += _fmt_group("Social", social) + [""]
    lines += _fmt_group("Ops", ops) + [""]
    lines += _fmt_group("YouTube canales", yt) + [""]

    # Tokens cruzados: dos prefijos autorizados sobre el MISMO canal físico → los
    # vídeos de varios nichos acaban en un solo canal y las stats se duplican.
    crossed = _crossed_tokens()
    if crossed:
        lines.append("🚨 <b>Tokens cruzados (mismo canal físico)</b>")
        for cid, ns in crossed.items():
            lines.append(f"  • {' = '.join(ns)}")
        lines.append("")
    _print_reference_owners()

    # Alertas urgentes agrupadas — para que el user vea de un vistazo
    # qué necesita acción MANUAL YA
    down = []
    for group in (llms, media, social, ops, yt):
        for name, r in group.items():
            if not r["ok"]:
                down.append(name)
    if down:
        lines.append(f"⚠️ <b>Servicios caídos ({len(down)})</b>: {', '.join(down)}")
    else:
        lines.append("✨ <b>Todo verde</b> — ecosistema al 100%")

    msg = "\n".join(lines)
    add(msg)
    print(msg)

    # 🔐 Botón de reauth POR CANAL para cada YT con token caducado → llega solo
    # a Telegram, uno por canal (petición user 19/09).
    yt_down = [n for n, r in yt.items() if not r["ok"]]
    if yt_down:
        n_btn = _send_reauth_buttons(yt)
        print(f"  reauth: {n_btn} botones enviados para {yt_down}")

    return {
        "llms": llms, "media": media, "social": social, "ops": ops,
        "youtube": yt, "down_count": len(down), "down_services": down,
    }
