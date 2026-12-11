import {
  Building2,
  CalendarClock,
  CreditCard,
  Kanban,
  LayoutDashboard,
  Megaphone,
  MessagesSquare,
  Search,
  Users,
} from "lucide-react"

import { SidebarAppearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
} from "@/components/ui/sidebar"
import useAuth from "@/hooks/useAuth"
import { CONTA_WEAP, useMinhaConta } from "@/hooks/useContas"
import { type Item, Main } from "./Main"
import { User } from "./User"

const baseItems: Item[] = [
  { icon: LayoutDashboard, title: "Painel", path: "/" },
  { icon: MessagesSquare, title: "Conversas", path: "/conversas" },
  { icon: CalendarClock, title: "Agenda", path: "/agenda" },
  { icon: Kanban, title: "Funil", path: "/funil" },
  { icon: Search, title: "Busca de leads", path: "/busca" },
  { icon: Megaphone, title: "Campanhas", path: "/campanhas" },
  { icon: Building2, title: "Clientes atuais", path: "/clientes" },
]

export function AppSidebar() {
  const { user: currentUser } = useAuth()

  // "Clientes atuais" são os clientes da WEAP: só aparece para o administrador da conta dela
  // (gestor e vendedor não veem)
  const veClientes =
    (currentUser?.conta_id ?? CONTA_WEAP) === CONTA_WEAP &&
    (currentUser?.is_superuser || currentUser?.perfil === "admin")
  const { data: conta } = useMinhaConta()
  // o plano da conta decide o que aparece (Lista não tem funil nem campanhas)
  const recursos = new Set(conta?.recursos ?? ["funil", "campanhas"])
  const daConta = baseItems.filter(
    (i) =>
      (veClientes || i.path !== "/clientes") &&
      (i.path !== "/funil" || recursos.has("funil")) &&
      (i.path !== "/campanhas" || recursos.has("campanhas")),
  )
  const clienteAdmin =
    !!currentUser?.is_superuser &&
    (currentUser.conta_id ?? CONTA_WEAP) !== CONTA_WEAP
  const items = [
    ...daConta,
    ...(clienteAdmin
      ? [{ icon: CreditCard, title: "Assinatura", path: "/assinatura" }]
      : []),
    ...(currentUser?.is_superuser
      ? [{ icon: Users, title: "Admin", path: "/admin" }]
      : []),
  ]

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="px-4 py-6 group-data-[collapsible=icon]:px-0 group-data-[collapsible=icon]:items-center">
        <div className="text-sidebar-accent-foreground">
          <Logo variant="responsive" />
        </div>
      </SidebarHeader>
      <SidebarContent>
        <Main items={items} />
      </SidebarContent>
      <SidebarFooter>
        <SidebarAppearance />
        <User user={currentUser} />
      </SidebarFooter>
    </Sidebar>
  )
}

export default AppSidebar
