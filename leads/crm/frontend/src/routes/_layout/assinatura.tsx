import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import {
  AssinaturaService,
  type Catalogo,
  type Estado,
  type Link,
  type PlanoPublico,
} from "@/client"
import { Badge } from "@/components/ui/badge"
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
import useAuth from "@/hooks/useAuth"
import { CONTA_WEAP } from "@/hooks/useContas"
import useCustomToast from "@/hooks/useCustomToast"
import { data, num, reais, SITUACAO } from "@/lib/assinatura"
import { tituloAba } from "@/lib/marca"
import { handleError } from "@/utils"

type Busca = { plano?: string; periodo?: string; pago?: string }

export const Route = createFileRoute("/_layout/assinatura")({
  component: Assinatura,
  validateSearch: (s: Record<string, unknown>): Busca => ({
    plano: typeof s.plano === "string" ? s.plano : undefined,
    periodo: typeof s.periodo === "string" ? s.periodo : undefined,
    pago: typeof s.pago === "string" ? s.pago : undefined,
  }),
  head: () => ({ meta: [{ title: tituloAba("Assinatura") }] }),
})

const TIPO: Record<string, string> = {
  mensalidade: "Assinatura",
  implantacao: "Implantação",
  avulso: "Pacote de leads",
  upgrade: "Diferença de plano",
  extra: "Número extra",
}

const STATUS: Record<string, string> = {
  PENDING: "Em aberto",
  OVERDUE: "Vencida",
  CONFIRMED: "Paga",
  RECEIVED: "Paga",
  RECEIVED_IN_CASH: "Paga",
  REFUNDED: "Estornada",
  REFUND_REQUESTED: "Estorno pedido",
  DELETED: "Cancelada",
}

const RECURSO: Record<string, string> = {
  funil: "Funil (kanban)",
  campanhas: "Campanhas",
  disparo: "Disparo pelo WhatsApp",
  agente: "Agente de IA",
  roteiro_proprio: "Roteiro da sua empresa",
  aviso_quente: "Aviso de lead quente",
  numeros_por_estado: "Números por estado e nicho",
}

function abre(link?: string) {
  if (link) window.open(link, "_blank", "noopener")
}

