// Callback OAuth de Google. Recibe ?code y ?state, valida state, intercambia
// code por tokens, actualiza YT_REFRESH_TOKEN en GitHub Secrets y notifica
// por Telegram.

import crypto from "node:crypto";
import { updateRepoSecret } from "../lib/github-secret.js";
import { checkChannel, escapeHtml } from "../lib/expected-channels.js";

function verifyState(state, secret) {
  const [body, sig] = String(state || "").split(".");
  if (!body || !sig) return null;
  const expected = crypto.createHmac("sha256", secret).update(body).digest("base64url");
  if (
    !crypto.timingSafeEqual(
      Buffer.from(sig),
      Buffer.from(expected)
    )
  ) return null;
  try {
    return JSON.parse(Buffer.from(body, "base64url").toString());
  } catch {
    return null;
  }
}

async function tgSend(chatId, text) {
  const tok = process.env.TELEGRAM_BOT_TOKEN;
  if (!tok || !chatId) return;
  try {
    await fetch(`https://api.telegram.org/bot${tok}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, text, parse_mode: "HTML" }),
    });
  } catch {}
}

function renderResult(title, body, ok) {
  const color = ok ? "#16a34a" : "#dc2626";
  const icon = ok ? "✅" : "❌";
  return `<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title}</title>
<style>
body{margin:0;font-family:-apple-system,system-ui,sans-serif;background:#f7f7f9;
     display:flex;align-items:center;justify-content:center;min-height:100vh;padding:20px}
.card{background:#fff;border-radius:18px;padding:32px;max-width:420px;text-align:center;
      box-shadow:0 8px 30px rgba(0,0,0,.08)}
.icon{font-size:56px;margin-bottom:8px}
h1{color:${color};margin:8px 0 12px;font-size:24px}
p{color:#4b5563;line-height:1.5;margin:0 0 16px}
small{color:#9ca3af}
</style></head><body>
<div class="card">
  <div class="icon">${icon}</div>
  <h1>${title}</h1>
  <p>${body}</p>
  <small>Puedes cerrar esta pestaña.</small>
</div></body></html>`;
}

export default async function handler(req, res) {
  const stateSecret = process.env.STATE_SECRET;
  const clientId = process.env.YT_CLIENT_ID;
  const clientSecret = process.env.YT_CLIENT_SECRET;
  const ghToken = process.env.GITHUB_DISPATCH_TOKEN;
  const ghOwner = process.env.GITHUB_OWNER;
  const ghRepo = process.env.GITHUB_REPO;

  if (!stateSecret || !clientId || !clientSecret || !ghToken || !ghOwner || !ghRepo) {
    return res.status(500).send(renderResult(
      "Configuración incompleta",
      "Faltan env vars en Vercel: revisa YT_CLIENT_ID, YT_CLIENT_SECRET, STATE_SECRET, GITHUB_DISPATCH_TOKEN.",
      false,
    ));
  }

  const err = req.query.error;
  if (err) {
    return res.status(200).send(renderResult(
      "Autorización cancelada",
      `Google devolvió el error: <code>${String(err).slice(0, 60)}</code>. Prueba el link de nuevo.`,
      false,
    ));
  }

  const stateData = verifyState(req.query.state, stateSecret);
  if (!stateData) {
    return res.status(400).send(renderResult(
      "State inválido",
      "El link ha expirado o ha sido manipulado. Solicita uno nuevo desde el bot.",
      false,
    ));
  }

  const code = String(req.query.code || "");
  if (!code) {
    return res.status(400).send(renderResult(
      "Falta el código",
      "Google no devolvió un code de autorización.",
      false,
    ));
  }

  // Canal desde el state (reauth por-canal). Vacío = principal (YT_REFRESH_TOKEN).
  const channel = String(stateData.channel || "");
  if (channel && !/^YT_[A-Z0-9_]{1,30}$/.test(channel)) {
    return res.status(400).send(renderResult(
      "Canal inválido", "El parámetro de canal del link no es válido.", false));
  }
  const secretName = channel ? `${channel}_REFRESH_TOKEN` : "YT_REFRESH_TOKEN";

  // Reconstruir redirect_uri exactamente igual (Google es estricto)
  const host = req.headers["x-forwarded-host"] || req.headers.host;
  const proto = req.headers["x-forwarded-proto"] || "https";
  const redirectUri = `${proto}://${host}/api/yt-auth-callback`;

  // Intercambiar code por tokens
  const tokenResp = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      code,
      client_id: clientId,
      client_secret: clientSecret,
      redirect_uri: redirectUri,
      grant_type: "authorization_code",
    }),
  });

  const tokenBody = await tokenResp.json();
  if (!tokenResp.ok || !tokenBody.refresh_token) {
    const detail = tokenBody.error_description || tokenBody.error || "unknown";
    return res.status(500).send(renderResult(
      "Google rechazó el intercambio",
      `Detalle: <code>${String(detail).slice(0, 200)}</code>. Puede ser que Google no devolviera refresh_token (asegúrate de revocar acceso previo en myaccount.google.com/permissions y probar de nuevo).`,
      false,
    ));
  }

  // 🛑 Antes de guardar NADA: ¿el canal elegido en Google es el de este prefijo?
  // Sin esto, elegir el canal equivocado guardaba un token válido que subía los
  // vídeos de un nicho al canal de otro (pasó con 10 canales el 24/11/2026).
  // Si la consulta falla (red/cuota) no bloqueamos: el pipeline tiene su propio
  // guardarraíl y rechaza subir a un canal ajeno.
  let chosenTitle = "";
  try {
    const chResp = await fetch(
      "https://www.googleapis.com/youtube/v3/channels?part=id,snippet&mine=true",
      { headers: { Authorization: `Bearer ${tokenBody.access_token}` } },
    );
    const chBody = await chResp.json();
    const item = chResp.ok && Array.isArray(chBody.items) ? chBody.items[0] : null;
    if (item) {
      chosenTitle = (item.snippet && item.snippet.title) || "";
      const problem = checkChannel(channel, item.id, chosenTitle);
      if (problem) {
        const remaining = [channel, ...(Array.isArray(stateData.queue) ? stateData.queue : [])]
          .filter(Boolean);
        const retryUrl = `${proto}://${host}/api/yt-auth?t=${encodeURIComponent(stateData.chat_id)}` +
          (remaining.length ? `&channels=${encodeURIComponent(remaining.join(","))}` : "");
        await tgSend(stateData.chat_id,
          `❌ <b>Canal equivocado, no he guardado nada</b>\n${escapeHtml(problem)}`);
        return res.status(200).send(renderResult(
          "Canal equivocado",
          `${escapeHtml(problem)} No se ha guardado nada.<br><br>` +
          `<a href="${escapeHtml(retryUrl)}" style="display:inline-block;background:#2563eb;` +
          `color:#fff;padding:12px 20px;border-radius:10px;text-decoration:none">Reintentar</a>`,
          false,
        ));
      }
    }
  } catch {}

  // Actualizar YT_REFRESH_TOKEN en GitHub Secrets
  try {
    await updateRepoSecret({
      owner: ghOwner,
      repo: ghRepo,
      secretName: secretName,
      value: tokenBody.refresh_token,
      token: ghToken,
    });
  } catch (e) {
    await tgSend(stateData.chat_id,
      `❌ <b>Reauth YT: fallo al guardar en GitHub</b>\n${String(e.message).slice(0, 200)}`);
    return res.status(500).send(renderResult(
      "Fallo al guardar en GitHub",
      `El PAT quizás no tiene scope <code>secrets:write</code>. Detalle: <code>${String(e.message).slice(0, 200)}</code>`,
      false,
    ));
  }

  // 🔑 CRÍTICO (fix 20/09): alinear el CLIENT del canal con el que ACABA de mintar
  // el token. Cada canal tenía su propio OAuth client, pero el token nuevo está
  // atado a ESTE client (clientId/clientSecret). Sin esto, el pipeline refresca con
  // el client viejo del canal → 'unauthorized_client'. Solo para canales con prefijo.
  if (channel) {
    try {
      await updateRepoSecret({ owner: ghOwner, repo: ghRepo,
        secretName: `${channel}_CLIENT_ID`, value: clientId, token: ghToken });
      await updateRepoSecret({ owner: ghOwner, repo: ghRepo,
        secretName: `${channel}_CLIENT_SECRET`, value: clientSecret, token: ghToken });
    } catch (e) {
      await tgSend(stateData.chat_id,
        `⚠️ Token de ${channel} guardado, pero no pude alinear su CLIENT (${String(e.message).slice(0, 120)}). Puede dar 'unauthorized_client'.`);
    }
  }

  const chLabel = (channel || "WaitWhy (principal)") +
    (chosenTitle ? ` → ${escapeHtml(chosenTitle)}` : "");
  const queue = Array.isArray(stateData.queue) ? stateData.queue.filter(Boolean) : [];

  // Flujo "Renovar TODOS": si quedan canales, encadena al siguiente sin volver a
  // Telegram (redirige a la consent de Google del próximo).
  if (queue.length > 0) {
    await tgSend(stateData.chat_id,
      `✅ <b>${chLabel}</b> renovado. Quedan ${queue.length}.`);
    const nextUrl = `${proto}://${host}/api/yt-auth?t=${encodeURIComponent(stateData.chat_id)}` +
      `&channels=${encodeURIComponent(queue.join(","))}`;
    return res.redirect(302, nextUrl);
  }

  // Último (o único): confirmación final
  await tgSend(stateData.chat_id,
    `✅ <b>Token YT renovado: ${chLabel}</b>\n\n` +
    `GitHub Secret <code>${secretName}</code> actualizado. ` +
    "El próximo Action leerá el token nuevo automáticamente."
  );
  return res.status(200).send(renderResult(
    "Renovación completa",
    `Canal <b>${chLabel}</b> reautorizado. Si venías de "Renovar TODOS", ya están todos. ` +
    "Los próximos videos se subirán con normalidad.",
    true,
  ));
}
