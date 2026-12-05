import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Plus, QrCode, Trash2, Unplug, X } from "lucide-react"
import { useEffect, useState } from "react"

import { type MeuNumero, WhatsappService } from "@/client"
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useAuth from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"

export function fone(v: string) {
  const d = v.replace(/\D/g, "").replace(/^55/, "")
  if (d.length < 10) return v
  return `(${d.slice(0, 2)}) ${d.slice(2, -4)}-${d.slice(-4)}`
}

function detalhe(e: unknown, padrao: string) {
  const d = (e as { body?: { detail?: unknown } })?.body?.detail
  return typeof d === "string" ? d : padrao
}

const SITUACAO: Record<string, { texto: string; cor: string }> = {
  conectado: { texto: "Conectado", cor: "bg-green-500" },
  conectando: { texto: "Conectando", cor: "bg-yellow-500" },
  aguardando: { texto: "Esperando o QR code", cor: "bg-yellow-500" },
  desconectado: { texto: "Desconectado", cor: "bg-red-500" },
  "não achado": { texto: "Não achado na Evolution", cor: "bg-red-500" },
}

/** Travas do disparo do número: quanto já mandou hoje, o limite (aquecimento) e a pausa automática. */
function DisparoHoje({ n }: { n: MeuNumero }) {
  if (n.pausado)
    return (
      <div className="max-w-56 text-sm">
        <span className="font-medium text-destructive">Pausado</span>
        <div className="text-xs text-muted-foreground">
          {n.pausado}. Fale com a WEAP para retomar.
        </div>
      </div>
    )
  if (n.limite_hoje === null || n.limite_hoje === undefined)
    return <span className="text-muted-foreground">—</span>
  return (
    <span className="text-sm">
      {n.enviados_hoje ?? 0} de {n.limite_hoje}
    </span>
  )
}

function Situacao({ estado }: { estado: string }) {
  if (!estado) return <span className="text-muted-foreground">—</span>
  const s = SITUACAO[estado] ?? { texto: estado, cor: "bg-muted-foreground" }
  return (
    <span className="flex items-center gap-2 text-sm">
      <span className={`size-2 rounded-full ${s.cor}`} />
      {s.texto}
    </span>
  )
}

/** Mostra o QR code e pergunta a situação a cada 4 s até o celular ler. */
export function LerQr({
  instancia,
  qrInicial,
  onConectou,
}: {
  instancia: string
  qrInicial?: string | null
  onConectou: (numero: string) => void
}) {
  const { data, error } = useQuery({
    queryKey: ["whatsapp", "qr", instancia],
    queryFn: () => WhatsappService.situacaoDoNumero({ instancia }),
    refetchInterval: (q) =>
      q.state.data?.estado === "conectado" ? false : 4000,
    refetchIntervalInBackground: true,
  })
  const conectou = data?.estado === "conectado"
  useEffect(() => {
    if (conectou) onConectou(data?.numero ?? "")
  }, [conectou, data?.numero, onConectou])
  const qr = data?.qr ?? qrInicial
  return (
    <div className="grid gap-4">
      <ol className="list-decimal space-y-1 pl-5 text-sm">
        <li>Abra o WhatsApp no celular do número.</li>
        <li>
          Toque em <strong>Mais opções (⋮)</strong> ou{" "}
          <strong>Configurações</strong> e depois em{" "}
          <strong>Aparelhos conectados</strong>.
        </li>
        <li>
          Toque em <strong>Conectar um aparelho</strong> e aponte a câmera para
          o código abaixo.
        </li>
      </ol>
      <div className="flex min-h-64 items-center justify-center rounded-lg bg-white p-3">
        {qr ? (
          <img src={qr} alt="QR code do WhatsApp" className="size-64" />
        ) : (
          <span className="text-sm text-neutral-500">Gerando o código…</span>
        )}
      </div>
      <p className="text-sm text-muted-foreground">
        {error
          ? detalhe(error, "Não consegui falar com a Evolution.")
          : "O código muda sozinho a cada poucos segundos. Esta janela fecha quando o número conectar."}
      </p>
    </div>
  )
}

