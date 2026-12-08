import type { Campanha, Opcoes } from "@/client"

export const SITUACOES: Record<string, string> = {
  rascunho: "Rascunho",
  rodando: "Rodando",
  pausada: "Pausada",
  encerrada: "Encerrada",
}

export const erro = (e: unknown, padrao = "Não foi possível salvar.") =>
  (e as { body?: { detail?: string } })?.body?.detail || padrao

const nome = (lista: { id: string; nome: string }[] | undefined, id: string) =>
  lista?.find((o) => o.id === id)?.nome ?? id

/** "Oficinas · PR · Londrina · ME, EPP · nota 60+" a partir dos filtros guardados na campanha. */
export function resumoFiltros(f: Campanha["filtros"], opcoes?: Opcoes) {
  const v = (f ?? {}) as Record<string, unknown>
  const partes: string[] = []
  if (v.cnpj) partes.push(`CNPJ ${v.cnpj}`)
  if (v.nicho) partes.push(nome(opcoes?.nichos, String(v.nicho)))
  const cnaes = (v.cnae as string[] | undefined) ?? []
  if (cnaes.length)
    partes.push(`CNAE ${cnaes.map((c) => nome(opcoes?.cnaes, c)).join(", ")}`)
  if (v.uf) partes.push(String(v.uf))
  if (v.cidade) partes.push(nome(opcoes?.cidades, String(v.cidade)))
  if (v.bairro) partes.push(String(v.bairro))
  if (v.nome) partes.push(`nome com "${v.nome}"`)
  const portes = (v.porte as string[] | undefined) ?? []
  if (portes.length)
    partes.push(portes.map((p) => nome(opcoes?.portes, p)).join(", "))
  if (v.nota_min != null) partes.push(`nota ${v.nota_min}+`)
  if (v.anos_min != null || v.anos_max != null)
    partes.push(`${v.anos_min ?? 0} a ${v.anos_max ?? "∞"} anos`)
  if (v.email) partes.push("com e-mail")
  if (v.socio) partes.push("com sócio")
  return partes.join(" · ") || "Todas as empresas da base"
}
