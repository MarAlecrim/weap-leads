/**
 * Marca do sistema conforme o endereço.
 * O mesmo frontend responde em app.clientto.com.br (Clientto) e em leads.weap.com.br (Weap).
 * Em leads.weap.com.br a cara antiga continua; em qualquer outro endereço (inclusive local) vale a Clientto.
 * O index.html faz a mesma conta antes do React subir, para não piscar a cor errada.
 */
export const eMarcaWeap =
  typeof window !== "undefined" &&
  window.location.hostname.endsWith("weap.com.br")

export const NOME_MARCA = eMarcaWeap ? "Weap" : "Clientto"

/** Título da aba: "Funil · Clientto". */
export const tituloAba = (pagina: string) => `${pagina} · ${NOME_MARCA}`
