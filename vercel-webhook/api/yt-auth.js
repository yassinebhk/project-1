// Inicia el flow OAuth con Google. Redirige al usuario a la pantalla de
// autorización de Google. Cuando Google acepte, redirige a /api/yt-auth-callback.
//
// Uso: se accede desde el botón inline de Telegram (o directo desde el móvil).
// La URL incluye ?t=<TOKEN> firmado con STATE_SECRET para evitar que un
// desconocido inicie el flow (auth previa).
//
// Env vars requeridas en Vercel:
//   YT_CLIENT_ID      - de tu OAuth Client Google (mismo del pipeline)
//   STATE_SECRET      - random 32 bytes hex (yo genero uno al deploy)
//   VERCEL_URL        - auto-set por Vercel (o VERCEL_BRANCH_URL)

import crypto from "node:crypto";
import { EXPECTED_CHANNELS, escapeHtml } from "../lib/expected-channels.js";

const SCOPES = [
  "https://www.googleapis.com/auth/youtube.upload",
  "https://www.googleapis.com/auth/youtube.readonly",
  "https://www.googleapis.com/auth/youtube.force-ssl",
  "https://www.googleapis.com/auth/yt-analytics.readonly",
];

function signState(payload, secret) {
  const body = Buffer.from(JSON.stringify(payload)).toString("base64url");
  const sig = crypto.createHmac("sha256", secret).update(body).digest("base64url");
  return `${body}.${sig}`;
}

export default function handler(req, res) {
  const clientId = process.env.YT_CLIENT_ID;
  const stateSecret = process.env.STATE_SECRET;
  if (!clientId || !stateSecret) {
    return res.status(500).json({ error: "missing YT_CLIENT_ID or STATE_SECRET env" });
  }

  // Autorización previa: la URL trae ?t=<AUTHORIZED_CHAT_ID> — verifica sea el
  // chat autorizado del user (evita que alguien random inicie el flow).
  const providedT = String(req.query.t || "");
  const authorizedChat = String(process.env.AUTHORIZED_CHAT_ID || "");
  if (!providedT || providedT !== authorizedChat) {
    return res.status(403).json({
      error: "not authorized",
      hint: "usa el enlace que envió el bot",
    });
  }

  // Canal(es) a reautorizar. Vacío = canal principal (YT_REFRESH_TOKEN).
  //   ?channel=YT_MOTOR              → uno solo
  //   ?channels=YT_MOTOR,YT_RANKING  → cadena: renueva TODOS (el 1º ahora, el resto
  //                                     encadenados vía el callback → "Renovar TODOS")
  // Whitelist estricta: solo prefijos YT_* → solo puede escribir secrets YT_*_*.
  const RE_CH = /^YT_[A-Z0-9_]{1,30}$/;
  let channel = String(req.query.channel || "");
  let queue = [];
  const channelsParam = String(req.query.channels || "");
  if (channelsParam) {
    const list = channelsParam.split(",").map((s) => s.trim()).filter(Boolean);
    for (const c of list) {
      if (!RE_CH.test(c)) {
        return res.status(400).json({ error: `invalid channel in list: ${c}` });
      }
    }
    channel = list[0] || "";
    queue = list.slice(1);
  }
  if (channel && !RE_CH.test(channel)) {
    return res.status(400).json({ error: "invalid channel param" });
  }

  // Página previa: dice QUÉ canal elegir en la pantalla de Google. Nuestros
  // nombres internos (Historia Oscura…) no coinciden con los que enseña Google
  // (Money Machines…), y sin esto era imposible acertar en una cadena de 10.
  // El botón vuelve a esta misma URL con &go=1, que ya redirige a Google.
  const exp = EXPECTED_CHANNELS[channel];
  if (exp && String(req.query.go || "") !== "1") {
    const qs = new URLSearchParams({ t: providedT, go: "1" });
    if (channelsParam) qs.set("channels", channelsParam);
    else if (channel) qs.set("channel", channel);
    const total = queue.length + 1;
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    return res.status(200).send(`<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Elige el canal</title>
<style>
body{margin:0;font-family:-apple-system,system-ui,sans-serif;background:#f7f7f9;
     display:flex;align-items:center;justify-content:center;min-height:100vh;padding:20px}
.card{background:#fff;border-radius:18px;padding:32px;max-width:440px;text-align:center;
      box-shadow:0 8px 30px rgba(0,0,0,.08)}
p{color:#4b5563;line-height:1.5;margin:0 0 14px}
.name{font-size:28px;font-weight:700;color:#111827;margin:6px 0 4px;overflow-wrap:anywhere}
.handle{color:#6b7280;margin:0 0 20px}
a.btn{display:inline-block;background:#2563eb;color:#fff;padding:14px 26px;border-radius:12px;
      text-decoration:none;font-weight:600}
small{display:block;color:#9ca3af;margin-top:18px;line-height:1.4}
</style></head><body><div class="card">
<p>${total > 1 ? `Quedan ${total} canales. ` : ""}En la siguiente pantalla de Google elige el canal:</p>
<div class="name">${escapeHtml(exp[1])}</div>
<div class="handle">${escapeHtml(exp[2] || "")}</div>
<a class="btn" href="/api/yt-auth?${escapeHtml(qs.toString())}">Continuar a Google</a>
<small>Uso interno: ${escapeHtml(channel || "principal")}. Si eliges otro canal, se rechaza y no se guarda nada.</small>
</div></body></html>`);
  }

  // Redirect URI: absoluto al mismo dominio
  const host = req.headers["x-forwarded-host"] || req.headers.host;
  const proto = req.headers["x-forwarded-proto"] || "https";
  const redirectUri = `${proto}://${host}/api/yt-auth-callback`;

  // State para prevenir CSRF + carry del chat_id (info)
  const state = signState(
    { chat_id: authorizedChat, channel, queue, ts: Date.now() },
    stateSecret,
  );

  const params = new URLSearchParams({
    client_id: clientId,
    redirect_uri: redirectUri,
    response_type: "code",
    scope: SCOPES.join(" "),
    access_type: "offline",
    prompt: "consent",  // fuerza que Google devuelva refresh_token siempre
    state,
  });

  return res.redirect(302, `https://accounts.google.com/o/oauth2/v2/auth?${params}`);
}
// deploy trigger 1790247833 (git conectado -> deploy webhook con scope analytics)
