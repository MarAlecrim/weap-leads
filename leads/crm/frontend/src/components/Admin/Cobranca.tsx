import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { type Acao, AssinaturaService } from "@/client"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import useCustomToast from "@/hooks/useCustomToast"
import { data, reais, SITUACAO } from "@/lib/assinatura"
import { handleError } from "@/utils"

const PLANO: Record<string, string> = {
  lista: "Lista",
  prospeccao: "Prospecção",
  completo: "Completo",
  teste: "Teste",
  "": "Manual",
}

/** Painel de cobrança da WEAP: contas, situação, MRR, histórico e ações manuais. */
export function Cobranca() {
  const q = useQuery({
    queryKey: ["cobranca"],
    queryFn: () => AssinaturaService.painel(),
  })
  const [aberta, setAberta] = useState<number | null>(null)
  if (!q.data) return <p>Carregando…</p>
  const p = q.data
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Numero titulo="Receita mensal (MRR)" valor={reais(p.mrr_centavos)} />
        <Numero titulo="Em dia" valor={String(p.ativas)} />
        <Numero titulo="Em teste" valor={String(p.em_teste)} />
        <Numero titulo="Em atraso" valor={String(p.atrasadas)} />
        <Numero titulo="Canceladas" valor={String(p.canceladas)} />
        <Numero
          titulo="Avisos do Asaas com erro"
          valor={String(p.eventos_com_erro)}
        />
      </div>
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">
          <thead className="bg-muted/50 text-left">
            <tr>
              <th className="p-2">Conta</th>
              <th className="p-2">Plano</th>
              <th className="p-2">Situação</th>
              <th className="p-2">Valor</th>
              <th className="p-2">Leads no ciclo</th>
              <th className="p-2">Renova / vence</th>
              <th className="p-2" />
            </tr>
          </thead>
          <tbody>
            {p.contas.map((c) => (
              <tr key={c.id} className="border-t">
                <td className="p-2">
                  {c.nome}
                  {c.implantacao_pendente && (
                    <span className="ml-2 text-xs text-amber-700">
                      implantação paga
                    </span>
                  )}
                </td>
                <td className="p-2">
                  {PLANO[c.plano] ?? c.plano}
                  {c.periodicidade === "anual" && " (anual)"}
                </td>
                <td className="p-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${SITUACAO[c.situacao]?.cor ?? ""}`}
                  >
                    {SITUACAO[c.situacao]?.txt ?? c.situacao}
                  </span>
                </td>
                <td className="p-2">{reais(c.preco_centavos)}</td>
                <td className="p-2">
                  {c.usados.toLocaleString("pt-BR")} /{" "}
                  {c.cota ? c.cota.toLocaleString("pt-BR") : "∞"}
                </td>
                <td className="p-2">
                  {c.situacao === "teste"
                    ? `teste até ${data(c.teste_ate)}`
                    : c.cancelar_em
                      ? `cancela em ${data(c.cancelar_em)}`
                      : c.atraso_desde
                        ? `atrasada desde ${data(c.atraso_desde)}`
                        : data(c.ciclo_fim)}
                </td>
                <td className="p-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setAberta(c.id)}
                  >
                    Abrir
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {aberta !== null && <Ficha id={aberta} onClose={() => setAberta(null)} />}
    </div>
  )
}

function Numero({ titulo, valor }: { titulo: string; valor: string }) {
  return (
    <div className="rounded-lg border p-3">
      <p className="text-xs text-muted-foreground">{titulo}</p>
      <p className="text-lg font-semibold">{valor}</p>
    </div>
  )
}

function Ficha({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient()
  const { showErrorToast, showSuccessToast } = useCustomToast()
  const q = useQuery({
    queryKey: ["cobranca", id],
    queryFn: () => AssinaturaService.ficha({ contaId: id }),
  })
  const [valor, setValor] = useState("")
  const [plano, setPlano] = useState("prospeccao")
  const agir = useMutation({
    mutationFn: (a: Acao) =>
      AssinaturaService.agir({ contaId: id, requestBody: a }),
    onSuccess: () => {
      showSuccessToast("Feito.")
      qc.invalidateQueries({ queryKey: ["cobranca"] })
    },
    onError: handleError.bind(showErrorToast),
  })
  const n = Number(valor) || 0
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Cobrança da conta</DialogTitle>
        </DialogHeader>
        {!q.data ? (
          <p>Carregando…</p>
        ) : (
          <div className="flex flex-col gap-4 text-sm">
            <p>
              {PLANO[q.data.estado.plano]} ·{" "}
              {SITUACAO[q.data.estado.situacao]?.txt} ·{" "}
              {reais(q.data.estado.preco_centavos)} · CNPJ{" "}
              {q.data.estado.cnpj || "—"} · {q.data.estado.email_cobranca}
            </p>
            <div className="flex flex-wrap items-center gap-2 rounded-md border p-3">
              <Input
                className="w-24"
                type="number"
                min={0}
                placeholder="nº"
                value={valor}
                onChange={(e) => setValor(e.target.value)}
              />
              <Button
                size="sm"
                variant="outline"
                disabled={!n}
                onClick={() => agir.mutate({ acao: "cortesia", valor: n })}
              >
                Dar leads de cortesia
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={!n}
                onClick={() =>
                  agir.mutate({ acao: "estender_teste", valor: n })
                }
              >
                Estender teste (dias)
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={!n}
                onClick={() => agir.mutate({ acao: "liberar", valor: n })}
              >
                Dar prazo no atraso (dias)
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-2 rounded-md border p-3">
              <select
                className="h-9 rounded-md border bg-transparent px-2"
                value={plano}
                onChange={(e) => setPlano(e.target.value)}
              >
                <option value="lista">Lista</option>
                <option value="prospeccao">Prospecção</option>
                <option value="completo">Completo</option>
                <option value="teste">Teste</option>
              </select>
              <Button
                size="sm"
                variant="outline"
                onClick={() => agir.mutate({ acao: "plano", plano })}
              >
                Mudar plano sem cobrar
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => agir.mutate({ acao: "reativar" })}
              >
                Reativar
              </Button>
              <Button
                size="sm"
                variant="destructive"
                onClick={() => {
                  if (confirm("Cancelar a assinatura desta conta agora?"))
                    agir.mutate({ acao: "cancelar" })
                }}
              >
                Cancelar agora
              </Button>
            </div>
            <div>
              <p className="mb-1 font-medium">Faturas</p>
              {q.data.estado.faturas.map((f) => (
                <p key={f.id}>
                  {data(f.vencimento)} · {f.tipo} · {reais(f.valor_centavos)} ·{" "}
                  {f.situacao}{" "}
                  {f.link && (
                    <a
                      className="underline"
                      href={f.link}
                      target="_blank"
                      rel="noreferrer"
                    >
                      ver
                    </a>
                  )}
                </p>
              ))}
            </div>
            <div>
              <p className="mb-1 font-medium">Histórico</p>
              {q.data.historico.map((h) => (
                <p key={h.quando + h.texto}>
                  <span className="text-muted-foreground">
                    {new Date(h.quando).toLocaleString("pt-BR")} · {h.origem}
                    {h.quem && ` · ${h.quem}`}
                  </span>{" "}
                  {h.texto}
                </p>
              ))}
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