function Assinatura() {
  const { user } = useAuth()
  const busca = Route.useSearch()
  const qc = useQueryClient()
  const { showErrorToast, showSuccessToast } = useCustomToast()
  const estado = useQuery({
    queryKey: ["assinatura"],
    queryFn: () => AssinaturaService.estado(),
    enabled: !!user?.is_superuser && user.conta_id !== CONTA_WEAP,
    refetchInterval: busca.pago ? 10_000 : false,
  })
  const catalogo = useQuery({
    queryKey: ["catalogo"],
    queryFn: () => AssinaturaService.catalogo(),
    staleTime: 3_600_000,
  })
  const recarrega = () => {
    qc.invalidateQueries({ queryKey: ["assinatura"] })
    qc.invalidateQueries({ queryKey: ["minha-conta"] })
  }
  const depois = (r: Link) => {
    recarrega()
    if (r.link) {
      showSuccessToast(
        "Abrimos a fatura numa nova aba. O plano libera quando o pagamento entrar.",
      )
      abre(r.link)
    } else if (r.mensagem) {
      showSuccessToast(r.mensagem)
    } else if (r.vale_em) {
      showSuccessToast(`Troca agendada para ${data(r.vale_em)}.`)
    } else {
      showSuccessToast("Pronto!")
    }
  }

  if (!user) return null
  if (!user.is_superuser || user.conta_id === CONTA_WEAP)
    return (
      <p className="text-muted-foreground">
        Só o administrador da conta vê a assinatura. Fale com ele para mudar de
        plano ou comprar créditos.
      </p>
    )
  if (!estado.data || !catalogo.data) return <p>Carregando…</p>
  const e = estado.data
  const sem =
    ["teste", "teste_encerrado", "cancelada", "aguardando"].includes(
      e.situacao,
    ) || !e.plano

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">Assinatura</h1>
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${SITUACAO[e.situacao]?.cor ?? ""}`}
        >
          {SITUACAO[e.situacao]?.txt ?? e.situacao}
        </span>
      </div>
      {!e.cobranca_ligada && (
        <p className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          O pagamento on-line ainda não está ligado. Fale com a gente pelo
          contato@clientto.com.br para assinar.
        </p>
      )}
      <Aviso e={e} />
      {sem ? (
        <Escolher
          e={e}
          c={catalogo.data}
          inicial={busca.plano}
          periodoInicial={busca.periodo}
          onFeito={depois}
          onErro={handleError.bind(showErrorToast)}
        />
      ) : (
        <Plano
          e={e}
          c={catalogo.data}
          onFeito={depois}
          onErro={handleError.bind(showErrorToast)}
        />
      )}
      <Faturas e={e} />
      <DadosCobranca
        e={e}
        onFeito={recarrega}
        onErro={handleError.bind(showErrorToast)}
      />
    </div>
  )
}

function Aviso({ e }: { e: Estado }) {
  const aberta = e.faturas.find(
    (f) =>
      f.situacao === "OVERDUE" ||
      (f.situacao === "PENDING" && f.tipo === "mensalidade"),
  )
  if (e.situacao === "teste")
    return (
      <p className="text-sm">
        Seu teste grátis vai até <strong>{data(e.teste_ate)}</strong>. Assine
        quando quiser: o que você já fez continua na conta.
      </p>
    )
  if (e.situacao === "teste_encerrado")
    return (
      <p className="text-sm">
        Seu teste terminou. Escolha um plano para voltar a usar o Clientto. Seus
        dados estão guardados.
      </p>
    )
  if (e.situacao === "aguardando")
    return (
      <p className="text-sm">
        Assinatura criada. O plano libera assim que o pagamento entrar.{" "}
        {aberta?.link && (
          <a
            className="font-medium underline"
            href={aberta.link}
            target="_blank"
            rel="noreferrer"
          >
            Abrir a fatura
          </a>
        )}
      </p>
    )
  if (["atrasada", "restrita", "suspensa"].includes(e.situacao))
    return (
      <div className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">
        {e.situacao === "atrasada" &&
          "Sua fatura venceu. Pague em até 3 dias para não travar a exportação e o disparo."}
        {e.situacao === "restrita" &&
          "Exportação, disparo e compra de pacotes estão travados até a fatura ser paga."}
        {e.situacao === "suspensa" &&
          "A conta está suspensa. Pague a fatura para voltar a usar."}{" "}
        {aberta?.link && (
          <a
            className="font-semibold underline"
            href={aberta.link}
            target="_blank"
            rel="noreferrer"
          >
            Pagar agora
          </a>
        )}
      </div>
    )
  if (e.cancelar_em)
    return (
      <p className="text-sm">
        Assinatura cancelada. A conta funciona até{" "}
        <strong>{data(e.cancelar_em)}</strong>.
      </p>
    )
  return null
}

function CartaoPlano({
  p,
  anual,
  escolhido,
  atual,
  onClick,
}: {
  p: PlanoPublico
  anual: boolean
  escolhido: boolean
  atual?: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex flex-col gap-2 rounded-lg border p-4 text-left transition ${escolhido ? "border-primary ring-2 ring-primary" : "hover:border-primary/50"}`}
    >
      <div className="flex items-center justify-between">
        <span className="font-semibold">{p.nome}</span>
        {atual && <Badge variant="secondary">Seu plano</Badge>}
      </div>
      <span className="text-2xl font-bold">
        {reais(anual ? p.anual_centavos : p.mensal_centavos)}
        <span className="text-sm font-normal text-muted-foreground">
          {anual ? "/ano" : "/mês"}
        </span>
      </span>
      {anual && (
        <span className="text-xs text-muted-foreground">
          equivale a {reais(p.anual_centavos / 12)}/mês
        </span>
      )}
      <ul className="mt-1 grid gap-1 text-sm">
        <li>{num(p.leads)} leads por mês</li>
        <li>
          {p.usuarios} usuário{p.usuarios > 1 ? "s" : ""}
        </li>
        <li>
          {p.numeros
            ? `${p.numeros} número${p.numeros > 1 ? "s" : ""} de WhatsApp`
            : "Sem disparo pelo WhatsApp"}
        </li>
        {p.recursos
          .filter((r) => r !== "disparo")
          .map((r) => (
            <li key={r} className="text-muted-foreground">
              {RECURSO[r] ?? r}
            </li>
          ))}
      </ul>
    </button>
  )
}

