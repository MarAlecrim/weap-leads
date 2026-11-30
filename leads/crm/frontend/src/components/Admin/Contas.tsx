import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Pencil, Plus } from "lucide-react"
import { useState } from "react"

import {
  type ContaDados,
  type ContaPublica,
  ContasService,
  LeadsService,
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
import { CONTA_WEAP, useContas } from "@/hooks/useContas"
import useCustomToast from "@/hooks/useCustomToast"
import { avisoDoAgente, RoteiroCampos, roteiroVazio } from "./Roteiro"

function Formulario({
  conta,
  onFechar,
}: {
  conta: ContaPublica | null
  onFechar: () => void
}) {
  const [d, setD] = useState<ContaDados>({
    ...roteiroVazio,
    nome: conta?.nome ?? "",
    ativo: conta?.ativo ?? true,
    leads_mes: conta?.leads_mes ?? 0,
    numeros: conta?.numeros ?? [],
    ramo: conta?.ramo ?? "",
    descricao: conta?.descricao ?? "",
    assunto: conta?.assunto ?? "",
    oferta: conta?.oferta ?? "",
    regras: conta?.regras ?? "",
  })
  const marcados = d.numeros ?? []
  const weap = conta?.id === CONTA_WEAP
  // números livres (os da WEAP) mais os que já são desta conta
  const { data: livres } = useQuery({
    queryKey: ["numeros"],
    queryFn: () => LeadsService.numeros(),
  })
  const opcoes = Array.from(
    new Set([
      ...(livres ?? []).map((n) => n.instancia),
      ...(conta?.numeros ?? []),
    ]),
  ).sort()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const qc = useQueryClient()

  const salvar = useMutation({
    mutationFn: () =>
      conta
        ? ContasService.alterar({ contaId: conta.id, requestBody: d })
        : ContasService.criar({ requestBody: d }),
    onSuccess: (res) => {
      const aviso = avisoDoAgente(res.agente)
      if (aviso) showErrorToast(aviso)
      else showSuccessToast(conta ? "Conta salva." : "Conta criada.")
      qc.invalidateQueries({ queryKey: ["contas"] })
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
      <div className="grid gap-1.5">
        <Label htmlFor="c-nome">Nome do cliente</Label>
        <Input
          id="c-nome"
          value={d.nome}
          onChange={(e) => setD({ ...d, nome: e.target.value })}
        />
      </div>
      {!weap && (
        <div className="flex items-center gap-2">
          <Checkbox
            id="c-ativo"
            checked={d.ativo ?? true}
            onCheckedChange={(v) => setD({ ...d, ativo: v === true })}
          />
          <Label htmlFor="c-ativo" className="font-normal">
            Ligada (os usuários da conta conseguem entrar)
          </Label>
        </div>
      )}
      {!weap && (
        <div className="grid gap-1.5">
          <Label htmlFor="c-leads">Leads por mês (créditos)</Label>
          <Input
            id="c-leads"
            type="number"
            min={0}
            step={100}
            value={d.leads_mes ?? 0}
            onChange={(e) =>
              setD({
                ...d,
                leads_mes: Math.max(0, Number(e.target.value) || 0),
              })
            }
          />
          <p className="text-xs text-muted-foreground">
            Exportar a planilha e mandar ao disparo gastam 1 por lead. 0 = sem
            limite.
          </p>
        </div>
      )}
      {weap ? (
        <p className="text-muted-foreground text-sm">
          A WEAP fica com todos os números que não estão em outra conta.
        </p>
      ) : (
        <div className="grid gap-2">
          <Label>Números de WhatsApp da conta</Label>
          <p className="text-muted-foreground text-xs">
            Só estes números disparam as levas do cliente, e só as conversas
            deles aparecem para ele.
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {opcoes.map((i) => (
              <label
                key={i}
                htmlFor={`c-num-${i}`}
                className="flex items-center gap-2 text-sm"
              >
                <Checkbox
                  id={`c-num-${i}`}
                  checked={marcados.includes(i)}
                  onCheckedChange={(v) =>
                    setD({
                      ...d,
                      numeros:
                        v === true
                          ? [...marcados, i]
                          : marcados.filter((x) => x !== i),
                    })
                  }
                />
                {i}
              </label>
            ))}
            {!opcoes.length && (
              <p className="text-muted-foreground text-sm">
                Nenhum número livre. Cadastre o número em Números de WhatsApp
                primeiro.
              </p>
            )}
          </div>
        </div>
      )}
      {!weap && (
        <div className="grid gap-2 border-t pt-4">
          <Label>Roteiro do agente</Label>
          <RoteiroCampos
            empresa={d.nome}
            valor={d}
            onChange={(r) => setD({ ...d, ...r })}
          />
        </div>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onFechar}>
          Cancelar
        </Button>
        <Button
          type="submit"
          disabled={salvar.isPending || d.nome.trim().length < 2}
        >
          {salvar.isPending ? "Salvando…" : "Salvar"}
        </Button>
      </DialogFooter>
    </form>
  )
}

/** Contas do Clientto: cada cliente, os números dele e se está ligado. Só o administrador da WEAP. */
export function Contas() {
  const { data: contas, isLoading } = useContas(true)
  const [editando, setEditando] = useState<{
    conta: ContaPublica | null
  } | null>(null)

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold tracking-tight">Contas</h2>
          <p className="text-muted-foreground">
            Cada cliente vê só os números, leads e conversas da conta dele
          </p>
        </div>
        <Button onClick={() => setEditando({ conta: null })}>
          <Plus /> Nova conta
        </Button>
      </div>
      {isLoading ? null : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Conta</TableHead>
                <TableHead>Números</TableHead>
                <TableHead>Usuários</TableHead>
                <TableHead>Créditos no mês</TableHead>
                <TableHead>Situação</TableHead>
                <TableHead className="w-12" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {(contas ?? []).map((c) => (
                <TableRow key={c.id}>
                  <TableCell className="font-medium">{c.nome}</TableCell>
                  <TableCell>
                    {c.id === CONTA_WEAP ? (
                      <span className="text-muted-foreground">
                        todos os outros
                      </span>
                    ) : c.numeros.length ? (
                      c.numeros.join(", ")
                    ) : (
                      <span className="text-muted-foreground">nenhum</span>
                    )}
                  </TableCell>
                  <TableCell>{c.usuarios}</TableCell>
                  <TableCell>
                    {c.leads_mes ? (
                      `${(c.usados_mes ?? 0).toLocaleString("pt-BR")} de ${c.leads_mes.toLocaleString("pt-BR")}`
                    ) : (
                      <span className="text-muted-foreground">sem limite</span>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge variant={c.ativo ? "default" : "secondary"}>
                      {c.ativo ? "Ligada" : "Desligada"}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Editar ${c.nome}`}
                      onClick={() => setEditando({ conta: c })}
                    >
                      <Pencil />
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <Dialog
        open={editando !== null}
        onOpenChange={(v) => !v && setEditando(null)}
      >
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>
              {editando?.conta ? "Editar conta" : "Nova conta"}
            </DialogTitle>
            <DialogDescription>
              Depois de criar a conta, cadastre o administrador do cliente em
              Usuários, escolhendo esta conta.
            </DialogDescription>
          </DialogHeader>
          {editando && (
            <Formulario
              key={editando.conta?.id ?? "nova"}
              conta={editando.conta}
              onFechar={() => setEditando(null)}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
