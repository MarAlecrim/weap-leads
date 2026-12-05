import { Loader2 } from "lucide-react"
import { useEffect, useState } from "react"
import { createPortal } from "react-dom"

type Props = {
  aberto: boolean
  titulo: string
  detalhe?: string
}

/** Aviso grande no meio da tela enquanto algo demorado roda. Cobre a tela
 * inteira: ninguém mexe nos filtros nem clica de novo até terminar. */
export function Aguarde({ aberto, titulo, detalhe }: Props) {
  const [segundos, setSegundos] = useState(0)

  useEffect(() => {
    if (!aberto) return
    setSegundos(0)
    const t = setInterval(() => setSegundos((s) => s + 1), 1000)
    // o teclado também fica preso: tira o foco do botão/campo que estava ativo
    if (document.activeElement instanceof HTMLElement) {
      document.activeElement.blur()
    }
    return () => clearInterval(t)
  }, [aberto])

  useEffect(() => {
    if (!aberto) return
    const trava = (e: KeyboardEvent) => {
      e.preventDefault()
      e.stopPropagation()
    }
    window.addEventListener("keydown", trava, true)
    return () => window.removeEventListener("keydown", trava, true)
  }, [aberto])

  if (!aberto) return null
  return createPortal(
    <div
      role="alertdialog"
      aria-modal="true"
      aria-busy="true"
      aria-live="assertive"
      aria-label={titulo}
      className="fixed inset-0 z-[100] flex cursor-wait items-center justify-center bg-background/70 backdrop-blur-sm"
    >
      <div className="flex min-w-72 flex-col items-center gap-3 rounded-xl border bg-card px-10 py-8 text-center shadow-2xl">
        <Loader2 className="size-10 animate-spin text-primary" />
        <p className="text-xl font-semibold">{titulo}</p>
        {detalhe && <p className="text-sm text-muted-foreground">{detalhe}</p>}
        {segundos >= 4 && (
          <p className="text-sm text-muted-foreground">
            {segundos} segundos… buscas com muitos filtros podem demorar um
            pouco.
          </p>
        )}
      </div>
    </div>,
    document.body,
  )
}
