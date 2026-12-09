import { useQuery } from "@tanstack/react-query"
import {
  type Control,
  type FieldValues,
  type Path,
  useWatch,
} from "react-hook-form"

import { FunilService } from "@/client"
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
  { id: "gestor", nome: "Gestor", desc: "vê todos os leads e conversas" },
  { id: "vendedor", nome: "Vendedor", desc: "vê só os leads dos seus números" },
]

export const nomeDoPerfil = (id: string | undefined) =>
  PERFIS.find((p) => p.id === id)?.nome ?? "Vendedor"

const selectCls =
  "h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring dark:bg-input/30"

/** Perfil (admin, gestor, vendedor) e os números de WhatsApp do usuário, no cadastro do Admin. */
export function PerfilCampos<T extends FieldValues>({
  control,
}: {
  control: Control<T>
}) {
  const { data } = useQuery({
    queryKey: ["funil-opcoes"],
    queryFn: () => FunilService.opcoes(),
    staleTime: 60_000,
  })
  const numeros = data?.numeros ?? []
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
            return (
              <FormItem>
                <FormLabel>Números de WhatsApp</FormLabel>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {numeros.map((n) => (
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
                  {!numeros.length && (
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
