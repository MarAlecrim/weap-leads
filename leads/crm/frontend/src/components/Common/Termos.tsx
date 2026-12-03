import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { ContasService } from "@/client"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import useAuth from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"

/** Links no texto: [texto](/caminho) vira link que abre em outra aba. */
function ComLinks({ texto }: { texto: string }) {
  const partes = texto.split(/(\[[^\]]+\]\([^)]+\))/g)
  return (
    <>
      {partes.map((p, i) => {
        const m = p.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
        if (!m)
          return p
            .split(/(\*\*[^*]+\*\*)/g)
            .map((q, j) =>
              q.startsWith("**") && q.endsWith("**") ? (
                <strong key={`${i}-${j}`}>{q.slice(2, -2)}</strong>
              ) : (
                q
              ),
            )
        return (
          <a
            key={i}
            href={m[2]}
            target="_blank"
            rel="noreferrer"
            className="underline underline-offset-4"
          >
            {m[1]}
          </a>
        )
      })}
    </>
  )
}

/** Markdown simples dos termos: títulos (#, ##), listas (-), parágrafos, links e negrito. */
export function TextoLegal({ texto }: { texto: string }) {
  const blocos = texto.trim().split(/\n\s*\n/)
  return (
    <div className="grid gap-3 text-sm leading-relaxed">
      {blocos.map((b) => {
        if (b.startsWith("# "))
          return (
            <h1 key={b} className="text-2xl font-bold tracking-tight">
              {b.slice(2)}
            </h1>
          )
        if (b.startsWith("## "))
          return (
            <h2 key={b} className="pt-2 text-base font-semibold">
              {b.slice(3)}
            </h2>
          )
        if (b.startsWith("- "))
          return (
            <ul key={b} className="list-disc space-y-1 pl-5">
              {b.split("\n").map((l) => (
                <li key={l}>
                  <ComLinks texto={l.replace(/^- /, "")} />
                </li>
              ))}
            </ul>
          )
        return (
          <p key={b}>
            <ComLinks texto={b} />
          </p>
        )
      })}
    </div>
  )
}

/** Tela que bloqueia o sistema até o usuário do cliente aceitar a versão atual dos termos. */
export function AceitarTermos() {
  const [li, setLi] = useState(false)
  const { logout } = useAuth()
  const qc = useQueryClient()
  const { showErrorToast } = useCustomToast()
  const { data } = useQuery({
    queryKey: ["termos"],
    queryFn: () => ContasService.lerTermos(),
  })
  const aceitar = useMutation({
    mutationFn: () =>
      ContasService.aceitarTermos({ versao: data?.versao ?? "" }),
    onSuccess: (r) => qc.setQueryData(["minha-conta"], r),
    onError: () => showErrorToast("Não foi possível registrar o aceite."),
  })
  return (
    <div className="mx-auto grid max-w-3xl gap-6">
      <div className="max-h-[60vh] overflow-y-auto rounded-lg border p-5">
        {data ? <TextoLegal texto={data.texto} /> : "Carregando…"}
      </div>
      <div className="flex items-start gap-2">
        <Checkbox
          id="termos-li"
          checked={li}
          onCheckedChange={(v) => setLi(v === true)}
        />
        <Label htmlFor="termos-li" className="font-normal leading-snug">
          Li e aceito os termos de uso em nome da minha empresa.
        </Label>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          disabled={!li || !data || aceitar.isPending}
          onClick={() => aceitar.mutate()}
        >
          Aceitar e continuar
        </Button>
        <Button variant="outline" onClick={logout}>
          Sair
        </Button>
      </div>
      {data && (
        <p className="text-xs text-muted-foreground">Versão {data.versao}</p>
      )}
    </div>
  )
}
