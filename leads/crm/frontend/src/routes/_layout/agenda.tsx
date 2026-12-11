import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { Bot } from "lucide-react"
import { useState } from "react"

import { AgendaService, FunilService, type ItemAgenda } from "@/client"
import { dataHora } from "@/components/Conversas/Chat"
import { deInput, paraInput } from "@/components/Funil/util"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import useCustomToast from "@/hooks/useCustomToast"
import { tituloAba } from "@/lib/marca"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/agenda")({
  component: Agenda,
  head: () => ({ meta: [{ title: tituloAba("Agenda") }] }),
})

const erro = (e: unknown) =>
  (e as { body?: { detail?: string } })?.body?.detail ||
  "Não foi possível salvar."

function Agenda() {
  const [soMeus, setSoMeus] = useState(false)
  const { data, isLoading } = useQuery({
    queryKey: ["agenda", soMeus],
    queryFn: () => AgendaService.agenda({ soMeus }),
    refetchInterval: 60_000,
  })

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Agenda</h1>
          <p className="text-muted-foreground">
            Follow-ups marcados: quem você combinou de procurar e quando. O
            lembrete chega no seu WhatsApp na hora marcada.
          </p>
        </div>
        <div className="flex gap-1 rounded-md border p-1">
          <Button
            size="sm"
            variant={soMeus ? "ghost" : "default"}
            onClick={() => setSoMeus(false)}
          >
            Todos
          </Button>
          <Button
            size="sm"
            variant={soMeus ? "default" : "ghost"}
            onClick={() => setSoMeus(true)}
          >
            Só os meus
          </Button>
        </div>
      </div>

      {isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        data?.grupos.map((g) => (
          <section key={g.id} className="grid gap-2">
            <h2
              className={cn(
                "font-semibold",
                g.id === "atrasados" && g.itens.length && "text-destructive",
              )}
            >
              {g.nome}{" "}
              <span className="text-muted-foreground text-sm font-normal">
                ({g.itens.length})
              </span>
            </h2>
            {g.itens.length ? (
              g.itens.map((i) => (
                <Linha key={i.id} item={i} atrasado={g.id === "atrasados"} />
              ))
            ) : (
              <p className="text-muted-foreground text-sm">Nada aqui.</p>
            )}
          </section>
        ))
      )}
    </div>
  )
}

function Linha({ item, atrasado }: { item: ItemAgenda; atrasado: boolean }) {
  const [remarcando, setRemarcando] = useState(false)
  const [nova, setNova] = useState<string | null>(item.proxima_acao_em ?? null)
  const qc = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const atualizar = () => {
    qc.invalidateQueries({ queryKey: ["agenda"] })
    qc.invalidateQueries({ queryKey: ["funil"] })
  }

  const feito = useMutation({
    mutationFn: () =>
      FunilService.followUpFeito({ negocioId: item.id, requestBody: {} }),
    onSuccess: () => {
      showSuccessToast("Follow-up concluído e anotado no card.")
      atualizar()
    },
    onError: (e) => showErrorToast(erro(e)),
  })
  const remarcar = useMutation({
    mutationFn: () =>
      FunilService.atualizar({
        negocioId: item.id,
        requestBody: { proxima_acao_em: nova },
      }),
    onSuccess: () => {
      showSuccessToast("Follow-up remarcado.")
      setRemarcando(false)
      atualizar()
    },
    onError: (e) => showErrorToast(erro(e)),
  })

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border p-3">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{item.nome}</span>
          <Badge variant="outline">{item.etapa_nome}</Badge>
          {item.proxima_acao_origem === "agente" && (
            <Badge variant="secondary" title="O lead pediu este retorno">
              <Bot className="mr-1 size-3" /> pedido do lead
            </Badge>
          )}
        </div>
        <div className="text-sm">{item.proxima_acao || "Retomar contato"}</div>
        <div
          className={cn(
            "text-xs text-muted-foreground",
            atrasado && "text-destructive",
          )}
        >
          {item.proxima_acao_em && dataHora(item.proxima_acao_em)}
          {item.responsavel && ` · com ${item.responsavel}`}
          {item.numero && ` · número ${item.numero}`}
        </div>
      </div>
      {remarcando ? (
        <div className="flex items-center gap-2">
          <Input
            type="datetime-local"
            className="w-52"
            value={paraInput(nova)}
            onChange={(e) => setNova(deInput(e.target.value))}
          />
          <Button
            size="sm"
            disabled={!nova || remarcar.isPending}
            onClick={() => remarcar.mutate()}
          >
            Salvar
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setRemarcando(false)}
          >
            Cancelar
          </Button>
        </div>
      ) : (
        <div className="flex gap-2">
          <Button size="sm" variant="outline" asChild>
            <Link to="/conversas" search={{ lead: item.id }}>
              Abrir conversa
            </Link>
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setRemarcando(true)}
          >
            Remarcar
          </Button>
          <Button
            size="sm"
            disabled={feito.isPending}
            onClick={() => feito.mutate()}
          >
            Feito
          </Button>
        </div>
      )}
    </div>
  )
}
