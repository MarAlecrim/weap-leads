import { createFileRoute } from "@tanstack/react-router"

import { ContasService } from "@/client"
import { PaginaLegal } from "@/components/Common/PaginaLegal"

export const Route = createFileRoute("/privacidade")({
  component: () => (
    <PaginaLegal
      chave="privacidade"
      ler={() => ContasService.lerPrivacidade()}
    />
  ),
  head: () => ({ meta: [{ title: "Política de Privacidade" }] }),
})
