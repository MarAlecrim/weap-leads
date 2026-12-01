import { useQuery } from "@tanstack/react-query"

import type { Termos } from "@/client"
import { Appearance } from "@/components/Common/Appearance"
import { Footer } from "@/components/Common/Footer"
import { TextoLegal } from "@/components/Common/Termos"

/** Página pública (sem login) com os termos de uso ou a política de privacidade. */
export function PaginaLegal({
  chave,
  ler,
}: {
  chave: string
  ler: () => Promise<Termos>
}) {
  const { data, isError } = useQuery({ queryKey: [chave], queryFn: ler })
  return (
    <div className="flex min-h-svh flex-col">
      <div className="flex justify-end p-4">
        <Appearance />
      </div>
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 pb-10">
        {data ? (
          <TextoLegal texto={data.texto} />
        ) : isError ? (
          <p className="text-muted-foreground">
            Não consegui carregar o texto.
          </p>
        ) : (
          <p className="text-muted-foreground">Carregando…</p>
        )}
      </main>
      <Footer />
    </div>
  )
}
