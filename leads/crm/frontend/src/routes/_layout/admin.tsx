import { useSuspenseQuery } from "@tanstack/react-query"
import { createFileRoute, redirect, useNavigate } from "@tanstack/react-router"
import { Suspense } from "react"

import { type UserPublic, UsersService } from "@/client"
import AddUser from "@/components/Admin/AddUser"
import { Cobranca } from "@/components/Admin/Cobranca"
import { Contas } from "@/components/Admin/Contas"
import { columns, type UserTableData } from "@/components/Admin/columns"
import { Descadastro } from "@/components/Admin/Descadastro"
import { Nichos } from "@/components/Admin/Nichos"
import { Numeros } from "@/components/Admin/Numeros"
import { MeuRoteiro } from "@/components/Admin/Roteiro"
import { Whatsapp } from "@/components/Admin/Whatsapp"
import { DataTable } from "@/components/Common/DataTable"
import PendingUsers from "@/components/Pending/PendingUsers"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import useAuth from "@/hooks/useAuth"
import { eAdminWeap, useContas } from "@/hooks/useContas"
import { tituloAba } from "@/lib/marca"

function getUsersQueryOptions() {
  return {
    queryFn: () => UsersService.readUsers({ skip: 0, limit: 100 }),
    queryKey: ["users"],
  }
}

type Busca = { aba?: string }

export const Route = createFileRoute("/_layout/admin")({
  component: Admin,
  validateSearch: (s: Record<string, unknown>): Busca => ({
    aba: typeof s.aba === "string" ? s.aba : undefined,
  }),
  beforeLoad: async () => {
    const user = await UsersService.readUserMe()
    if (!user.is_superuser) {
      throw redirect({
        to: "/",
      })
    }
  },
  head: () => ({
    meta: [
      {
        title: tituloAba("Admin"),
      },
    ],
  }),
})

function UsersTableContent() {
  const { user: currentUser } = useAuth()
  const { data: users } = useSuspenseQuery(getUsersQueryOptions())
  const { data: contas } = useContas(eAdminWeap(currentUser))
  const nomeDaConta = new Map((contas ?? []).map((c) => [c.id, c.nome]))

  const tableData: UserTableData[] = users.data.map((user: UserPublic) => ({
    ...user,
    isCurrentUser: currentUser?.id === user.id,
    conta_nome:
      contas && contas.length > 1
        ? nomeDaConta.get(user.conta_id ?? 1)
        : undefined,
  }))

  return <DataTable columns={columns} data={tableData} />
}

function UsersTable() {
  return (
    <Suspense fallback={<PendingUsers />}>
      <UsersTableContent />
    </Suspense>
  )
}

function Usuarios() {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold tracking-tight">Usuários</h2>
          <p className="text-muted-foreground">
            Quem entra no CRM, com qual perfil e em qual conta.
          </p>
        </div>
        <AddUser />
      </div>
      <UsersTable />
    </div>
  )
}

// cada parte do Admin numa aba; a aba fica no endereço (?aba=numeros) para dar para voltar nela
const ABAS_WEAP = [
  { valor: "usuarios", titulo: "Usuários", Componente: Usuarios },
  { valor: "contas", titulo: "Contas", Componente: Contas },
  { valor: "cobranca", titulo: "Cobrança", Componente: Cobranca },
  { valor: "numeros", titulo: "Números de WhatsApp", Componente: Numeros },
  { valor: "nichos", titulo: "Nichos da busca", Componente: Nichos },
  { valor: "descadastro", titulo: "Descadastro", Componente: Descadastro },
]
const ABAS_CLIENTE = [
  { valor: "usuarios", titulo: "Usuários", Componente: Usuarios },
  { valor: "whatsapp", titulo: "WhatsApp", Componente: Whatsapp },
  { valor: "roteiro", titulo: "Roteiro do agente", Componente: MeuRoteiro },
]

function Admin() {
  const { user } = useAuth()
  const { aba } = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })
  const abas = eAdminWeap(user) ? ABAS_WEAP : ABAS_CLIENTE
  // a WEAP conecta o WhatsApp dentro de "Números de WhatsApp" (link antigo ?aba=whatsapp vai para lá)
  const pedida = aba === "whatsapp" && eAdminWeap(user) ? "numeros" : aba
  const atual = abas.some((a) => a.valor === pedida) ? pedida : abas[0].valor
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Admin</h1>
        <p className="text-muted-foreground">
          Usuários, contas, números e configurações do CRM.
        </p>
      </div>
      <Tabs
        value={atual}
        onValueChange={(v) => navigate({ search: { aba: v }, replace: true })}
      >
        <TabsList className="h-auto flex-wrap">
          {abas.map((a) => (
            <TabsTrigger key={a.valor} value={a.valor}>
              {a.titulo}
            </TabsTrigger>
          ))}
        </TabsList>
        {abas.map((a) => (
          <TabsContent key={a.valor} value={a.valor} className="pt-4">
            <a.Componente />
          </TabsContent>
        ))}
      </Tabs>
    </div>
  )
}
