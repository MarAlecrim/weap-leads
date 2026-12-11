/** Formatação e nomes da assinatura, usados na aba Assinatura e no painel de cobrança. */
export const reais = (centavos: number) =>
  (centavos / 100).toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  })
export const data = (iso?: string | null) =>
  iso
    ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("pt-BR")
    : "—"
export const num = (n: number) => n.toLocaleString("pt-BR")

export const SITUACAO: Record<string, { txt: string; cor: string }> = {
  teste: { txt: "Teste grátis", cor: "bg-sky-100 text-sky-900" },
  teste_encerrado: {
    txt: "Teste encerrado",
    cor: "bg-amber-100 text-amber-900",
  },
  aguardando: {
    txt: "Aguardando pagamento",
    cor: "bg-amber-100 text-amber-900",
  },
  ativa: { txt: "Em dia", cor: "bg-emerald-100 text-emerald-900" },
  atrasada: { txt: "Fatura atrasada", cor: "bg-amber-100 text-amber-900" },
  restrita: {
    txt: "Restrita por atraso",
    cor: "bg-orange-100 text-orange-900",
  },
  suspensa: { txt: "Suspensa", cor: "bg-red-100 text-red-900" },
  cancelada: { txt: "Cancelada", cor: "bg-zinc-200 text-zinc-800" },
}
