import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import { type Campanha, CampanhasService, LeadsService } from "@/client"
import { avisaSemCreditos, eSemCreditos } from "@/components/Leads/Creditos"
import { descreve } from "@/components/Leads/MandarDisparo"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import useCustomToast from "@/hooks/useCustomToast"
import { erro } from "./util"

const numero = new Intl.NumberFormat("pt-BR")
const MAXIMO = 3000

export const areaCls =
  "min-h-20 w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:bg-input/30"

type Props = {
  aberto: boolean
  onOpenChange: (v: boolean) => void
  /** Alterar uma campanha que já existe (sem quantidade). */
  campanha?: Campanha
  /** Nova campanha: filtros da busca (formato do pedido) e quantas empresas o filtro achou. */
  filtros?: Record<string, unknown>
  total?: number
}

/** Criar (a partir da busca) ou alterar uma campanha: nome, números, oferta e, ao criar, quantos leads. */
export function FormCampanha({
  aberto,
  onOpenChange,
  campanha,
  filtros,
  total = 0,
}: Props) {
  const nova = !campanha
  const [nome, setNome] = useState("")
  const [oferta, setOferta] = useState("")
  const [escolhidos, setEscolhidos] = useState<string[]>([])
  const [quantidade, setQuantidade] = useState("")
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { data: numeros } = useQuery({
    queryKey: ["numeros"],
    queryFn: () => LeadsService.numeros(),
  })

  useEffect(() => {
    if (!aberto) return
    setNome(campanha?.nome ?? "")
    setOferta(campanha?.oferta ?? "")
    setEscolhidos(campanha?.instancias ?? [])
    setQuantidade(String(Math.min(total || 100, 100)))
  }, [aberto, campanha, total])

  const qtd = Number(quantidade)
  const qtdOk = Number.isInteger(qtd) && qtd >= 1 && qtd <= MAXIMO

  const salvar = useMutation({
    mutationFn: async () => {
      const dados = {
        nome,
        oferta,
        instancias: escolhidos,
        filtros: campanha?.filtros ?? filtros ?? {},
      }
      if (campanha)
        return CampanhasService.alterar({
          campanhaId: campanha.id,
          requestBody: dados,
        })
      const c = await CampanhasService.criar({ requestBody: dados })
      try {
        const r = await CampanhasService.iniciar({
          campanhaId: c.id,
          requestBody: { quantidade: qtd },
        })
        showSuccessToast(
          `Campanha começou: ${numero.format(r.adicionados)} leads na fila.`,
        )
      } catch (e) {
        // a campanha fica salva como rascunho; o erro (créditos etc.) aparece para a pessoa
        qc.invalidateQueries({ queryKey: ["campanhas"] })
        throw Object.assign(e as object, { rascunho: true })
      }
      return c
    },
    onSuccess: () => {
      if (campanha) showSuccessToast("Campanha salva.")
      qc.invalidateQueries({ queryKey: ["campanhas"] })
      qc.invalidateQueries({ queryKey: ["minha-conta"] })
      qc.invalidateQueries({ queryKey: ["fila"] })
      qc.invalidateQueries({ queryKey: ["leads"] })
      onOpenChange(false)
      if (nova) navigate({ to: "/campanhas" })
    },
    onError: (e: unknown) => {
      const rascunho = (e as { rascunho?: boolean }).rascunho
      const sem = eSemCreditos(e)
      if (sem) {
        onOpenChange(false)
        avisaSemCreditos(sem)
      } else {
        showErrorToast(
          rascunho
            ? `${erro(e)} A campanha ficou salva como rascunho em Campanhas.`
            : erro(e),
        )
      }
      if (rascunho) onOpenChange(false)
    },
  })

  return (
    <Dialog open={aberto} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>
            {nova ? "Nova campanha" : "Alterar campanha"}
          </DialogTitle>
          <DialogDescription>
            {nova
              ? "O público e a região são os filtros desta busca. Os leads entram na fila da nota mais alta para a mais baixa; quem já está no disparo fica de fora."
              : "Os números novos valem também para os leads que ainda esperam na fila."}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 py-2">
          <div className="grid gap-1.5">
            <Label htmlFor="c-nome">Nome</Label>
            <Input
              id="c-nome"
              value={nome}
              maxLength={120}
              placeholder="ex.: Oficinas PR dezembro"
              onChange={(e) => setNome(e.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label>Números que disparam</Label>
            {(numeros ?? []).map((n) => (
              <div key={n.instancia} className="flex items-center gap-2">
                <Checkbox
                  id={`c-num-${n.instancia}`}
                  checked={escolhidos.includes(n.instancia)}
                  onCheckedChange={(v) =>
                    setEscolhidos((atual) =>
                      v === true
                        ? [...atual, n.instancia]
                        : atual.filter((x) => x !== n.instancia),
                    )
                  }
                />
                <Label htmlFor={`c-num-${n.instancia}`} className="font-normal">
                  {descreve(n)}
                  {!n.ativo && " · desligado (os leads esperam ele ligar)"}
                </Label>
              </div>
            ))}
            {numeros && !numeros.length && (
              <p className="text-sm text-muted-foreground">
                Nenhum número de WhatsApp ligado nesta conta.
              </p>
            )}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="c-oferta">O que oferecer nesta campanha</Label>
            <textarea
              id="c-oferta"
              className={areaCls}
              value={oferta}
              maxLength={2000}
              placeholder="ex.: Site + gestão do Instagram para oficinas, com o case Garage 03."
              onChange={(e) => setOferta(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              Vai para a primeira mensagem e para o agente que responde. Vazio =
              o roteiro de sempre da conta.
            </p>
          </div>
          {nova && (
            <div className="grid gap-1.5">
              <Label htmlFor="c-qtd">Quantos leads colocar agora</Label>
              <Input
                id="c-qtd"
                type="number"
                min={1}
                max={MAXIMO}
                value={quantidade}
                onChange={(e) => setQuantidade(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                O filtro achou {numero.format(total)} empresas. Gasta 1 crédito
                por lead. Até {numero.format(MAXIMO)} por vez; depois dá para
                completar com mais.
              </p>
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button
            disabled={
              salvar.isPending ||
              !nome.trim() ||
              (nova && (!escolhidos.length || !qtdOk))
            }
            onClick={() => salvar.mutate()}
          >
            {salvar.isPending
              ? "Salvando…"
              : nova
                ? "Criar e começar"
                : "Salvar"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
