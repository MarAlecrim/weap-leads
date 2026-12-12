import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { Megaphone, Pause, Pencil, Play, Plus, Square } from "lucide-react"
import { useState } from "react"

import { type Campanha, CampanhasService, LeadsService } from "@/client"
import { FormCampanha } from "@/components/Campanhas/FormCampanha"
import { erro, resumoFiltros, SITUACOES } from "@/components/Campanhas/util"
import { avisaSemCreditos, eSemCreditos } from "@/components/Leads/Creditos"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import useCustomToast from "@/hooks/useCustomToast"
import { tituloAba } from "@/lib/marca"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/campanhas")({
  component: Campanhas,
  head: () => ({ meta: [{ title: tituloAba("Campanhas") }] }),
})

const numero = new Intl.NumberFormat("pt-BR")

function Campanhas() {
  const { data, isLoading } = useQuery({
    queryKey: ["campanhas"],
    queryFn: () => CampanhasService.listar(),
    refetchInterval: 60_000,
  })
  const { data: opcoes } = useQuery({
    queryKey: ["opcoes"],
    queryFn: () => LeadsService.opcoes(),
    staleTime: Number.POSITIVE_INFINITY,
  })

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Campanhas</h1>
          <p className="text-muted-foreground">
            Cada campanha junta o público, a região, os números que disparam e a
            oferta. Pause, complete e acompanhe o resultado de cada uma.
          </p>
        </div>
        <Button asChild>
          <Link to="/busca">
            <Plus /> Nova campanha
          </Link>
        </Button>
      </div>

      {isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : !data?.disponivel ? (
        <p className="rounded-lg border p-6 text-muted-foreground">
          As campanhas ainda não foram instaladas no banco do disparo.
        </p>
      ) : !data.campanhas.length ? (
        <div className="grid justify-items-center gap-2 rounded-lg border p-10 text-center text-muted-foreground">
          <Megaphone className="size-8" />
          <p>Nenhuma campanha ainda.</p>
          <p className="text-sm">
            Na Busca de leads, escolha o público e a região, clique em Buscar e
            depois em <strong>Criar campanha</strong>.
          </p>
        </div>
      ) : (
        data.campanhas.map((c) => (
          <Cartao key={c.id} c={c} filtros={resumoFiltros(c.filtros, opcoes)} />
        ))
      )}
    </div>
  )
}

function Numero({ rotulo, valor }: { rotulo: string; valor: number }) {
  return (
    <div className="grid">
      <span className="text-lg font-semibold">{numero.format(valor)}</span>
      <span className="text-xs text-muted-foreground">{rotulo}</span>
    </div>
  )
}

const corSituacao: Record<string, string> = {
  rodando: "bg-green-600 text-white",
  pausada: "bg-amber-500 text-white",
  rascunho: "",
  encerrada: "",
}

