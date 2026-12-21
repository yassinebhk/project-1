"""Canal de YouTube CORRECTO de cada prefijo de credenciales.

Fuente de verdad para que un token nunca suba vídeos a un canal que no es el
suyo. El 24/11/2026 se reautorizaron 10 canales en cadena y en la pantalla de
Google se eligió el canal equivocado en todos: los vídeos de un nicho acabaron
en el canal de otro durante un mes sin que nada avisara.

El channel id es lo único autoritativo (no cambia aunque el canal se renombre).
El título es el que YouTube/Google mostraba el 21/12/2026 y sirve para decirle al
usuario QUÉ elegir en la pantalla de Google, que no coincide con nuestros nombres
internos (p. ej. YT_BUSINESS es "Historia Oscura" para nosotros, pero el canal
sigue llamándose "Money Machines" hasta que se renombre en YouTube Studio).

⚠️ Duplicado en vercel-webhook/lib/expected-channels.js — cambiar los dos.
Canal nuevo: añadirlo aquí en cuanto tenga token (el healthcheck imprime su id).
"""
from __future__ import annotations

# prefijo -> (channel_id, título en YouTube/Google, handle)
EXPECTED_CHANNELS: dict[str, tuple[str, str, str]] = {
    "":                ("UC5iNCdnJRkJlI50nFlCrsjQ", "WaitWhy", "@waitwhy_ybb"),
    "YT_LEGAL":        ("UCmFA_3PvyGSjWhAEkmLSNPg", "TusDerechos ES", "@tusderechos_es"),
    "YT_AYUDAS":       ("UCseRd1X_cP2a01AdY3Oiclg", "AyudaGob ES", ""),
    "YT_POV":          ("UCf4Ep2W8GW47c3PDneTgkgQ", "TiempoAtras ES", "@tiempoatrases"),
    "YT_RANKING":      ("UC-m7JKid5ZdRjVBGhwYZxWg", "TopRanking ES", "@topranking_esp"),
    "YT_AMBIENT":      ("UCcTq6u2QK4_SzXSV4BvGvsw", "MenteEnCalma", ""),
    "YT_IA":           ("UCE_gkAXTleKlb-QzFrJgLWA", "Datos Increibles ES", "@datos_inreibles_es"),
    "YT_AITOOLS":      ("UCAZKI6Ors1zSft5zNel09jQ", "AI Tools Weekly", "@aitoolsweekly_en"),
    "YT_PADEL":        ("UCVmQYnB7onj1R_w2YmurhVw", "Padel Pro ES", "@padelproes"),
    "YT_SCAMS":        ("UCr5zXHFFUtgLiVP8AunSQmQ", "Alerta Estafas", ""),
    "YT_AINEWS":       ("UCw-BkrtnLhLX94k02p7skKQ", "AI Decoded", ""),
    "YT_BUSINESS":     ("UCmlXM4yeNCNO9mMnmcQv4DQ", "Money Machines", "@money_machines_en"),
    "YT_GEOGRAPHY":    ("UCd-0bq2vAtytjwgeFzAEOkA", "Map Decoded", ""),
    "YT_COMPARE":      ("UC2nfn5ToBX5z16RBgyNZKvw", "Scale Compare", "@scale_compare"),
    "YT_MISTERIOS":    ("UCAGhiMNjO0AzNpeiZXkgyTA", "Enigmas ES", "@enigmas_es"),
    "YT_SESGOS":       ("UCd-MT58KjARS22-G6phYOtg", "Mente Racional", "@menteracional-es"),
    "YT_CURIOSIDADES": ("UC3iPCkNtG60cBgiNyihguvg", "Qué pasaría si?", "@quepasariasi-videos-es"),
    "YT_ESPACIO":      ("UC6VsFnsK0O7zQe28XqEHRJw", "Cosmos Videos ES", "@cosmos_videos_es"),
    "YT_STOIC":        ("UCm-ii8eAhySWZh6PORjd1CQ", "Stoic Mind", "@stoicmind_videos"),
}


def google_name(prefix: str) -> str:
    """Nombre que hay que elegir en la pantalla de Google para este prefijo."""
    exp = EXPECTED_CHANNELS.get(prefix)
    if not exp:
        return ""
    return f"«{exp[1]}»" + (f" ({exp[2]})" if exp[2] else "")


def check_channel(prefix: str, channel_id: str, title: str = "") -> str | None:
    """None si el canal `channel_id` es válido para `prefix`; si no, el motivo."""
    exp = EXPECTED_CHANNELS.get(prefix)
    got = f"«{title}»" if title else channel_id
    if exp:
        if channel_id == exp[0]:
            return None
        return (f"CRUZADO: el token apunta a {got} y debe apuntar a "
                f"{google_name(prefix)}")
    for other, (cid, otitle, _h) in EXPECTED_CHANNELS.items():
        if cid == channel_id and other != prefix:
            return (f"CRUZADO: el token apunta a {got}, que es el canal de "
                    f"{other or 'WaitWhy (principal)'}")
    return None
