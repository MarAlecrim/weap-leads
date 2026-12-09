import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Bot, Hand } from "lucide-react"
import { useState } from "react"

import { type ConversaItem, ConversasService, FunilService } from "@/client"
import { Chat, dataHora } from "@/components/Conversas/Chat"
import { FichaFunil } from "@/components/Funil/FichaFunil"
import { selectCls } from "@/components/Funil/util"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { tituloAba } from "@/lib/marca"
import { cn } from "@/lib/utils"

type Busca = { lead?: number }

export const Route = createFileRoute("/_layout/conversas")({
  component: Conversas,
  validateSearch: (s: Record<string, unknown>): Busca => ({
    lead: Number(s.lead) || undefined,
  }),
  head: () => ({ meta: [{ title: tituloAba("Conversas") }] }),
})

const PREFIXO: Record<string, string> = {
  disparo: "Disparo: ",
  ia: "IA: ",
  humano: "Você: ",
  lead: "",
}

function Conversas() {
  const { lead } = Route.useSearch()
  const navigate = Route.useNavigate()
  const [soEsperando, setSoEsperando] = useState(true)
  const [instancia, setInstancia] = useState("")
  // por padrão esconde os perdidos (sem interesse, robô, pediu para sair)
  const [etapa, setEtapa] = useState("sem_perdidos")
  const [busca, setBusca] = useState("")
  const [cardAberto, setCardAberto] = useState(false)

  const { data: opcoes } = useQuery({
    queryKey: ["funil-opcoes"],
    queryFn: () => FunilService.opcoes(),
    staleTime: 5 * 60_000,
  })
  const { data, isLoading } = useQuery({
    queryKey: ["conversas", soEsperando, instancia, busca, etapa],
    queryFn: () =>
      ConversasService.conversas({ soEsperando, instancia, busca, etapa }),
    refetchInterval: 10_000,
  })
  const { data: ficha, isLoading: carregandoFicha } = useQuery({
    queryKey: ["funil-ficha", lead],
    queryFn: () => FunilService.ficha({ negocioId: lead! }),
    enabled: !!lead,
    refetchInterval: 5000,
  })

  const abrir = (id: number) => navigate({ search: { lead: id } })

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Conversas</h1>
        <p className="text-muted-foreground">
          Leads que responderam no WhatsApp. Responda daqui pelo mesmo número
          que falou com o lead.
        </p>
      </div>

      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        {/* Lista */}
        <div className="grid content-start gap-2">
          <div className="flex gap-1 rounded-md border p-1">
            <Button
              size="sm"
              className="flex-1"
              variant={soEsperando ? "default" : "ghost"}
              onClick={() => setSoEsperando(true)}
            >
              Esperando você
              {data?.esperando ? (
                <Badge variant="secondary" className="ml-1">
                  {data.esperando}
                </Badge>
              ) : null}
            </Button>
            <Button
              size="sm"
              className="flex-1"
              variant={soEsperando ? "ghost" : "default"}
              onClick={() => setSoEsperando(false)}
            >
              Todas
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select
              aria-label="Número"
              className={selectCls}
              value={instancia}
              onChange={(e) => setInstancia(e.target.value)}
            >
              <option value="">Todos os números</option>
              {opcoes?.numeros.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.nome}
                </option>
              ))}
            </select>
            <select
              aria-label="Etapa"
              className={selectCls}
              value={etapa}
              onChange={(e) => setEtapa(e.target.value)}
            >
              <option value="sem_perdidos">Sem os perdidos</option>
              <option value="">Todas as etapas</option>
              {opcoes?.etapas.map((e) => (
                <option key={e.id} value={e.id}>
                  Só {e.nome.toLowerCase()}
                </option>
              ))}
            </select>
            <Input
              className="col-span-2"
              placeholder="Buscar empresa ou fone"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
            />
          </div>
          <Lista
            itens={data?.itens}
            carregando={isLoading}
            disponivel={data?.disponivel ?? true}
            soEsperando={soEsperando}
            ativo={lead}
            onAbrir={abrir}
          />
        </div>

        {/* Conversa aberta */}
        <div className="grid content-start gap-3 rounded-lg border p-4">
          {lead ? (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="font-semibold">
                    {ficha?.nome ?? "Carregando…"}
                  </div>
                  <div className="text-muted-foreground text-sm">
                    {[
                      ficha?.numero && `número ${ficha.numero}`,
                      ficha &&
                        opcoes?.etapas.find((e) => e.id === ficha.etapa)?.nome,
                      ficha?.responsavel && `com ${ficha.responsavel}`,
                      ficha?.cidade,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!ficha}
                  onClick={() => setCardAberto(true)}
                >
                  {ficha?.proxima_acao_em
                    ? `Follow-up ${dataHora(ficha.proxima_acao_em)}`
                    : "Agendar follow-up"}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!ficha}
                  onClick={() => setCardAberto(true)}
                >
                  Abrir card
                </Button>
              </div>
              <Chat
                negocioId={lead}
                ficha={ficha}
                carregando={carregandoFicha}
                altura="h-[55vh]"
              />
              {ficha?.resumo && (
                <div className="rounded-lg border bg-muted/50 p-3 text-sm">
                  <div className="mb-1 font-semibold">Resumo da IA</div>
                  <p className="whitespace-pre-line">{ficha.resumo}</p>
                </div>
              )}
            </>
          ) : (
            <p className="py-16 text-center text-muted-foreground text-sm">
              Escolha uma conversa na lista.
            </p>
          )}
        </div>
      </div>

      <FichaFunil
        card={cardAberto && ficha ? ficha : null}
        opcoes={opcoes}
        onFechar={() => setCardAberto(false)}
      />
    </div>
  )
}

