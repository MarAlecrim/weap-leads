import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { useMinhaConta } from "@/hooks/useContas"

const EVENTO = "sem-creditos"

// pacotes avulsos e troca de plano ficam na aba Assinatura
function linkComprar(_empresa?: string) {
  return "/assinatura"
}

/** Abre o aviso de créditos insuficientes (a resposta 402 do servidor traz o detalhe). */
export function avisaSemCreditos(detalhe: string) {
  window.dispatchEvent(new CustomEvent(EVENTO, { detail: detalhe }))
}

/** Erro 402 da API: a conta não tem créditos para a lista. */
export function eSemCreditos(e: unknown): string | null {
  const x = e as {
    status?: number
    body?: { detail?: string }
    message?: string
  }
  if (x?.status !== 402) return null
  return x.body?.detail || x.message || "A conta não tem créditos suficientes."
}

/** Telefone ou e-mail que a conta só vê depois de gastar o crédito: borrado de verdade
 * (o valor que vem do servidor é de mentira, o borrado é só para a tela). */
export function Borrado({ children }: { children: React.ReactNode }) {
  return (
    <span
      className="select-none blur-[5px]"
      title="Aparece ao baixar a planilha ou mandar para o disparo (gasta 1 crédito)."
    >
      <span aria-hidden="true">{children}</span>
      <span className="sr-only">Oculto</span>
    </span>
  )
}

/** Escuta os avisos de créditos insuficientes e mostra o convite para comprar mais. */
export function SemCreditos() {
  const { data } = useMinhaConta()
  const [detalhe, setDetalhe] = useState<string | null>(null)
  useEffect(() => {
    const ouvir = (e: Event) => setDetalhe((e as CustomEvent<string>).detail)
    window.addEventListener(EVENTO, ouvir)
    return () => window.removeEventListener(EVENTO, ouvir)
  }, [])
  return (
    <Dialog
      open={detalhe !== null}
      onOpenChange={(v) => !v && setDetalhe(null)}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Créditos insuficientes</DialogTitle>
          <DialogDescription>{detalhe}</DialogDescription>
        </DialogHeader>
        <p className="text-sm text-muted-foreground">
          Você pode diminuir a lista (marcando só alguns leads ou filtrando
          mais) ou comprar mais créditos.
        </p>
        <DialogFooter>
          <Button variant="outline" onClick={() => setDetalhe(null)}>
            Agora não
          </Button>
          <Button asChild>
            <a href={linkComprar(data?.nome)}>Comprar mais créditos</a>
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** Créditos do mês (só aparece para conta com limite), com aviso quando estão acabando. */
export function Creditos() {
  const { data } = useMinhaConta()
  if (!data?.leads_mes) return null
  const sobram =
    Math.max(data.leads_mes - (data.usados_mes ?? 0), 0) + (data.avulsos ?? 0)
  const acabando = sobram <= data.leads_mes * 0.2
  return (
    <span
      className="flex flex-wrap items-baseline gap-x-2 text-sm text-muted-foreground"
      title="Exportar a planilha e mandar para o disparo gastam 1 crédito por lead. Ver na tela não gasta."
    >
      <span>
        <strong className={acabando ? "text-destructive" : "text-foreground"}>
          {sobram.toLocaleString("pt-BR")}
        </strong>{" "}
        de {data.leads_mes.toLocaleString("pt-BR")} créditos neste ciclo
        {data.avulsos
          ? ` (+${data.avulsos.toLocaleString("pt-BR")} avulsos)`
          : ""}
      </span>
      {acabando && (
        <a
          className="font-medium text-link hover:underline"
          href={linkComprar(data.nome)}
        >
          {sobram ? "Estão acabando. Comprar mais" : "Acabaram. Comprar mais"}
        </a>
      )}
    </span>
  )
}
