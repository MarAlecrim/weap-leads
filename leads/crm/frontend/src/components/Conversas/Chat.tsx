import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Bot, Hand, Send } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { type CardFicha, FunilService } from "@/client"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import useCustomToast from "@/hooks/useCustomToast"
import { cn } from "@/lib/utils"

const AUTOR: Record<string, string> = {
  disparo: "Disparo",
  ia: "IA",
  lead: "Lead",
  humano: "Pessoa",
}

export const dataHora = (iso: string) =>
  new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  })

const erro = (e: unknown) =>
  (e as { body?: { detail?: string } })?.body?.detail ||
  "Não foi possível enviar."

type Props = {
  negocioId: number
  ficha: CardFicha | undefined
  carregando: boolean
  /** altura da lista de mensagens */
  altura?: string
}

/** Conversa do WhatsApp com o lead: mensagens, quem está atendendo (IA ou pessoa) e a caixa de resposta.
 *  A resposta sai pelo mesmo número que falou com o lead e pausa a IA. */
export function Chat({
  negocioId,
  ficha,
  carregando,
  altura = "max-h-[420px]",
}: Props) {
  const [texto, setTexto] = useState("")
  const qc = useQueryClient()
  const { showErrorToast, showSuccessToast } = useCustomToast()

  const atualiza = (r: CardFicha) => {
    qc.setQueryData(["funil-ficha", negocioId], r)
    qc.invalidateQueries({ queryKey: ["conversas"] })
    qc.invalidateQueries({ queryKey: ["funil"] })
  }

  const enviar = useMutation({
    mutationFn: () =>
      FunilService.responder({ negocioId, requestBody: { texto } }),
    onSuccess: (r) => {
      atualiza(r)
      setTexto("")
    },
    onError: (e) => showErrorToast(erro(e)),
  })

  const ia = useMutation({
    mutationFn: (ligada: boolean) =>
      FunilService.ligarIa({ negocioId, requestBody: { ligada } }),
    onSuccess: (r, ligada) => {
      atualiza(r)
      showSuccessToast(
        ligada
          ? "A IA volta a responder na próxima mensagem do lead."
          : "Você assumiu a conversa. A IA não responde mais este lead.",
      )
    },
    onError: (e) => showErrorToast(erro(e)),
  })

  const podeEscrever = !!ficha?.pode_responder
  const mandar = () => {
    if (texto.trim() && !enviar.isPending) enviar.mutate()
  }

  return (
    <div className="grid gap-2">
      <Mensagens ficha={ficha} carregando={carregando} altura={altura} />
      {ficha?.conversa_disponivel && podeEscrever && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
          {ficha.ia_pausada ? (
            <>
              <span className="flex items-center gap-1.5">
                <Hand className="size-4 text-amber-600" />
                Uma pessoa está atendendo. A IA não responde.
              </span>
              <Button
                size="sm"
                variant="outline"
                disabled={ia.isPending}
                onClick={() => ia.mutate(true)}
              >
                <Bot /> Devolver para a IA
              </Button>
            </>
          ) : (
            <>
              <span className="flex items-center gap-1.5">
                <Bot className="size-4 text-primary" />A IA está respondendo
                este lead.
              </span>
              <Button
                size="sm"
                variant="outline"
                disabled={ia.isPending}
                onClick={() => ia.mutate(false)}
              >
                <Hand /> Assumir conversa
              </Button>
            </>
          )}
        </div>
      )}
      {ficha?.conversa_disponivel && ficha.opt_out && (
        <p className="rounded-md border px-3 py-2 text-muted-foreground text-sm">
          Este lead pediu para não receber mais mensagens.
        </p>
      )}
      {podeEscrever && (
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            mandar()
          }}
        >
          <textarea
            className="min-h-16 flex-1 resize-y rounded-md border bg-transparent px-3 py-2 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:bg-input/30"
            placeholder="Escreva para o lead (Enter envia, Shift+Enter pula linha)"
            value={texto}
            maxLength={4000}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault()
                mandar()
              }
            }}
          />
          <Button type="submit" disabled={!texto.trim() || enviar.isPending}>
            <Send /> {enviar.isPending ? "Enviando…" : "Enviar"}
          </Button>
        </form>
      )}
      {podeEscrever && !ficha?.ia_pausada && (
        <p className="text-muted-foreground text-xs">
          Ao enviar, você assume a conversa e a IA para de responder este lead.
        </p>
      )}
    </div>
  )
}

function Mensagens({
  ficha,
  carregando,
  altura,
}: {
  ficha: CardFicha | undefined
  carregando: boolean
  altura: string
}) {
  const fim = useRef<HTMLDivElement>(null)
  // rola para a mensagem mais nova quando chega mensagem
  const ultima = ficha?.mensagens[ficha.mensagens.length - 1]?.id
  useEffect(() => {
    if (ultima) fim.current?.scrollIntoView({ block: "end" })
  }, [ultima])

  if (carregando) return <Skeleton className="h-[420px] w-full rounded-lg" />
  if (!ficha?.conversa_disponivel)
    return (
      <p className="rounded-lg border p-4 text-muted-foreground text-sm">
        Não consegui ler a conversa agora (banco do agente fora do ar ou não
        ligado).
      </p>
    )
  if (!ficha.mensagens.length)
    return (
      <p className="rounded-lg border p-4 text-muted-foreground text-sm">
        Ainda não há mensagens com este lead.
      </p>
    )
  return (
    <div
      className={cn(
        "grid content-start gap-2 overflow-y-auto rounded-lg border bg-muted/30 p-3",
        altura,
      )}
    >
      {ficha.mensagens.map((m) => {
        const nosso = m.direcao === "out"
        return (
          <div
            key={m.id}
            className={cn(
              "max-w-[80%] rounded-lg border px-3 py-2 text-sm",
              nosso
                ? "justify-self-end border-primary/40 bg-primary/10"
                : "justify-self-start bg-background",
              m.autor === "humano" && "border-primary bg-primary/20",
            )}
          >
            <div className="text-muted-foreground text-xs">
              {m.autor === "humano" && m.usuario
                ? m.usuario
                : (AUTOR[m.autor] ?? m.autor)}{" "}
              · {dataHora(m.criado_em)}
            </div>
            <p className="whitespace-pre-line break-words">
              {m.texto || "[mensagem sem texto]"}
            </p>
          </div>
        )
      })}
      <div ref={fim} />
    </div>
  )
}