export function NovoNumero({ onFechar }: { onFechar: () => void }) {
  const { user } = useAuth()
  const [responsavel, setResponsavel] = useState(user?.full_name ?? "")
  const [aviso, setAviso] = useState("")
  const [aceite, setAceite] = useState(false)
  const [criado, setCriado] = useState<{
    instancia: string
    qr?: string | null
  } | null>(null)
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()

  const criar = useMutation({
    mutationFn: () =>
      WhatsappService.conectarNumero({
        requestBody: { responsavel, aviso, aceite },
      }),
    onSuccess: (r) => {
      setCriado({ instancia: r.instancia, qr: r.qr })
      qc.invalidateQueries({ queryKey: ["whatsapp"] })
    },
    onError: (e) =>
      showErrorToast(detalhe(e, "Não foi possível começar a conexão.")),
  })

  if (criado)
    return (
      <LerQr
        instancia={criado.instancia}
        qrInicial={criado.qr}
        onConectou={(numero) => {
          showSuccessToast(
            numero
              ? `WhatsApp ${fone(numero)} conectado.`
              : "WhatsApp conectado.",
          )
          qc.invalidateQueries({ queryKey: ["whatsapp"] })
          qc.invalidateQueries({ queryKey: ["numeros"] })
          onFechar()
        }}
      />
    )

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        criar.mutate()
      }}
    >
      <div className="grid gap-1.5">
        <Label htmlFor="w-resp">Responsável pelo número</Label>
        <Input
          id="w-resp"
          value={responsavel}
          onChange={(e) => setResponsavel(e.target.value)}
          placeholder="Quem atende os leads interessados"
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="w-aviso">Celular que recebe o aviso de lead</Label>
        <Input
          id="w-aviso"
          value={aviso}
          onChange={(e) => setAviso(e.target.value)}
          placeholder="41 99999-0000"
          inputMode="tel"
        />
        <p className="text-xs text-muted-foreground">
          Precisa ser outro celular, não o número que vai ser conectado.
        </p>
      </div>
      <div className="grid gap-3 rounded-lg border p-3 text-sm">
        <p className="font-medium">Antes de conectar</p>
        <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
          <li>
            O WhatsApp pode bloquear números que mandam muitas mensagens para
            quem não conhece. O número é seu e o risco de bloqueio também.
          </li>
          <li>
            Use um chip só para prospecção, com WhatsApp já em uso há algum
            tempo, foto e nome da empresa. Não use o número principal da
            empresa.
          </li>
          <li>
            Número novo manda poucas mensagens nos primeiros dias (aquecimento).
          </li>
        </ul>
        <div className="flex items-start gap-2">
          <Checkbox
            id="w-aceite"
            checked={aceite}
            onCheckedChange={(v) => setAceite(v === true)}
          />
          <Label htmlFor="w-aceite" className="font-normal leading-snug">
            Li e aceito: o número é meu e o risco de bloqueio é meu.
          </Label>
        </div>
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onFechar}>
          Cancelar
        </Button>
        <Button type="submit" disabled={criar.isPending || !aceite}>
          {criar.isPending ? "Criando…" : "Mostrar QR code"}
        </Button>
      </DialogFooter>
    </form>
  )
}

/** Botões de um número: QR code (ainda não conectou ou caiu), desconectar e excluir.
 * Usado na aba WhatsApp (cliente) e na aba Números de WhatsApp (WEAP). Sem `n`, só o excluir. */
