import { Appearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import { eMarcaWeap } from "@/lib/marca"
import { Footer } from "./Footer"

interface AuthLayoutProps {
  children: React.ReactNode
}

export function AuthLayout({ children }: AuthLayoutProps) {
  return (
    <div className="grid min-h-svh lg:grid-cols-2">
      <div className="bg-muted dark:bg-card relative hidden lg:flex lg:flex-col lg:items-center lg:justify-center lg:gap-4">
        <Logo variant="full" className="h-16" asLink={false} />
        {!eMarcaWeap && (
          <p className="text-lg font-medium text-muted-foreground">
            Do CNPJ ao cliente.
          </p>
        )}
      </div>
      <div className="flex flex-col gap-4 p-6 md:p-10">
        <div className="flex justify-end">
          <Appearance />
        </div>
        <div className="flex flex-1 items-center justify-center">
          <div className="w-full max-w-xs">{children}</div>
        </div>
        <Footer />
      </div>
    </div>
  )
}