function Cartao({ c, filtros }: { c: Campanha; filtros: string }) {
  const [editar, setEditar] = useState(false)
  const [encerrar, setEncerrar] = useState(false)
  const [qtd, setQtd] = useState("100")
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()
  const feito = () => {
    qc.invalidateQueries({ queryKey: ["campanhas"] })
    qc.invalidateQueries({ queryKey: ["fila"] })
  }
  const falhou = (e: unknown) => {
    const sem = eSemCreditos(e)
    if (sem) avisaSemCreditos(sem)
    else showErrorToast(erro(e))
  }

  const acao = useMutation({
    mutationFn: (a: "pausar" | "retomar" | "encerrar") => {
      const p = { campanhaId: c.id }
      if (a === "pausar") return CampanhasService.pausar(p)
      if (a === "retomar") return CampanhasService.retomar(p)
      return CampanhasService.encerrar(p)
    },
    onSuccess: (_r, a) => {
      showSuccessToast(
        a === "pausar"
          ? "Campanha pausada."
          : a === "retomar"
            ? "Campanha rodando de novo."
            : "Campanha encerrada.",
      )
      setEncerrar(false)
      feito()
    },
    onError: falhou,
  })

  const encher = useMutation({
    mutationFn: () => {
      const p = { campanhaId: c.id, requestBody: { quantidade: Number(qtd) } }
      return c.situacao === "rascunho"
        ? CampanhasService.iniciar(p)
        : CampanhasService.completar(p)
    },
    onSuccess: (r) => {
      const partes = [`${numero.format(r.adicionados)} leads entraram na fila`]
      if (r.adicionados < r.pedidos)
        partes.push("o filtro não tinha mais leads novos com WhatsApp")
      showSuccessToast(`${partes.join("; ")}.`)
      qc.invalidateQueries({ queryKey: ["minha-conta"] })
      feito()
    },
    onError: falhou,
  })

  const fechada = c.situacao === "encerrada"
  const qtdOk = Number.isInteger(Number(qtd)) && Number(qtd) >= 1

  return (
    <section
      className={cn(
        "grid gap-3 rounded-lg border p-4",
        fechada && "opacity-70",
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="grid gap-1">
          <div className="flex items-center gap-2">
            <h2 className="font-semibold">{c.nome}</h2>
            <Badge
              variant={fechada ? "outline" : "secondary"}
              className={corSituacao[c.situacao]}
            >
              {SITUACOES[c.situacao] ?? c.situacao}
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">{filtros}</p>
          <p className="text-sm">
            <span className="text-muted-foreground">Números: </span>
            {c.instancias?.length ? c.instancias.join(", ") : "nenhum"}
          </p>
          {c.oferta && (
            <p className="text-sm">
              <span className="text-muted-foreground">Oferta: </span>
              {c.oferta}
            </p>
          )}
        </div>
        {!fechada && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => setEditar(true)}>
              <Pencil /> Alterar
            </Button>
            {c.situacao === "rodando" && (
              <Button
                variant="outline"
                size="sm"
                disabled={acao.isPending}
                onClick={() => acao.mutate("pausar")}
              >
                <Pause /> Pausar
              </Button>
            )}
            {c.situacao === "pausada" && (
              <Button
                size="sm"
                disabled={acao.isPending}
                onClick={() => acao.mutate("retomar")}
              >
                <Play /> Retomar
              </Button>
            )}
            <Button
              variant="outline"
              size="sm"
              onClick={() => setEncerrar(true)}
            >
              <Square /> Encerrar
            </Button>
          </div>
        )}
      </div>

      <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 lg:grid-cols-8">
        <Numero rotulo="no total" valor={c.total} />
        <Numero rotulo="na fila" valor={c.na_fila} />
        <Numero rotulo="pausados" valor={c.pausados} />
        <Numero rotulo="enviados" valor={c.enviados} />
        <Numero rotulo="responderam" valor={c.responderam} />
        <Numero rotulo="interessados" valor={c.interessados} />
        <Numero rotulo="pediram para parar" valor={c.descadastros} />
        <Numero rotulo="pulados" valor={c.pulados} />
      </div>

      {!fechada && (
        <div className="flex flex-wrap items-center gap-2 border-t pt-3 text-sm">
          <span>
            {c.situacao === "rascunho" ? "Começar com" : "Completar com mais"}
          </span>
          <Input
            type="number"
            min={1}
            max={3000}
            className="h-8 w-24"
            value={qtd}
            onChange={(e) => setQtd(e.target.value)}
          />
          <span>leads do mesmo filtro</span>
          <Button
            size="sm"
            disabled={encher.isPending || !qtdOk || !c.instancias?.length}
            onClick={() => encher.mutate()}
          >
            {encher.isPending
              ? "Colocando…"
              : c.situacao === "rascunho"
                ? "Começar"
                : "Completar"}
          </Button>
          <span className="text-xs text-muted-foreground">
            1 crédito por lead.
          </span>
        </div>
      )}

      <FormCampanha aberto={editar} onOpenChange={setEditar} campanha={c} />
      <Dialog open={encerrar} onOpenChange={setEncerrar}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Encerrar "{c.nome}"?</DialogTitle>
            <DialogDescription>
              Os {numero.format(c.na_fila + c.pausados)} leads que ainda não
              receberam mensagem saem da fila e voltam para a base. Os créditos
              gastos não voltam. As conversas que já começaram continuam.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setEncerrar(false)}>
              Cancelar
            </Button>
            <Button
              variant="destructive"
              disabled={acao.isPending}
              onClick={() => acao.mutate("encerrar")}
            >
              Encerrar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  )
}
