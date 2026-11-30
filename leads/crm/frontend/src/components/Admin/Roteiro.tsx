import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { ContasService, type Roteiro } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import useCustomToast from "@/hooks/useCustomToast"

const areaCls =
  "min-h-20 w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:bg-input/30"

export const roteiroVazio: Roteiro = {
  ramo: "",
  descricao: "",
  assunto: "",
  oferta: "",
  regras: "",
}

/** O que a situação do banco do agente quer dizer, depois de salvar. */
export function avisoDoAgente(agente?: string) {
  if (agente === "falta_sql")
    return "Salvo no CRM, mas o banco do agente ainda não recebeu o SQL do roteiro por conta."
  if (agente === "sem_agente")
    return "Salvo no CRM, mas o CRM não está ligado ao banco do agente."
  return null
}

/** Campos do roteiro do agente de IA (o que ele fala da empresa nos números da conta). */
export function RoteiroCampos({
  empresa,
  valor,
  onChange,
}: {
  empresa: string
  valor: Roteiro
  onChange: (r: Roteiro) => void
}) {
  const set = (k: keyof Roteiro, v: string) => onChange({ ...valor, [k]: v })
  const nome = empresa.trim() || "a empresa"
  return (
    <div className="grid gap-3">
      <div className="grid gap-1.5">
        <Label htmlFor="r-ramo">O que é a empresa</Label>
        <Input
          id="r-ramo"
          value={valor.ramo ?? ""}
          placeholder="uma loja de pneus e auto center"
          onChange={(e) => set("ramo", e.target.value)}
        />
        <p className="text-muted-foreground text-xs">
          Completa a frase "{nome} é ...". O agente usa quando perguntam quem é.
        </p>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="r-descricao">O que a empresa faz</Label>
        <textarea
          id="r-descricao"
          className={areaCls}
          value={valor.descricao ?? ""}
          placeholder="Vende pneus e faz alinhamento e balanceamento, com atendimento para frotas."
          onChange={(e) => set("descricao", e.target.value)}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="r-assunto">Assunto da conversa</Label>
        <Input
          id="r-assunto"
          value={valor.assunto ?? ""}
          placeholder="pneus e manutenção de veículos"
          onChange={(e) => set("assunto", e.target.value)}
        />
        <p className="text-muted-foreground text-xs">
          Fora desse assunto, o agente passa a conversa para o responsável.
        </p>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="r-oferta">O que oferecer ao lead</Label>
        <textarea
          id="r-oferta"
          className={areaCls}
          value={valor.oferta ?? ""}
          placeholder="Pneus para frotas, alinhamento, balanceamento"
          onChange={(e) => set("oferta", e.target.value)}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="r-regras">Regras da empresa (opcional)</Label>
        <textarea
          id="r-regras"
          className={areaCls}
          value={valor.regras ?? ""}
          placeholder="Ex.: pode dizer que o alinhamento custa a partir de R$ 80. Não atendemos motos."
          onChange={(e) => set("regras", e.target.value)}
        />
        <p className="text-muted-foreground text-xs">
          Valem mais que o roteiro padrão. Sem nada aqui, o agente não fala
          preço e passa para o responsável quem tiver interesse.
        </p>
      </div>
    </div>
  )
}

/** Roteiro do agente da própria conta, para o administrador de um cliente. */
export function MeuRoteiro() {
  const { data } = useQuery({
    queryKey: ["meu-roteiro"],
    queryFn: () => ContasService.meuRoteiro(),
  })
  return data ? <MeuRoteiroForm key={data.empresa} inicial={data} /> : null
}

function MeuRoteiroForm({
  inicial,
}: {
  inicial: Roteiro & { empresa: string }
}) {
  const [r, setR] = useState<Roteiro>({ ...roteiroVazio, ...inicial })
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()
  const salvar = useMutation({
    mutationFn: () => ContasService.salvarMeuRoteiro({ requestBody: r }),
    onSuccess: (res) => {
      const aviso = avisoDoAgente(res.agente)
      if (aviso) showErrorToast(aviso)
      else
        showSuccessToast("Roteiro salvo. Vale na próxima resposta do agente.")
      qc.invalidateQueries({ queryKey: ["meu-roteiro"] })
    },
    onError: () => showErrorToast("Não foi possível salvar o roteiro."),
  })
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="text-xl font-bold tracking-tight">Roteiro do agente</h2>
        <p className="text-muted-foreground">
          O que o assistente de IA fala da {inicial.empresa} quando o lead
          responde no WhatsApp
        </p>
      </div>
      <form
        className="grid max-w-2xl gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          salvar.mutate()
        }}
      >
        <RoteiroCampos empresa={inicial.empresa} valor={r} onChange={setR} />
        <div>
          <Button type="submit" disabled={salvar.isPending}>
            {salvar.isPending ? "Salvando…" : "Salvar roteiro"}
          </Button>
        </div>
      </form>
    </div>
  )
}
