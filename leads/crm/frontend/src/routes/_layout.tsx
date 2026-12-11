import {
  createFileRoute,
  Link,
  Outlet,
  redirect,
  useRouterState,
} from "@tanstack/react-router"

import { Footer } from "@/components/Common/Footer"
import { AceitarTermos } from "@/components/Common/Termos"
import AppSidebar from "@/components/Sidebar/AppSidebar"
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import useAuth, { isLoggedIn } from "@/hooks/useAuth"
import { CONTA_WEAP, useMinhaConta } from "@/hooks/useContas"
import { data } from "@/lib/assinatura"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: async () => {
    if (!isLoggedIn()) {
      throw redirect({
        to: "/login",
      })
    }
  },
})

// situações em que a conta só abre a aba Assinatura (o servidor também trava)
const SO_ASSINATURA = ["teste_encerrado", "aguardando", "suspensa", "cancelada"]

/** Faixa no topo: teste grátis, fatura atrasada, conta travada. */
function FaixaAssinatura() {
  const { data: conta } = useMinhaConta()
  const { user } = useAuth()
  if (!conta || conta.id === CONTA_WEAP) return null
  const admin = !!user?.is_superuser
  const link = admin ? (
    <Link to="/assinatura" className="font-semibold underline">
      Ver assinatura
    </Link>
  ) : (
    " Fale com o administrador da conta."
  )
  const msg: Record<string, string> = {
    teste: `Teste grátis até ${data(conta.teste_ate)}: 50 leads e o disparo fica travado até assinar.`,
    teste_encerrado: "Seu teste grátis terminou.",
    aguardando: "Assinatura criada: o plano libera quando o pagamento entrar.",
    atrasada: "A fatura do Clientto venceu.",
    restrita: "Fatura em atraso: exportação e disparo travados.",
    suspensa: "Conta suspensa por falta de pagamento.",
    cancelada: "Assinatura cancelada.",
  }
  const texto = msg[conta.situacao ?? ""]
  if (!texto) return null
  const forte = conta.situacao !== "teste"
  return (
    <div
      className={`border-b px-4 py-2 text-sm ${forte ? "bg-amber-50 text-amber-900" : "bg-sky-50 text-sky-900"}`}
    >
      {texto} {link}
    </div>
  )
}

function Layout() {
  const { data: conta } = useMinhaConta()
  const caminho = useRouterState({ select: (s) => s.location.pathname })
  const travada =
    !!conta &&
    conta.id !== CONTA_WEAP &&
    SO_ASSINATURA.includes(conta.situacao ?? "") &&
    caminho !== "/assinatura" &&
    !caminho.startsWith("/settings")
  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-10 flex h-16 shrink-0 items-center gap-2 border-b px-4">
          <SidebarTrigger className="-ml-1 text-muted-foreground" />
        </header>
        <FaixaAssinatura />
        <main className="min-w-0 flex-1 p-4 md:p-8">
          <div className="mx-auto max-w-7xl">
            {conta?.termos_pendente ? (
              <AceitarTermos />
            ) : travada ? (
              <div className="flex flex-col items-start gap-3">
                <h1 className="text-2xl font-bold">Assinatura pendente</h1>
                <p className="text-muted-foreground">
                  Para continuar usando o Clientto, regularize a assinatura.
                  Seus dados estão guardados.
                </p>
                <Link to="/assinatura" className="font-semibold underline">
                  Abrir Assinatura
                </Link>
              </div>
            ) : (
              <Outlet />
            )}
          </div>
        </main>
        <Footer />
      </SidebarInset>
    </SidebarProvider>
  )
}

export default Layout
