import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Pencil, Plus, QrCode } from "lucide-react"
import { useState } from "react"

import {
  LeadsService,
  type Numero,
  type NumeroDados,
  WhatsappService,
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useCustomToast from "@/hooks/useCustomToast"
import { AcoesDoNumero, DialogoLerQr, DialogoNovoNumero } from "./Whatsapp"

const UFS = [
  "AC",
  "AL",
  "AM",
  "AP",
  "BA",
  "CE",
  "DF",
  "ES",
  "GO",
  "MA",
  "MG",
  "MS",
  "MT",
  "PA",
  "PB",
  "PE",
  "PI",
  "PR",
  "RJ",
  "RN",
  "RO",
  "RR",
  "RS",
  "SC",
  "SE",
  "SP",
  "TO",
]

const vazio: NumeroDados = {
  instancia: "",
  numero: "",
  responsavel: "",
  aviso: "",
  cidade: "",
  ativo: true,
  ufs: [],
}

/** 5541991348881 vira (41) 99134-8881 */
function fone(v: string) {
  const d = v.replace(/\D/g, "").replace(/^55/, "")
  if (d.length < 10) return v
  return `(${d.slice(0, 2)}) ${d.slice(2, -4)}-${d.slice(-4)}`
}

function Formulario({
  inicial,
  novo,
  onFechar,
}: {
  inicial: NumeroDados
  novo: boolean
  onFechar: () => void
}) {
  const [d, setD] = useState<NumeroDados>(inicial)
  const set = <K extends keyof NumeroDados>(k: K, v: NumeroDados[K]) =>
    setD((atual) => ({ ...atual, [k]: v }))
  const ufs = d.ufs ?? []
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()

  const salvar = useMutation({
    mutationFn: () =>
      novo
        ? LeadsService.criarNumero({ requestBody: d })
        : LeadsService.alterarNumero({
            instancia: d.instancia,
            requestBody: d,
          }),
    onSuccess: () => {
      showSuccessToast(novo ? "Número cadastrado." : "Número salvo.")
      qc.invalidateQueries({ queryKey: ["numeros"] })
      onFechar()
    },
    onError: (e: unknown) => {
      const detalhe = (e as { body?: { detail?: unknown } })?.body?.detail
      showErrorToast(
        typeof detalhe === "string" ? detalhe : "Não foi possível salvar.",
      )
    },
  })

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        salvar.mutate()
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="n-instancia">Instância na Evolution</Label>
          <Input
            id="n-instancia"
            value={d.instancia}
            disabled={!novo}
            placeholder="ex.: Weap-8526-1094"
            onChange={(e) => set("instancia", e.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="n-numero">Número do WhatsApp</Label>
          <Input
            id="n-numero"
            value={d.numero ?? ""}
            placeholder="41 98526-1094"
            onChange={(e) => set("numero", e.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="n-resp">Responsável</Label>
          <Input
            id="n-resp"
            value={d.responsavel}
            onChange={(e) => set("responsavel", e.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="n-aviso">Celular de aviso (lead interessado)</Label>
          <Input
            id="n-aviso"
            value={d.aviso}
            placeholder="41 99134-8881"
            onChange={(e) => set("aviso", e.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="n-cidade">Cidade</Label>
          <Input
            id="n-cidade"
            value={d.cidade ?? ""}
            onChange={(e) => set("cidade", e.target.value)}
          />
        </div>
        <div className="flex items-end gap-2 pb-2">
          <Checkbox
            id="n-ativo"
            checked={d.ativo ?? true}
            onCheckedChange={(v) => set("ativo", v === true)}
          />
          <Label htmlFor="n-ativo" className="font-normal">
            Ligado (dispara e recebe leads)
          </Label>
        </div>
      </div>
      <div className="grid gap-2">
        <Label>
          Estados que atende{" "}
          <span className="font-normal text-muted-foreground">
            (nenhum marcado = atende os estados que não são de outro número)
          </span>
        </Label>
        <div className="grid grid-cols-6 gap-x-3 gap-y-2 sm:grid-cols-9">
          {UFS.map((u) => (
            <div key={u} className="flex items-center gap-1.5">
              <Checkbox
                id={`n-uf-${u}`}
                checked={ufs.includes(u)}
                onCheckedChange={(v) =>
                  set(
                    "ufs",
                    v === true ? [...ufs, u] : ufs.filter((x) => x !== u),
                  )
                }
              />
              <Label htmlFor={`n-uf-${u}`} className="font-normal">
                {u}
              </Label>
            </div>
          ))}
        </div>
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onFechar}>
          Cancelar
        </Button>
        <Button type="submit" disabled={salvar.isPending}>
          {salvar.isPending ? "Salvando…" : "Salvar"}
        </Button>
      </DialogFooter>
    </form>
  )
}

const CONEXAO: Record<string, { texto: string; cor: string }> = {
  conectado: { texto: "Conectado", cor: "bg-green-500" },
  conectando: { texto: "Conectando", cor: "bg-yellow-500" },
  desconectado: { texto: "Desconectado", cor: "bg-red-500" },
}

function Conexao({ estado }: { estado?: string }) {
  if (!estado)
    return (
      <span
        className="text-sm text-muted-foreground"
        title="Esta instância não apareceu em nenhuma Evolution configurada"
      >
        não achado
      </span>
    )
  const c = CONEXAO[estado] ?? { texto: estado, cor: "bg-muted-foreground" }
  return (
    <span className="flex items-center gap-2 text-sm">
      <span className={`size-2 rounded-full ${c.cor}`} />
      {c.texto}
    </span>
  )
}

/** Situação do disparo de um número de cliente: pausa automática (com o botão de retomar) ou
 * quanto mandou hoje do limite do aquecimento. Número da WEAP não tem trava: não mostra nada. */
function TravaDoDisparo({ n }: { n: Numero }) {
  const qc = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const retomar = useMutation({
    mutationFn: () => LeadsService.retomarDisparo({ instancia: n.instancia }),
    onSuccess: () => {
      showSuccessToast("Disparo retomado.")
      qc.invalidateQueries({ queryKey: ["numeros"] })
    },
    onError: (e: unknown) => {
      const detalhe = (e as { body?: { detail?: unknown } })?.body?.detail
      showErrorToast(
        typeof detalhe === "string" ? detalhe : "Não foi possível retomar.",
      )
    },
  })
  if (n.pausado)
    return (
      <div className="mt-1 flex max-w-56 flex-col items-start gap-1">
        <Badge variant="destructive" title={n.pausado}>
          Disparo pausado
        </Badge>
        <span className="text-xs text-muted-foreground">{n.pausado}</span>
        <Button
          variant="outline"
          size="sm"
          disabled={retomar.isPending}
          onClick={() => retomar.mutate()}
        >
          Retomar
        </Button>
      </div>
    )
  if (n.limite_hoje === null || n.limite_hoje === undefined) return null
  return (
    <div className="mt-1 text-xs text-muted-foreground">
      {n.enviados_hoje ?? 0} de {n.limite_hoje} hoje
    </div>
  )
}

/** Números de WhatsApp do disparo: conectar pelo QR code, estados, responsável, celular de aviso,
 * ligado/desligado e excluir. Junta a antiga aba "Conectar WhatsApp". */
export function Numeros() {
  const { data: numeros, isLoading } = useQuery({
    queryKey: ["numeros", "todas"],
    queryFn: () => LeadsService.numeros({ todas: true }),
  })
  // conexão na Evolution: atualiza sozinha a cada 30 s
  const { data: conexao } = useQuery({
    queryKey: ["numeros", "conexao"],
    queryFn: () => LeadsService.conexaoDosNumeros(),
    refetchInterval: 30_000,
  })
  // números da WEAP com a situação na Evolution e os que ainda esperam o QR code
  const { data: meus } = useQuery({
    queryKey: ["whatsapp"],
    queryFn: () => WhatsappService.meusNumeros(),
    refetchInterval: 30_000,
  })
  const daWeap = new Map((meus ?? []).map((m) => [m.instancia, m]))
  const pendentes = (meus ?? []).filter((m) => m.pendente)
  const [conectando, setConectando] = useState(false)
  const [lendo, setLendo] = useState<string | null>(null)
  const [editando, setEditando] = useState<{
    dados: NumeroDados
    novo: boolean
  } | null>(null)

  const editar = (n: Numero) =>
    setEditando({
      novo: false,
      dados: {
        instancia: n.instancia,
        numero: n.numero,
        responsavel: n.responsavel,
        aviso: n.aviso ?? "",
        cidade: n.cidade ?? "",
        ativo: n.ativo,
        ufs: n.ufs,
      },
    })

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold tracking-tight">
            Números de WhatsApp
          </h2>
          <p className="text-muted-foreground">
            Conecte o número lendo o QR code, escolha quem dispara para cada
            estado e quem recebe o aviso de lead interessado
          </p>
        </div>
        {numeros && (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setConectando(true)}>
              <QrCode /> Conectar número
            </Button>
            <Button
              variant="outline"
              title="Cadastrar uma instância que já existe na Evolution"
              onClick={() => setEditando({ dados: vazio, novo: true })}
            >
              <Plus /> Cadastrar instância
            </Button>
          </div>
        )}
      </div>
      {isLoading ? null : numeros === null || numeros === undefined ? (
        <p className="text-sm text-muted-foreground">
          O CRM ainda não está ligado ao banco do disparo.
        </p>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Instância</TableHead>
                <TableHead>Conta</TableHead>
                <TableHead>Número</TableHead>
                <TableHead>Responsável</TableHead>
                <TableHead>Aviso</TableHead>
                <TableHead>Estados</TableHead>
                <TableHead>Situação</TableHead>
                {conexao?.configurado && <TableHead>Conexão</TableHead>}
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {pendentes.map((p) => (
                <TableRow key={p.instancia}>
                  <TableCell className="font-medium">{p.instancia}</TableCell>
                  <TableCell />
                  <TableCell className="text-muted-foreground">—</TableCell>
                  <TableCell>{p.responsavel}</TableCell>
                  <TableCell>{fone(p.aviso)}</TableCell>
                  <TableCell />
                  <TableCell>
                    <Badge variant="secondary">Esperando o QR code</Badge>
                  </TableCell>
                  {conexao?.configurado && <TableCell />}
                  <TableCell>
                    <AcoesDoNumero
                      n={p}
                      rotulo={p.instancia}
                      onLerQr={setLendo}
                    />
                  </TableCell>
                </TableRow>
              ))}
              {numeros.map((n) => (
                <TableRow key={n.instancia}>
                  <TableCell className="font-medium">{n.instancia}</TableCell>
                  <TableCell>{n.conta}</TableCell>
                  <TableCell>{fone(n.numero)}</TableCell>
                  <TableCell>{n.responsavel}</TableCell>
                  <TableCell>{fone(n.aviso ?? "")}</TableCell>
                  <TableCell>
                    {n.ufs.length ? (
                      n.ufs.join(", ")
                    ) : (
                      <span className="text-muted-foreground">
                        demais estados
                      </span>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge variant={n.ativo ? "default" : "secondary"}>
                      {n.ativo ? "Ligado" : "Desligado"}
                    </Badge>
                    <TravaDoDisparo n={n} />
                  </TableCell>
                  {conexao?.configurado && (
                    <TableCell>
                      <Conexao estado={conexao.estados[n.instancia]} />
                    </TableCell>
                  )}
                  <TableCell>
                    <div className="flex justify-end gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Editar ${n.instancia}`}
                        title="Editar"
                        onClick={() => editar(n)}
                      >
                        <Pencil />
                      </Button>
                      <AcoesDoNumero
                        n={daWeap.get(n.instancia)}
                        instancia={n.instancia}
                        rotulo={fone(n.numero) || n.instancia}
                        onLerQr={setLendo}
                      />
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {conexao?.configurado && conexao.falhas.length > 0 && (
        <p className="text-sm text-muted-foreground">
          Não consegui consultar a Evolution em {conexao.falhas.join(", ")}.
        </p>
      )}
      <DialogoNovoNumero
        aberto={conectando}
        onFechar={() => setConectando(false)}
      />
      <DialogoLerQr instancia={lendo} onFechar={() => setLendo(null)} />
      <Dialog
        open={editando !== null}
        onOpenChange={(v) => !v && setEditando(null)}
      >
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>
              {editando?.novo ? "Adicionar número" : "Editar número"}
            </DialogTitle>
            <DialogDescription>
              Mudanças valem no próximo lead que o número tirar da fila.
            </DialogDescription>
          </DialogHeader>
          {editando && (
            <Formulario
              key={editando.dados.instancia || "novo"}
              inicial={editando.dados}
              novo={editando.novo}
              onFechar={() => setEditando(null)}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