export function AcoesDoNumero({
  n,
  instancia,
  rotulo,
  onLerQr,
}: {
  n?: MeuNumero
  instancia?: string
  rotulo: string
  onLerQr: (instancia: string) => void
}) {
  const inst = n?.instancia ?? instancia ?? ""
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()
  const atualiza = () => {
    qc.invalidateQueries({ queryKey: ["whatsapp"] })
    qc.invalidateQueries({ queryKey: ["numeros"] })
  }
  const desconectar = useMutation({
    mutationFn: () => WhatsappService.desconectarNumero({ instancia: inst }),
    onSuccess: () => {
      showSuccessToast("Número desconectado.")
      atualiza()
    },
    onError: (e) => showErrorToast(detalhe(e, "Não foi possível desconectar.")),
  })
  const excluir = useMutation({
    mutationFn: () => WhatsappService.excluirNumero({ instancia: inst }),
    onSuccess: () => {
      if (!n?.pendente) showSuccessToast("Número excluído.")
      atualiza()
    },
    onError: (e) => showErrorToast(detalhe(e, "Não foi possível excluir.")),
  })

  if (n?.pendente)
    return (
      <div className="flex justify-end gap-1">
        <Button variant="outline" size="sm" onClick={() => onLerQr(inst)}>
          <QrCode /> QR code
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Cancelar ${inst}`}
          title="Cancelar"
          disabled={excluir.isPending}
          onClick={() => excluir.mutate()}
        >
          <X />
        </Button>
      </div>
    )
  const estado = n?.estado ?? ""
  return (
    <div className="flex justify-end gap-1">
      {n && estado === "conectado" && (
        <Button
          variant="ghost"
          size="sm"
          disabled={desconectar.isPending}
          onClick={() => {
            if (
              window.confirm(
                `Desconectar ${rotulo}? O disparo e o agente param de usar esse número até você conectar de novo.`,
              )
            )
              desconectar.mutate()
          }}
        >
          <Unplug /> Desconectar
        </Button>
      )}
      {n &&
        estado !== "conectado" &&
        estado !== "" &&
        estado !== "não achado" && (
          <Button variant="outline" size="sm" onClick={() => onLerQr(inst)}>
            <QrCode /> Reconectar
          </Button>
        )}
      <Button
        variant="ghost"
        size="icon"
        aria-label={`Excluir ${inst}`}
        title="Excluir número"
        className="text-destructive hover:text-destructive"
        disabled={excluir.isPending}
        onClick={() => {
          if (
            window.confirm(
              `Excluir ${rotulo}? O número sai do disparo e do agente e é apagado da Evolution. As conversas que já aconteceram continuam no CRM. Não dá para desfazer: para usar de novo, conecte o número outra vez.`,
            )
          )
            excluir.mutate()
        }}
      >
        <Trash2 />
      </Button>
    </div>
  )
}

/** Janela do QR code de um número que já existe (pendente ou desconectado). */
export function DialogoLerQr({
  instancia,
  onFechar,
}: {
  instancia: string | null
  onFechar: () => void
}) {
  const { showSuccessToast } = useCustomToast()
  const qc = useQueryClient()
  return (
    <Dialog open={instancia !== null} onOpenChange={(v) => !v && onFechar()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Ler o QR code</DialogTitle>
          <DialogDescription>{instancia}</DialogDescription>
        </DialogHeader>
        {instancia && (
          <LerQr
            instancia={instancia}
            onConectou={() => {
              showSuccessToast("WhatsApp conectado.")
              qc.invalidateQueries({ queryKey: ["whatsapp"] })
              qc.invalidateQueries({ queryKey: ["numeros"] })
              onFechar()
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}

/** Janela de conectar um número novo (dados, aviso de bloqueio e QR code). */
export function DialogoNovoNumero({
  aberto,
  onFechar,
}: {
  aberto: boolean
  onFechar: () => void
}) {
  return (
    <Dialog open={aberto} onOpenChange={(v) => !v && onFechar()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Conectar número</DialogTitle>
          <DialogDescription>
            O número entra na sua conta assim que o QR code for lido.
          </DialogDescription>
        </DialogHeader>
        {aberto && <NovoNumero onFechar={onFechar} />}
      </DialogContent>
    </Dialog>
  )
}

export function Whatsapp() {
  const [novo, setNovo] = useState(false)
  const [lendo, setLendo] = useState<string | null>(null)
  const { data: numeros, isLoading } = useQuery({
    queryKey: ["whatsapp"],
    queryFn: () => WhatsappService.meusNumeros(),
    refetchInterval: 30000,
  })
  const comTravas = !!numeros?.some(
    (n) => n.pausado || (n.limite_hoje !== null && n.limite_hoje !== undefined),
  )

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold tracking-tight">
            Números de WhatsApp
          </h2>
          <p className="text-muted-foreground">
            Conecte o número lendo o QR code com o celular. O agente de IA passa
            a responder por ele.
          </p>
        </div>
        <Button onClick={() => setNovo(true)}>
          <Plus /> Conectar número
        </Button>
      </div>
      {isLoading ? null : !numeros?.length ? (
        <p className="text-sm text-muted-foreground">
          Nenhum número conectado ainda.
        </p>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Número</TableHead>
                <TableHead>Responsável</TableHead>
                <TableHead>Aviso de lead</TableHead>
                <TableHead>Situação</TableHead>
                {comTravas && <TableHead>Disparo hoje</TableHead>}
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {numeros.map((n) => (
                <TableRow key={n.instancia}>
                  <TableCell className="font-medium">
                    {n.numero ? fone(n.numero) : "—"}
                    <div className="text-xs font-normal text-muted-foreground">
                      {n.instancia}
                    </div>
                  </TableCell>
                  <TableCell>{n.responsavel}</TableCell>
                  <TableCell>{fone(n.aviso)}</TableCell>
                  <TableCell>
                    <Situacao estado={n.estado} />
                  </TableCell>
                  {comTravas && (
                    <TableCell>
                      <DisparoHoje n={n} />
                    </TableCell>
                  )}
                  <TableCell>
                    <AcoesDoNumero
                      n={n}
                      rotulo={fone(n.numero) || n.instancia}
                      onLerQr={setLendo}
                    />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <DialogoNovoNumero aberto={novo} onFechar={() => setNovo(false)} />
      <DialogoLerQr instancia={lendo} onFechar={() => setLendo(null)} />
    </div>
  )
}
