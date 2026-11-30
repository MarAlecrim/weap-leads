import { useQuery } from "@tanstack/react-query"

import { ContasService, type UserPublic } from "@/client"

/** Conta 1 = a WEAP, dona do sistema. */
export const CONTA_WEAP = 1

/** Administrador da WEAP: mexe no que é de todas as contas (números, nichos, contas). */
export const eAdminWeap = (u: UserPublic | null | undefined) =>
  !!u?.is_superuser && (u.conta_id ?? CONTA_WEAP) === CONTA_WEAP

/** Todas as contas (só o administrador da WEAP consegue ler). */
export function useContas(ativo: boolean) {
  return useQuery({
    queryKey: ["contas"],
    queryFn: () => ContasService.listar(),
    enabled: ativo,
    staleTime: 60_000,
  })
}

/** Conta de quem está logado: créditos do mês e se falta aceitar os termos. */
export function useMinhaConta() {
  return useQuery({
    queryKey: ["minha-conta"],
    queryFn: () => ContasService.minha(),
    staleTime: 30_000,
  })
}
