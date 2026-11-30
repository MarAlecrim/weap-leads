import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Plus, Trash2 } from "lucide-react"
import { useState } from "react"

import { LeadsService } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import useCustomToast from "@/hooks/useCustomToast"

function fone(v: string) {
  const d = v.replace(/\D/g, "").replace(/^55/, "")
  if (d.length < 10) return v
  return `(${d.slice(0, 2)}) ${d.slice(2, -4)}-${d.slice(-4)}`
}

function detalhe(e: unknown, padrao: string) {
  const d = (e as { body?: { detail?: unknown } })?.body?.detail
  return typeof d === "string" ? d : padrao
}

/** Lista única de descadastro: quem pediu para parar não recebe mensagem de nenhuma conta. */
export function Descadastro() {
  const [busca, setBusca] = useState("")
  const [telefone, setTelefone] = useState("")
  const [motivo, setMotivo] = useState("")
  const qc = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const { data, error } = useQuery({
    queryKey: ["descadastro", busca],
    queryFn: () => LeadsService.listaDeDescadastro({ busca }),
  })
  const incluir = useMutation({
    mutationFn: () =>
      LeadsService.descadastrar({ requestBody: { telefone, motivo } }),
    onSuccess: () => {
      showSuccessToast(
        "Telefone incluído. Nenhuma conta vai mandar mensagem para ele.",
      )
      setTelefone("")
      setMotivo("")
      qc.invalidateQueries({ queryKey: ["descadastro"] })
    },
    onError: (e) => showErrorToast(detalhe(e, "Não foi possível incluir.")),
  })
  const tirar = useMutation({
    mutationFn: (chave: string) => LeadsService.tirarDoDescadastro({ chave }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["descadastro"] }),
    onError: (e) => showErrorToast(detalhe(e, "Não foi possível tirar.")),
  })

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="text-xl font-bold tracking-tight">Descadastro</h2>
        <p className="text-muted-foreground">
          Quem pediu para não receber mensagem. Vale para todas as contas: o
          telefone some da busca e não entra mais na fila do disparo. Quem pede
          na conversa entra sozinho.
        </p>
      </div>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          incluir.mutate()
        }}
      >
        <Input
          className="w-44"
          placeholder="41 99999-0000"
          inputMode="tel"
          value={telefone}
          onChange={(e) => setTelefone(e.target.value)}
          aria-label="Telefone"
        />
        <Input
          className="w-64"
          placeholder="Motivo (ex.: pediu por e-mail)"
          value={motivo}
          onChange={(e) => setMotivo(e.target.value)}
          aria-label="Motivo"
        />
        <Button type="submit" disabled={!telefone || incluir.isPending}>
          <Plus /> Incluir
        </Button>
      </form>
      <Input
        className="max-w-xs"
        placeholder="Procurar telefone"
        value={busca}
        onChange={(e) => setBusca(e.target.value)}
        aria-label="Procurar telefone"
      />
      {error ? (
        <p className="text-sm text-muted-foreground">
          {detalhe(error, "Não consegui ler a lista.")}
        </p>
      ) : !data?.length ? (
        <p className="text-sm text-muted-foreground">Ninguém na lista.</p>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Telefone</TableHead>
                <TableHead>Motivo</TableHead>
                <TableHead>Origem</TableHead>
                <TableHead>Quando</TableHead>
                <TableHead className="w-12" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((d) => (
                <TableRow key={d.chave}>
                  <TableCell className="font-medium">
                    {fone(d.telefone)}
                  </TableCell>
                  <TableCell className="whitespace-normal">
                    {d.motivo}
                  </TableCell>
                  <TableCell>
                    {d.origem === "agente"
                      ? "Pediu na conversa"
                      : `Incluído por ${d.criado_por || "alguém"}`}
                  </TableCell>
                  <TableCell>
                    {new Date(d.criado_em).toLocaleDateString("pt-BR")}
                  </TableCell>
                  <TableCell>
                    {d.origem === "manual" && (
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Tirar ${d.telefone} da lista`}
                        title="Tirar da lista (só para engano)"
                        onClick={() => tirar.mutate(d.chave)}
                      >
                        <Trash2 />
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}
