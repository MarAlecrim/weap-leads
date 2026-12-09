import { Link } from "@tanstack/react-router"

import { eMarcaWeap } from "@/lib/marca"
import { cn } from "@/lib/utils"

interface LogoProps {
  variant?: "full" | "icon" | "responsive"
  className?: string
  asLink?: boolean
}

/** Palavra "clientto" (Archivo 800 em curvas, ligadura tt). Cor do texto = currentColor. */
function Palavra({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 -760 3775 790"
      role="img"
      aria-label="Clientto"
      className={cn("h-6 w-auto", className)}
    >
      <path
        fill="currentColor"
        d="M311 12Q224 12 163.0 -18.0Q102 -48 69.5 -109.5Q37 -171 37 -264Q37 -357 70.0 -418.5Q103 -480 164.0 -510.0Q225 -540 311 -540Q367 -540 414.5 -527.0Q462 -514 497.5 -487.0Q533 -460 552.0 -419.0Q571 -378 571 -321H410Q410 -355 398.5 -377.0Q387 -399 365.0 -410.0Q343 -421 310 -421Q272 -421 248.5 -405.0Q225 -389 214.0 -358.0Q203 -327 203 -281V-245Q203 -200 214.0 -169.0Q225 -138 250.0 -122.5Q275 -107 314 -107Q348 -107 370.5 -117.5Q393 -128 405.0 -150.5Q417 -173 417 -207H571Q571 -152 552.0 -110.5Q533 -69 498.0 -42.0Q463 -15 415.0 -1.5Q367 12 311 12Z M662 0V-724H826V0Z M938 -598V-724H1102V-598ZM938 0V-527H1102V0Z M1472 12Q1382 12 1319.0 -17.5Q1256 -47 1222.5 -108.0Q1189 -169 1189 -264Q1189 -357 1222.0 -418.0Q1255 -479 1317.0 -509.0Q1379 -539 1466 -539Q1552 -539 1611.5 -510.0Q1671 -481 1702.0 -421.0Q1733 -361 1733 -266V-231H1355Q1355 -189 1367.0 -160.0Q1379 -131 1404.0 -116.0Q1429 -101 1471 -101Q1496 -101 1515.0 -107.0Q1534 -113 1547.0 -124.5Q1560 -136 1567.0 -152.0Q1574 -168 1574 -188H1733Q1733 -140 1715.5 -102.5Q1698 -65 1664.0 -39.5Q1630 -14 1581.5 -1.0Q1533 12 1472 12ZM1356 -322H1566Q1566 -348 1559.5 -367.5Q1553 -387 1540.5 -400.0Q1528 -413 1510.5 -419.5Q1493 -426 1470 -426Q1434 -426 1410.0 -414.0Q1386 -402 1373.0 -379.0Q1360 -356 1356 -322Z M1821 0V-527H1956L1968 -452H1975Q1995 -479 2021.0 -499.0Q2047 -519 2080.0 -529.0Q2113 -539 2150 -539Q2207 -539 2246.5 -518.0Q2286 -497 2307.0 -455.0Q2328 -413 2328 -348V0H2164V-325Q2164 -347 2158.5 -362.5Q2153 -378 2143.0 -389.0Q2133 -400 2118.0 -405.0Q2103 -410 2084 -410Q2055 -410 2033.0 -396.5Q2011 -383 1998.0 -360.5Q1985 -338 1985 -308V0Z M2436 -527H3122V-408H2436Z M2496 -681H2659V0H2496Z M2899 -681H3062V0H2899Z M3457 12Q3369 12 3306.5 -18.0Q3244 -48 3210.5 -109.5Q3177 -171 3177 -264Q3177 -357 3210.5 -418.0Q3244 -479 3306.5 -509.0Q3369 -539 3457 -539Q3546 -539 3608.5 -509.0Q3671 -479 3704.5 -418.0Q3738 -357 3738 -264Q3738 -171 3704.5 -109.5Q3671 -48 3608.5 -18.0Q3546 12 3457 12ZM3457 -107Q3498 -107 3523.5 -123.0Q3549 -139 3560.5 -169.5Q3572 -200 3572 -245V-282Q3572 -327 3560.5 -358.0Q3549 -389 3523.5 -404.5Q3498 -420 3457 -420Q3417 -420 3391.5 -404.5Q3366 -389 3354.5 -358.0Q3343 -327 3343 -282V-245Q3343 -200 3354.5 -169.5Q3366 -139 3391.5 -123.0Q3417 -107 3457 -107Z"
      />
      <circle cx="2779" cy="-62" r="62" fill="#FF2D78" />
    </svg>
  )
}

/** Símbolo: a ligadura tt com o ponto magenta. */
function Simbolo({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 -723.5 766 766"
      aria-hidden="true"
      className={cn("size-6 shrink-0", className)}
    >
      <path
        fill="currentColor"
        d="M40 -527H726V-408H40Z M100 -681H263V0H100Z M503 -681H666V0H503Z"
      />
      <circle cx="383" cy="-62" r="62" fill="#FF2D78" />
    </svg>
  )
}

/** Logo antigo da Weap, mantido só em leads.weap.com.br. */
function LogoWeap({ variant, className }: Omit<LogoProps, "asLink">) {
  const icone = (
    <span
      className={cn(
        "inline-flex size-7 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground",
        className,
      )}
    >
      W
    </span>
  )
  const nome = (
    <span className="text-lg font-semibold tracking-tight">
      Weap <span className="text-primary">Leads</span>
    </span>
  )
  if (variant === "icon") return icone
  return (
    <span className="flex items-center gap-2">
      {icone}
      {variant === "responsive" ? (
        <span className="group-data-[collapsible=icon]:hidden">{nome}</span>
      ) : (
        nome
      )}
    </span>
  )
}

function LogoClientto({ variant, className }: Omit<LogoProps, "asLink">) {
  if (variant === "icon") return <Simbolo className={className} />
  if (variant === "responsive")
    return (
      <span className="flex items-center">
        <Palavra
          className={cn("h-5 group-data-[collapsible=icon]:hidden", className)}
        />
        <Simbolo className="hidden size-5 group-data-[collapsible=icon]:block" />
      </span>
    )
  return <Palavra className={className} />
}

export function Logo({
  variant = "full",
  className,
  asLink = true,
}: LogoProps) {
  const content = eMarcaWeap ? (
    <LogoWeap variant={variant} className={className} />
  ) : (
    <LogoClientto variant={variant} className={className} />
  )

  if (!asLink) return content
  return <Link to="/">{content}</Link>
}