function Escolher({
  e,
  c,
  inicial,
  periodoInicial,
  onFeito,
  onErro,
}: {
  e: Estado
  c: Catalogo
  inicial?: string
  periodoInicial?: string
  onFeito: (r: Link) => void
  onErro: (err: never) => void
}) {
  const [plano, setPlano] = useState(
    inicial && c.planos.some((p) => p.codigo === inicial)
      ? inicial
      : "prospeccao",
  )
  const [anual, setAnual] = useState(periodoInicial === "anual")
  const [extras, setExtras] = useState(0)
  const [implantacao, setImplantacao] = useState(plano === "completo")
  useEffect(() => setImplantacao(plano === "completo"), [plano])
  const p = c.planos.find((x) => x.codigo === plano) as PlanoPublico
  const temDisparo = p.recursos.includes("disparo")
  const valor =
    (anual ? p.anual_centavos : p.mensal_centavos) +
    (temDisparo ? extras * c.numero_extra_centavos * (anual ? 10 : 1) : 0)
  const faltaDados = !e.cnpj || !e.email_cobranca || !e.razao_social
  const assina = useMutation({
    mutationFn: () =>
      AssinaturaService.assinar({
        requestBody: {
          plano,
          periodicidade: anual ? "anual" : "mensal",
          numeros_extras: temDisparo ? extras : 0,
          implantacao,
          forma: "UNDEFINED",
        },
      }),
    onSuccess: onFeito,
    onError: onErro,
  })
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">Escolha o plano</h2>
        <div className="inline-flex rounded-md border p-0.5 text-sm">
          <button
            type="button"
            className={`rounded px-3 py-1 ${!anual ? "bg-primary text-primary-foreground" : ""}`}
            onClick={() => setAnual(false)}
          >
            Mensal
          </button>
          <button
            type="button"
            className={`rounded px-3 py-1 ${anual ? "bg-primary text-primary-foreground" : ""}`}
            onClick={() => setAnual(true)}
          >
            Anual: pague 10, use 12
          </button>
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {c.planos.map((x) => (
          <CartaoPlano
            key={x.codigo}
            p={x}
            anual={anual}
            escolhido={x.codigo === plano}
            onClick={() => setPlano(x.codigo)}
          />
        ))}
      </div>
      <div className="grid gap-3 rounded-lg border p-4">
        {temDisparo && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span>
              Números de WhatsApp extras ({reais(c.numero_extra_centavos)}/mês
              cada)
            </span>
            <div className="flex items-center gap-1">
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label="Menos um número"
                disabled={extras <= 0}
                onClick={() => setExtras((n) => Math.max(0, n - 1))}
              >
                −
              </Button>
              <span className="w-8 text-center font-medium tabular-nums">
                {extras}
              </span>
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label="Mais um número"
                disabled={extras >= 10}
                onClick={() => setExtras((n) => Math.min(10, n + 1))}
              >
                +
              </Button>
            </div>
          </div>
        )}
        <div className="flex items-center gap-2 text-sm">
          <Checkbox
            id="implantacao"
            checked={implantacao}
            onCheckedChange={(v) => setImplantacao(v === true)}
          />
          <Label htmlFor="implantacao" className="font-normal">
            Implantação assistida ({reais(c.implantacao_centavos)}, uma vez): a
            gente configura com você.
          </Label>
        </div>
        <p className="text-sm">
          Total: <strong>{reais(valor)}</strong> {anual ? "por ano" : "por mês"}
          {implantacao && (
            <> + {reais(c.implantacao_centavos)} de implantação</>
          )}
          . Pix, boleto ou cartão. Sem fidelidade.
        </p>
        {faltaDados && (
          <p className="text-sm text-amber-700">
            Preencha os dados de cobrança abaixo antes de assinar.
          </p>
        )}
        <div>
          <Button
            disabled={faltaDados || assina.isPending}
            onClick={() => assina.mutate()}
          >
            {assina.isPending ? "Criando a fatura…" : "Assinar e pagar"}
          </Button>
        </div>
      </div>
    </section>
  )
}

