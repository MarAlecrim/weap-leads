import { useQuery } from "@tanstack/react-query"
import {
  type Control,
  type FieldValues,
  type Path,
  useWatch,
} from "react-hook-form"

import { LeadsService, type Numero, UsersService } from "@/client"
import { Checkbox } from "@/components/ui/checkbox"
import {
  FormControl,
  FormField,
  FormItem,
  FormLabel,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import useAuth from "@/hooks/useAuth"
import { CONTA_WEAP, eAdminWeap, useContas } from "@/hooks/useContas"

export const PERFIS = [
  { id: "admin", nome: "Administrador", desc: "vê e configura tudo" },
  {
    id: "gestor",
    nome: "Gestor",
    desc: "vê os seus leads e os da equipe dele",
  },
  { id: "vendedor", nome: "Vendedor", desc: "vê só os leads dos seus números" },
]

export const nomeDoPerfil = (id: string | undefined) =>
  PERFIS.find((p) => p.id === id)?.nome ?? "Vendedor"

const selectCls =
  "h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:bg-input/30"

/** Últimos 4 dígitos do número (ou do nome da instância, se o número não estiver cadastrado). */
const final4 = (s: string) => s.replace(/\D/g, "").slice(-4) || s

const rotulo = (n: Numero) => {
  const fim = final4(n.numero || n.instancia)
  return n.responsavel ? `${fim} · ${n.responsavel}` : fim
}

/** Perfil (admin, gestor, vendedor) e os números de WhatsApp do usuário, no cadastro do Admin. */
export function PerfilCampos<T extends FieldValues>({
  control,
}: {
  control: Control<T>
}) {
  // os números cadastrados hoje em Admin > Números (sdr_instancias), não os que só aparecem no funil
  const { data } = useQuery({
    queryKey: ["numeros"],
    queryFn: () => LeadsService.numeros(),
    staleTime: 60_000,
  })
  const numeros = (data ?? []).map((n) => ({
    id: n.instancia,
    nome: rotulo(n),
  }))
  const { user: eu } = useAuth()
  const weap = eAdminWeap(eu)
  const { data: contas } = useContas(weap)
  const contaEscolhida = useWatch({ control, name: "conta_id" as Path<T> }) as
    | number
    | undefined
  // os números listados são os da conta de quem está cadastrando
  const outraConta =
    contaEscolhida !== undefined &&
    contaEscolhida !== (eu?.conta_id ?? CONTA_WEAP)
  const perfil = useWatch({ control, name: "perfil" as Path<T> }) as
    | string
    | undefined
  // gestores da conta, para dizer quem gerencia o vendedor
  const { data: usuarios } = useQuery({
    queryKey: ["users"],
    queryFn: () => UsersService.readUsers({ skip: 0, limit: 100 }),
    staleTime: 60_000,
  })
  const conta = contaEscolhida ?? eu?.conta_id ?? CONTA_WEAP
  const gestores = (usuarios?.data ?? []).filter(
    (x) => x.perfil === "gestor" && (x.conta_id ?? CONTA_WEAP) === conta,
  )

  return (
    <>
      {weap && (
        <FormField
          control={control}
          name={"conta_id" as Path<T>}
          render={({ field }) => (
            <FormItem>
              <FormLabel>Conta</FormLabel>
              <FormControl>
                <select
                  className={selectCls}
                  value={field.value ?? CONTA_WEAP}
                  onChange={(e) => field.onChange(Number(e.target.value))}
                >
                  {(contas ?? [{ id: CONTA_WEAP, nome: "WEAP" }]).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.nome}
                    </option>
                  ))}
                </select>
              </FormControl>
            </FormItem>
          )}
        />
      )}
      <FormField
        control={control}
        name={"perfil" as Path<T>}
        render={({ field }) => (
          <FormItem>
            <FormLabel>Perfil</FormLabel>
            <FormControl>
              <select
                className={selectCls}
                value={field.value ?? "vendedor"}
                onChange={(e) => field.onChange(e.target.value)}
              >
                {PERFIS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.nome}: {p.desc}
                  </option>
                ))}
              </select>
            </FormControl>
          </FormItem>
        )}
      />
      {(perfil ?? "vendedor") === "vendedor" && (
        <FormField
          control={control}
          name={"gestor_id" as Path<T>}
          render={({ field }) => (
            <FormItem>
              <FormLabel>Gestor</FormLabel>
              <FormControl>
                <select
                  className={selectCls}
                  value={field.value ?? ""}
                  onChange={(e) => field.onChange(e.target.value || null)}
                >
                  <option value="">Nenhum</option>
                  {gestores.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.full_name || g.email}
                    </option>
                  ))}
                </select>
              </FormControl>
              <p className="text-muted-foreground text-xs">
                O gestor vê os leads e os números deste vendedor. O vendedor não
                vê os outros vendedores.
              </p>
            </FormItem>
          )}
        />
      )}
      <FormField
        control={control}
        name={"celular_aviso" as Path<T>}
        render={({ field }) => (
          <FormItem>
            <FormLabel>Celular para avisos (WhatsApp)</FormLabel>
            <FormControl>
              <Input
                placeholder="ex.: 41 99999-9999"
                value={field.value ?? ""}
                onChange={(e) => field.onChange(e.target.value)}
              />
            </FormControl>
            <p className="text-muted-foreground text-xs">
              Recebe os lembretes de follow-up e o resumo das 8h. Vazio: vai
              para o celular de aviso do número.
            </p>
          </FormItem>
        )}
      />
      {weap && (
        <FormField
          control={control}
          name={"exporta_tudo" as Path<T>}
          render={({ field }) => (
            <FormItem>
              <label
                className="flex items-center gap-2 text-sm font-medium"
                htmlFor="exporta-tudo"
              >
                <Checkbox
                  id="exporta-tudo"
                  checked={field.value === true}
                  onCheckedChange={(v) => field.onChange(v === true)}
                />
                Pode baixar a planilha da busca inteira
              </label>
              <p className="text-muted-foreground text-xs">
                Sem o limite de 3.000 e também com as empresas sem celular. Só o
                administrador da WEAP vê esta opção.
              </p>
            </FormItem>
          )}
        />
      )}
      {outraConta ? (
        <p className="text-muted-foreground text-xs">
          Os números de WhatsApp deste usuário são escolhidos pelo administrador
          da conta dele.
        </p>
      ) : (
        <FormField
          control={control}
          name={"numeros" as Path<T>}
          render={({ field }) => {
            const marcados: string[] = field.value ?? []
            // número já excluído que ainda está marcado: aparece para poder desmarcar
            const ids = new Set(numeros.map((n) => n.id))
            const lista = [
              ...numeros,
              ...marcados
                .filter((i) => !ids.has(i))
                .map((i) => ({ id: i, nome: `${final4(i)} (excluído)` })),
            ]
            return (
              <FormItem>
                <FormLabel>Números de WhatsApp</FormLabel>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {lista.map((n) => (
                    <label
                      key={n.id}
                      className="flex items-center gap-2 text-sm"
                      title={n.id}
                      htmlFor={`numero-${n.id}`}
                    >
                      <Checkbox
                        id={`numero-${n.id}`}
                        checked={marcados.includes(n.id)}
                        onCheckedChange={(v) =>
                          field.onChange(
                            v
                              ? [...marcados, n.id]
                              : marcados.filter((x) => x !== n.id),
                          )
                        }
                      />
                      {n.nome}
                    </label>
                  ))}
                  {!lista.length && (
                    <p className="text-muted-foreground text-sm">
                      Nenhum número encontrado no banco do agente.
                    </p>
                  )}
                </div>
                <p className="text-muted-foreground text-xs">
                  Os leads destes números ficam com esta pessoa. O vendedor vê
                  só eles e os que forem passados para ele.
                </p>
              </FormItem>
            )
          }}
        />
      )}
    </>
  )
}
