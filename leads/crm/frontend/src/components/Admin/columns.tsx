import type { ColumnDef } from "@tanstack/react-table"

import type { UserPublic } from "@/client"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { nomeDoPerfil } from "./PerfilCampos"
import { UserActionsMenu } from "./UserActionsMenu"

export type UserTableData = UserPublic & {
  isCurrentUser: boolean
  // nome da conta (só aparece para o administrador da WEAP, quando há clientes)
  conta_nome?: string
}

export const columns: ColumnDef<UserTableData>[] = [
  {
    accessorKey: "full_name",
    header: "Full Name",
    cell: ({ row }) => {
      const fullName = row.original.full_name
      return (
        <div className="flex items-center gap-2">
          <span
            className={cn("font-medium", !fullName && "text-muted-foreground")}
          >
            {fullName || "N/A"}
          </span>
          {row.original.isCurrentUser && (
            <Badge variant="outline" className="text-xs">
              You
            </Badge>
          )}
        </div>
      )
    },
  },
  {
    accessorKey: "email",
    header: "Email",
    cell: ({ row }) => (
      <div className="flex flex-col">
        <span className="text-muted-foreground">{row.original.email}</span>
        {row.original.conta_nome && (
          <span className="text-xs">{row.original.conta_nome}</span>
        )}
      </div>
    ),
  },
  {
    accessorKey: "perfil",
    header: "Perfil",
    cell: ({ row }) => (
      <div className="flex flex-col gap-1">
        <Badge variant={row.original.is_superuser ? "default" : "secondary"}>
          {nomeDoPerfil(
            row.original.is_superuser ? "admin" : row.original.perfil,
          )}
        </Badge>
        {!!row.original.numeros?.length && (
          <span className="text-muted-foreground text-xs">
            {row.original.numeros.join(", ")}
          </span>
        )}
      </div>
    ),
  },
  {
    accessorKey: "is_active",
    header: "Status",
    cell: ({ row }) => (
      <div className="flex items-center gap-2">
        <span
          className={cn(
            "size-2 rounded-full",
            row.original.is_active ? "bg-green-500" : "bg-gray-400",
          )}
        />
        <span className={row.original.is_active ? "" : "text-muted-foreground"}>
          {row.original.is_active ? "Active" : "Inactive"}
        </span>
      </div>
    ),
  },
  {
    id: "actions",
    header: () => <span className="sr-only">Actions</span>,
    cell: ({ row }) => (
      <div className="flex justify-end">
        <UserActionsMenu user={row.original} />
      </div>
    ),
  },
]