function Lista({
  itens,
  carregando,
  disponivel,
  soEsperando,
  ativo,
  onAbrir,
}: {
  itens: ConversaItem[] | undefined
  carregando: boolean
  disponivel: boolean
  soEsperando: boolean
  ativo: number | undefined
  onAbrir: (id: number) => void
}) {
  if (carregando) return <Skeleton className="h-64 w-full rounded-lg" />
  if (!disponivel)
    return (
      <p className="rounded-lg border p-4 text-muted-foreground text-sm">
        O CRM não está ligado ao banco do agente.
      </p>
    )
  if (!itens?.length)
    return (
      <p className="rounded-lg border p-4 text-muted-foreground text-sm">
        {soEsperando
          ? "Nenhum lead esperando resposta. 🎉"
          : "Nenhuma conversa encontrada."}
      </p>
    )
  return (
    <ul className="grid max-h-[70vh] overflow-y-auto rounded-lg border">
      {itens.map((c) => (
        <li key={c.negocio_id}>
          <button
            type="button"
            onClick={() => onAbrir(c.negocio_id)}
            className={cn(
              "grid w-full gap-0.5 border-b px-3 py-2 text-left text-sm hover:bg-muted/60",
              ativo === c.negocio_id && "bg-muted",
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate font-medium">{c.nome}</span>
              <span className="shrink-0 text-muted-foreground text-xs tabular-nums">
                {dataHora(c.ultima_em)}
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-muted-foreground text-xs">
              {c.ia_pausada ? (
                <Hand className="size-3.5 text-amber-600" />
              ) : (
                <Bot className="size-3.5" />
              )}
              <span>
                {[c.numero, c.etapa_nome, c.responsavel]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              {c.esperando && (
                <Badge className="ml-auto h-4 px-1.5 text-[10px]">
                  esperando
                </Badge>
              )}
            </div>
            <p
              className={cn(
                "truncate text-xs",
                c.esperando ? "text-foreground" : "text-muted-foreground",
              )}
            >
              {PREFIXO[c.ultima_autor] ?? ""}
              {c.ultima_texto || "[mensagem sem texto]"}
            </p>
          </button>
        </li>
      ))}
    </ul>
  )
}