function Plano({
  e,
  c,
  onFeito,
  onErro,
}: {
  e: Estado
  c: Catalogo
  onFeito: (r: Link) => void
  onErro: (err: never) => void
}) {
  const [troca, setTroca] = useState<string | null>(null)
  const [cancelando, setCancelando] = useState(false)
  const [motivo, setMotivo] = useState("")
  const qc = useQueryClient()
  const atual = c.planos.find((x) => x.codigo === e.plano)
  const anual = e.periodicidade === "anual"
  const mTroca = useMutation({
    mutationFn: (plano: string) =>
      AssinaturaService.trocarPlano({ requestBody: { plano } }),
    onSuccess: (r) => {
      setTroca(null)
      onFeito(r)
    },
    onError: onErro,
  })
  const mPacote = useMutation({
    mutationFn: (quantidade: number) =>
      AssinaturaService.comprarPacote({ requestBody: { quantidade } }),
    onSuccess: onFeito,
    onError: onErro,
  })
  const mNumero = useMutation({
    mutationFn: () =>
      AssinaturaService.comprarNumero({ requestBody: { quantidade: 1 } }),
    onSuccess: onFeito,
    onError: onErro,
  })
  const mCancela = useMutation({
    mutationFn: () => AssinaturaService.cancelar({ requestBody: { motivo } }),
    onSuccess: (r) => {
      setCancelando(false)
      qc.invalidateQueries({ queryKey: ["assinatura"] })
      onFeito({
        link: "",
        valor_centavos: 0,
        vale_em: null,
        mensagem: r.reembolso_centavos
          ? `Cancelada. Reembolso de ${reais(r.reembolso_centavos)} pedido.`
          : `Cancelada. A conta funciona até ${data(r.funciona_ate)}.`,
      })
    },
    onError: onErro,
  })
  const sobra = Math.max(e.cota - e.usados, 0)
  const ordem = c.planos.map((x) => x.codigo)
  const pTroca = c.planos.find((x) => x.codigo === troca)
  const sobe = troca ? ordem.indexOf(troca) > ordem.indexOf(e.plano) : false
  const podeComprar = e.situacao === "ativa" || e.situacao === "atrasada"
  return (
    <section className="flex flex-col gap-6">
      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-lg border p-4">
          <p className="text-sm text-muted-foreground">Plano</p>
          <p className="text-xl font-semibold">{atual?.nome ?? e.plano_nome}</p>
          <p className="text-sm">
            {reais(e.preco_centavos)} {anual ? "por ano" : "por mês"}
          </p>
          {e.plano_proximo && (
            <p className="mt-1 text-xs text-muted-foreground">
              Muda para{" "}
              {c.planos.find((x) => x.codigo === e.plano_proximo)?.nome} em{" "}
              {data(e.plano_proximo_em)}.
            </p>
          )}
        </div>
        <div className="rounded-lg border p-4">
          <p className="text-sm text-muted-foreground">
            Leads neste ciclo (renova em {data(e.ciclo_fim)} + 1 dia)
          </p>
          <p className="text-xl font-semibold">
            {num(sobra)}{" "}
            <span className="text-sm font-normal">de {num(e.cota)}</span>
          </p>
          <p className="text-sm">+ {num(e.avulsos)} de pacotes avulsos</p>
        </div>
        <div className="rounded-lg border p-4">
          <p className="text-sm text-muted-foreground">Em uso</p>
          <p className="text-sm">
            Usuários: {e.usuarios} de {e.usuarios_max ?? "∞"}
          </p>
          <p className="text-sm">
            Números de WhatsApp: {e.numeros} de {e.numeros_max ?? "∞"}
            {e.numeros_extras ? ` (${e.numeros_extras} extra)` : ""}
          </p>
        </div>
      </div>

      {e.situacao === "ativa" && !e.cancelar_em && (
        <div className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">Trocar de plano</h2>
          <div className="grid gap-4 md:grid-cols-3">
            {c.planos.map((x) => (
              <CartaoPlano
                key={x.codigo}
                p={x}
                anual={anual}
                atual={x.codigo === e.plano}
                escolhido={x.codigo === troca}
                onClick={() => x.codigo !== e.plano && setTroca(x.codigo)}
              />
            ))}
          </div>
        </div>
      )}

      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Comprar mais</h2>
        <div className="flex flex-wrap gap-2">
          {Object.entries(c.pacotes).map(([q, preco]) => (
            <Button
              key={q}
              variant="outline"
              disabled={!podeComprar || mPacote.isPending}
              onClick={() => mPacote.mutate(Number(q))}
            >
              {num(Number(q))} leads por {reais(preco)}
            </Button>
          ))}
          {atual?.recursos.includes("disparo") && (
            <Button
              variant="outline"
              disabled={e.situacao !== "ativa" || mNumero.isPending}
              onClick={() => mNumero.mutate()}
            >
              +1 número de WhatsApp ({reais(c.numero_extra_centavos)}/mês)
            </Button>
          )}
        </div>
        <p className="text-xs text-muted-foreground">
          Pacotes avulsos valem 12 meses e só são usados depois que a cota do
          mês acaba.
        </p>
      </div>

      {!e.cancelar_em && (
        <div>
          <Button
            variant="ghost"
            className="text-destructive"
            onClick={() => setCancelando(true)}
          >
            Cancelar assinatura
          </Button>
        </div>
      )}

      <Dialog open={!!troca} onOpenChange={(v) => !v && setTroca(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Mudar para o {pTroca?.nome}?</DialogTitle>
            <DialogDescription>
              {sobe
                ? "Você paga só a diferença proporcional aos dias que faltam neste ciclo. O plano novo libera assim que o pagamento entrar."
                : `O plano menor vale a partir da próxima renovação (${data(e.ciclo_fim)} + 1 dia). Até lá, nada muda e não há devolução.`}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setTroca(null)}>
              Voltar
            </Button>
            <Button
              disabled={mTroca.isPending}
              onClick={() => troca && mTroca.mutate(troca)}
            >
              Confirmar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={cancelando} onOpenChange={setCancelando}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Cancelar a assinatura?</DialogTitle>
            <DialogDescription>
              {anual
                ? "No plano anual, devolvemos o valor pago menos os meses usados a preço mensal cheio. A conta funciona até o fim do mês atual."
                : `A conta continua funcionando até ${data(e.ciclo_fim)}. Depois disso, você tem 60 dias para exportar o que é seu.`}
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-1.5">
            <Label htmlFor="motivo">Por que está cancelando? (opcional)</Label>
            <Input
              id="motivo"
              value={motivo}
              onChange={(ev) => setMotivo(ev.target.value)}
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCancelando(false)}>
              Voltar
            </Button>
            <Button
              variant="destructive"
              disabled={mCancela.isPending}
              onClick={() => mCancela.mutate()}
            >
              Cancelar assinatura
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  )
}

