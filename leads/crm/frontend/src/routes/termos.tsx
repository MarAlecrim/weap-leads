import { createFileRoute } from "@tanstack/react-router"

import { ContasService } from "@/client"
import { PaginaLegal } from "@/components/Common/PaginaLegal"

export const Route = createFileRoute("/termos")({
  component: () => (
    <PaginaLegal chave="termos" ler={() => ContasService.lerTermos()} />
  ),
  head: () => ({ meta: [{ title: "Termos de uso" }] }),
})
