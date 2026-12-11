import { eMarcaWeap } from "@/lib/marca"

export function Footer() {
  return (
    <footer className="flex flex-col gap-1 border-t px-6 py-4 text-sm text-muted-foreground sm:flex-row sm:justify-between">
      <p className="text-center sm:text-left">
        {eMarcaWeap ? "Weap Leads" : "Clientto"} · base de empresas ativas da
        Receita Federal, atualizada todo mês
      </p>
      <p className="flex justify-center gap-4">
        <a
          href="/termos"
          target="_blank"
          rel="noreferrer"
          className="hover:underline"
        >
          Termos de uso
        </a>
        <a
          href="/privacidade"
          target="_blank"
          rel="noreferrer"
          className="hover:underline"
        >
          Privacidade
        </a>
      </p>
    </footer>
  )
}
