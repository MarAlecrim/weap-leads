import { useMutation } from "@tanstack/react-query"
import {
  createFileRoute,
  Link as RouterLink,
  redirect,
  useNavigate,
} from "@tanstack/react-router"
import { useState } from "react"

import { AssinaturaService } from "@/client"
import { AuthLayout } from "@/components/Common/AuthLayout"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { PasswordInput } from "@/components/ui/password-input"
import { isLoggedIn } from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"
import { tituloAba } from "@/lib/marca"
import { handleError } from "@/utils"

type Busca = { plano?: string; periodo?: string }

export const Route = createFileRoute("/cadastro")({
  component: Cadastro,
  // o site manda ?plano=lista|prospeccao|completo|teste&ciclo=mensal|anual
  validateSearch: (s: Record<string, unknown>): Busca => {
    const periodo = s.periodo ?? s.ciclo
    return {
      plano:
        typeof s.plano === "string" && s.plano !== "teste"
          ? s.plano
          : undefined,
      periodo: typeof periodo === "string" ? periodo : undefined,
    }
  },
  beforeLoad: async ({ search }) => {
    if (isLoggedIn()) {
      throw redirect({ to: search.plano ? "/assinatura" : "/", search })
    }
  },
  head: () => ({ meta: [{ title: tituloAba("Teste grátis") }] }),
})

const mascaraCnpj = (v: string) => {
  const d = v.replace(/\D/g, "").slice(0, 14)
  return d
    .replace(/^(\d{2})(\d)/, "$1.$2")
    .replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3")
    .replace(/\.(\d{3})(\d)/, ".$1/$2")
    .replace(/(\d{4})(\d)/, "$1-$2")
}

function Cadastro() {
  const busca = Route.useSearch()
  const navigate = useNavigate()
  const { showErrorToast } = useCustomToast()
  const [d, setD] = useState({
    nome: "",
    empresa: "",
    cnpj: "",
    email: "",
    celular: "",
    senha: "",
  })
  const [aceite, setAceite] = useState(false)
  const set = (k: keyof typeof d, v: string) => setD({ ...d, [k]: v })

  const cria = useMutation({
    mutationFn: () =>
      AssinaturaService.cadastro({
        requestBody: { ...d, aceite, captcha: "" },
      }),
    onSuccess: (r) => {
      localStorage.setItem("access_token", r.access_token)
      navigate({ to: busca.plano ? "/assinatura" : "/", search: busca })
    },
    onError: handleError.bind(showErrorToast),
  })

  const pronto =
    d.nome.trim().length > 1 &&
    d.empresa.trim().length > 1 &&
    d.cnpj.replace(/\D/g, "").length === 14 &&
    d.email.includes("@") &&
    d.celular.replace(/\D/g, "").length >= 10 &&
    d.senha.length >= 8 &&
    aceite

  return (
    <AuthLayout>
      <form
        className="flex flex-col gap-6"
        onSubmit={(e) => {
          e.preventDefault()
          if (pronto && !cria.isPending) cria.mutate()
        }}
      >
        <div className="flex flex-col items-center gap-2 text-center">
          <h1 className="text-2xl font-bold">Teste o Clientto por 7 dias</h1>
          <p className="text-sm text-muted-foreground">
            50 leads grátis, sem cartão. Depois, assine o plano que fizer
            sentido.
          </p>
        </div>
        <div className="grid gap-4">
          <div className="grid gap-1.5">
            <Label htmlFor="c-nome">Seu nome</Label>
            <Input
              id="c-nome"
              value={d.nome}
              onChange={(e) => set("nome", e.target.value)}
              autoComplete="name"
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="c-empresa">Empresa</Label>
            <Input
              id="c-empresa"
              value={d.empresa}
              onChange={(e) => set("empresa", e.target.value)}
              autoComplete="organization"
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="c-cnpj">CNPJ</Label>
            <Input
              id="c-cnpj"
              inputMode="numeric"
              value={d.cnpj}
              placeholder="00.000.000/0000-00"
              onChange={(e) => set("cnpj", mascaraCnpj(e.target.value))}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="c-email">E-mail</Label>
            <Input
              id="c-email"
              type="email"
              value={d.email}
              onChange={(e) => set("email", e.target.value)}
              autoComplete="email"
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="c-celular">Celular (WhatsApp)</Label>
            <Input
              id="c-celular"
              inputMode="tel"
              value={d.celular}
              placeholder="(41) 99999-9999"
              onChange={(e) => set("celular", e.target.value)}
              autoComplete="tel"
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="c-senha">Senha (mínimo 8 caracteres)</Label>
            <PasswordInput
              id="c-senha"
              value={d.senha}
              onChange={(e) => set("senha", e.target.value)}
              autoComplete="new-password"
            />
          </div>
          <div className="flex items-start gap-2 text-sm">
            <Checkbox
              id="c-aceite"
              checked={aceite}
              onCheckedChange={(v) => setAceite(v === true)}
            />
            <Label htmlFor="c-aceite" className="font-normal leading-snug">
              <span>
                Li e aceito os{" "}
                <a
                  className="underline"
                  href="/termos"
                  target="_blank"
                  rel="noopener"
                >
                  termos de uso
                </a>{" "}
                e a{" "}
                <a
                  className="underline"
                  href="/privacidade"
                  target="_blank"
                  rel="noopener"
                >
                  política de privacidade
                </a>
                .
              </span>
            </Label>
          </div>
          <LoadingButton
            type="submit"
            loading={cria.isPending}
            disabled={!pronto}
          >
            Começar o teste grátis
          </LoadingButton>
          <p className="text-center text-sm text-muted-foreground">
            Já tem conta?{" "}
            <RouterLink to="/login" className="underline">
              Entrar
            </RouterLink>
          </p>
        </div>
      </form>
    </AuthLayout>
  )
}
