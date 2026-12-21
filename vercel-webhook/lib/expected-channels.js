// Canal de YouTube CORRECTO de cada prefijo de credenciales.
// ⚠️ Duplicado de src/videogen/channel_ids.py — cambiar los dos.
//
// El 24/11/2026 se reautorizaron 10 canales en cadena y en la pantalla de Google
// se eligió el canal equivocado en todos (nuestros nombres internos no coinciden
// con los que enseña Google). Con esta tabla el callback rechaza un canal que no
// toca y la página previa dice exactamente cuál elegir.
//
// prefijo -> [channel_id, título en YouTube/Google, handle]
export const EXPECTED_CHANNELS = {
  "": ["UC5iNCdnJRkJlI50nFlCrsjQ", "WaitWhy", "@waitwhy_ybb"],
  YT_LEGAL: ["UCmFA_3PvyGSjWhAEkmLSNPg", "TusDerechos ES", "@tusderechos_es"],
  YT_AYUDAS: ["UCseRd1X_cP2a01AdY3Oiclg", "AyudaGob ES", ""],
  YT_POV: ["UCf4Ep2W8GW47c3PDneTgkgQ", "TiempoAtras ES", "@tiempoatrases"],
  YT_RANKING: ["UC-m7JKid5ZdRjVBGhwYZxWg", "TopRanking ES", "@topranking_esp"],
  YT_AMBIENT: ["UCcTq6u2QK4_SzXSV4BvGvsw", "MenteEnCalma", ""],
  YT_IA: ["UCE_gkAXTleKlb-QzFrJgLWA", "Datos Increibles ES", "@datos_inreibles_es"],
  YT_AITOOLS: ["UCAZKI6Ors1zSft5zNel09jQ", "AI Tools Weekly", "@aitoolsweekly_en"],
  YT_PADEL: ["UCVmQYnB7onj1R_w2YmurhVw", "Padel Pro ES", "@padelproes"],
  YT_SCAMS: ["UCr5zXHFFUtgLiVP8AunSQmQ", "Alerta Estafas", ""],
  YT_AINEWS: ["UCw-BkrtnLhLX94k02p7skKQ", "AI Decoded", ""],
  YT_BUSINESS: ["UCmlXM4yeNCNO9mMnmcQv4DQ", "Money Machines", "@money_machines_en"],
  YT_GEOGRAPHY: ["UCd-0bq2vAtytjwgeFzAEOkA", "Map Decoded", ""],
  YT_COMPARE: ["UC2nfn5ToBX5z16RBgyNZKvw", "Scale Compare", "@scale_compare"],
  YT_MISTERIOS: ["UCAGhiMNjO0AzNpeiZXkgyTA", "Enigmas ES", "@enigmas_es"],
  YT_SESGOS: ["UCd-MT58KjARS22-G6phYOtg", "Mente Racional", "@menteracional-es"],
  YT_CURIOSIDADES: ["UC3iPCkNtG60cBgiNyihguvg", "Qué pasaría si?", "@quepasariasi-videos-es"],
  YT_ESPACIO: ["UC6VsFnsK0O7zQe28XqEHRJw", "Cosmos Videos ES", "@cosmos_videos_es"],
  YT_STOIC: ["UCm-ii8eAhySWZh6PORjd1CQ", "Stoic Mind", "@stoicmind_videos"],
};

export function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Nombre que hay que elegir en la pantalla de Google para este prefijo ("" si
// no lo conocemos todavía, p. ej. un canal recién creado).
export function googleName(prefix) {
  const exp = EXPECTED_CHANNELS[prefix];
  if (!exp) return "";
  return `«${exp[1]}»` + (exp[2] ? ` (${exp[2]})` : "");
}

// null si `channelId` es válido para `prefix`; si no, el motivo en texto plano.
export function checkChannel(prefix, channelId, title) {
  const got = title ? `«${title}»` : channelId;
  const exp = EXPECTED_CHANNELS[prefix];
  if (exp) {
    if (channelId === exp[0]) return null;
    return `Has elegido ${got}, y para este paso hay que elegir ${googleName(prefix)}.`;
  }
  for (const [other, [cid]] of Object.entries(EXPECTED_CHANNELS)) {
    if (cid === channelId && other !== prefix) {
      return `Has elegido ${got}, que es el canal de ${other || "WaitWhy (principal)"}.`;
    }
  }
  return null;
}