function Faturas({ e }: { e: Estado }) {
  if (!e.faturas.length) return null
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">Faturas</h2>
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">
          <thead className="bg-muted/50 text-left">
            <tr>
              <th className="p-2">Vencimento</th>
              <th className="p-2">O quê</th>
              <th className="p-2">Valor</th>
              <th className="p-2">Situação</th>
              <th className="p-2" />
            </tr>
          </thead>
          <tbody>
            {e.faturas.map((f) => (
              <tr key={f.id} className="border-t">
                <td className="p-2">{data(f.vencimento)}</td>
                <td className="p-2">{TIPO[f.tipo] ?? f.tipo}</td>
                <td className="p-2">{reais(f.valor_centavos)}</td>
                <td className="p-2">{STATUS[f.situacao] ?? f.situacao}</td>
                <td className="flex gap-3 p-2">
                  {f.link && (
                    <a
                      className="underline"
                      href={f.link}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {["PENDING", "OVERDUE"].includes(f.situacao)
                        ? "Pagar / trocar cartão"
                        : "Recibo"}
                    </a>
                  )}
                  {f.nota_link && (
                    <a
                      className="underline"
                      href={f.nota_link}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Nota fiscal
                    </a>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function DadosCobranca({
  e,
  onFeito,
  onErro,
}: {
  e: Estado
  onFeito: () => void
  onErro: (err: never) => void
}) {
  const [d, setD] = useState({
    cnpj: e.cnpj,
    razao_social: e.razao_social,
    email_cobranca: e.email_cobranca,
    celular: e.celular,
  })
  const { showSuccessToast } = useCustomToast()
  const salva = useMutation({
    mutationFn: () => AssinaturaService.salvarDados({ requestBody: d }),
    onSuccess: () => {
      showSuccessToast("Dados de cobrança salvos.")
      onFeito()
    },
    onError: onErro,
  })
  const set = (k: keyof typeof d, v: string) => setD({ ...d, [k]: v })
  return (
    <section className="flex max-w-xl flex-col gap-3">
      <h2 className="text-lg font-semibold">Dados de cobrança e nota fiscal</h2>
      <div className="grid gap-3 md:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="d-razao">Razão social</Label>
          <Input
            id="d-razao"
            value={d.razao_social}
            onChange={(ev) => set("razao_social", ev.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="d-cnpj">CNPJ</Label>
          <Input
            id="d-cnpj"
            value={d.cnpj}
            onChange={(ev) => set("cnpj", ev.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="d-email">E-mail da cobrança e da nota</Label>
          <Input
            id="d-email"
            type="email"
            value={d.email_cobranca}
            onChange={(ev) => set("email_cobranca", ev.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="d-cel">Celular</Label>
          <Input
            id="d-cel"
            value={d.celular}
            onChange={(ev) => set("celular", ev.target.value)}
          />
        </div>
      </div>
      <div>
        <Button
          variant="outline"
          disabled={salva.isPending}
          onClick={() => salva.mutate()}
        >
          Salvar dados
        </Button>
      </div>
    </section>
  )
}
