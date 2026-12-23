"""Cuarentena de vídeos subidos al canal equivocado (tokens cruzados nov-dic 2026).

Mientras los refresh tokens estuvieron cruzados, varios canales recibieron vídeos
de otro nicho (p. ej. música ASMR y rankings TOP 10 en Cosmos). Ese contenido
ajeno diluye la temática del canal. Este módulo los localiza por título + ventana
de fechas y los pasa a PRIVADO (reversible desde YouTube Studio; no borra nada).

Uso (vía workflow run-channel, con YT_CHANNEL_PREFIX en extra_env):
    videogen quarantine-misplaced            # simulacro: solo lista
    videogen quarantine-misplaced --apply    # los pone en privado
"""
from __future__ import annotations

import re

# Ventana en la que hubo tokens cruzados (fechas de publicación, UTC).
SINCE = "2026-11-24"
UNTIL = "2026-12-22"

# Título que delata contenido AJENO al canal, por prefijo. Solo canales donde el
# contenido intruso es inconfundible; el resto se deja como está.
MISPLACED_PATTERNS: dict[str, str] = {
    # Cosmos recibió ASMR/música (MenteEnCalma) y rankings (TopRanking).
    "YT_ESPACIO": (r"(?i)\bTOP\s*\d+\b|\bm[uú]sica\b|\b\d{3}\s*hz\b|\blluvia\b|\bondas\b|"
                   r"\bchimenea\b|\bpiano\b|\bfrecuencia\b|\basmr\b|\bruido\b|\bdormir\b|"
                   r"\bmeditaci[oó]n\b|\bmeditar\b|\byoga\b|\brelaj|\bcuencos\b|\bsanaci|\bbeats\b|\b14 minutos\b"),
    # Mente Racional recibió ayudas/subvenciones (AyudaGob).
    "YT_SESGOS": (r"(?i)\bTOP\s*\d+\b|\bayudas?\b|subvenci|\baut[oó]nomos?\b|predoctoral|"
                  r"\bbecas?\b|\bbonos?\b|€/mes|\bSEPE\b|· #1$"),
}


def _uploads(yt, since: str, until: str) -> list[dict]:
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()["items"][0]
    print(f"  canal: «{ch['snippet']['title']}» {ch['id']}")
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    out, token = [], None
    while True:
        r = yt.playlistItems().list(part="snippet,contentDetails", playlistId=pl,
                                    maxResults=50, pageToken=token).execute()
        stop = False
        for it in r.get("items", []):
            day = (it["contentDetails"].get("videoPublishedAt")
                   or it["snippet"]["publishedAt"])[:10]
            if day < since:
                stop = True  # la lista de subidas viene de más nuevo a más viejo
                continue
            if day <= until:
                out.append({"id": it["contentDetails"]["videoId"], "day": day,
                            "title": it["snippet"]["title"]})
        token = r.get("nextPageToken")
        if stop or not token:
            return out


def run(apply: bool = False, since: str = SINCE, until: str = UNTIL) -> dict:
    from googleapiclient.discovery import build
    from .upload_youtube import _channel_prefix, _get_credentials

    prefix = _channel_prefix()
    pattern = MISPLACED_PATTERNS.get(prefix)
    if not pattern:
        raise SystemExit(f"quarantine: sin patrón para '{prefix}' "
                         f"(definidos: {sorted(MISPLACED_PATTERNS)})")
    yt = build("youtube", "v3", credentials=_get_credentials(), cache_discovery=False)
    vids = _uploads(yt, since, until)
    rx = re.compile(pattern)
    bad = [v for v in vids if rx.search(v["title"])]
    keep = [v for v in vids if not rx.search(v["title"])]
    print(f"  {prefix}: {len(vids)} subidas en {since}..{until} · "
          f"{len(bad)} ajenas · {len(keep)} propias")
    for v in keep:
        print(f"    SE QUEDA  {v['day']} {v['id']} {v['title'][:70]}")
    done = failed = 0
    for v in bad:
        if not apply:
            print(f"    AJENO     {v['day']} {v['id']} {v['title'][:70]}")
            continue
        try:
            cur = yt.videos().list(part="status", id=v["id"]).execute()["items"][0]["status"]
            if cur.get("privacyStatus") == "private":
                print(f"    ya privado {v['id']}")
                continue
            cur["privacyStatus"] = "private"
            yt.videos().update(part="status", body={"id": v["id"], "status": cur}).execute()
            done += 1
            print(f"    → PRIVADO {v['day']} {v['id']} {v['title'][:70]}")
        except Exception as e:  # cuota / scope insuficiente: seguir con el resto
            failed += 1
            print(f"    ❌ {v['id']}: {type(e).__name__}: {str(e)[:160]}")
    print(f"  quarantine: apply={apply} privados={done} fallos={failed}")
    return {"total": len(vids), "misplaced": len(bad), "done": done, "failed": failed}
