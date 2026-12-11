"""Planos do Clientto: o que cada um libera e quanto custa (decisões de 10 e 11/12/2026).

O plano diz o que a conta PODE fazer; os créditos (app/creditos.py) dizem QUANTO ela ainda pode
gastar. A WEAP (conta 1) e as contas antigas sem plano (`plano == ""`) seguem como antes:
`leads_mes` manda no limite e todos os recursos ficam ligados.

Preços em centavos. Mudar preço aqui vale para quem assinar depois: quem já assinou fica com o
valor gravado em `crm_conta.preco_centavos` (a assinatura no Asaas guarda o valor).
"""

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.models import CONTA_WEAP, Conta

FUSO = ZoneInfo("America/Sao_Paulo")

# recursos que um plano pode ligar
FUNIL = "funil"
CAMPANHAS = "campanhas"  # telas de campanha (o teste vê, mas não dispara)
DISPARO = "disparo"  # mandar leads ao disparo pelo WhatsApp e conectar números
AGENTE = "agente"
ROTEIRO_PROPRIO = "roteiro_proprio"
AVISO_QUENTE = "aviso_quente"
NUMEROS_POR_ESTADO = "numeros_por_estado"
TODOS = frozenset(
    {
        FUNIL,
        CAMPANHAS,
        DISPARO,
        AGENTE,
        ROTEIRO_PROPRIO,
        AVISO_QUENTE,
        NUMEROS_POR_ESTADO,
    }
)


@dataclass(frozen=True)
class Plano:
    codigo: str
    nome: str
    mensal_centavos: int
    leads: int  # por ciclo (no teste: no teste inteiro)
    usuarios: int
    numeros: int
    recursos: frozenset[str] = field(default_factory=frozenset)
    vendavel: bool = True

    @property
    def anual_centavos(self) -> int:
        """Anual: paga 10, usa 12."""
        return self.mensal_centavos * 10


PLANOS: dict[str, Plano] = {
    "lista": Plano("lista", "Lista", 597_00, 1_000, 1, 0, frozenset()),
    "prospeccao": Plano(
        "prospeccao",
        "Prospecção",
        1_797_00,
        3_000,
        3,
        1,
        frozenset({FUNIL, CAMPANHAS, DISPARO, AGENTE}),
    ),
    "completo": Plano("completo", "Completo", 4_497_00, 10_000, 10, 3, TODOS),
    # teste grátis: 7 dias, 50 leads, telas do Prospecção, campanha só em rascunho
    "teste": Plano(
        "teste",
        "Teste grátis",
        0,
        50,
        1,
        0,
        frozenset({FUNIL, CAMPANHAS}),
        vendavel=False,
    ),
}
ORDEM = ["lista", "prospeccao", "completo"]

IMPLANTACAO_CENTAVOS = 997_00
NUMERO_EXTRA_CENTAVOS = 147_00
# pacotes avulsos de leads: quantidade -> preço (valem 12 meses a partir da compra)
PACOTES = {100: 97_00, 1_000: 697_00, 10_000: 4_970_00}
VALIDADE_AVULSO_DIAS = 365
TESTE_DIAS = 7

# atraso (dias depois do vencimento): carência, restrita, suspensa, cancelada
DIAS_RESTRITA = 4
DIAS_SUSPENSA = 11
DIAS_CANCELA = 31
# conta cancelada: funil, conversas e usuários apagados depois de 60 dias
DIAS_GUARDA_CANCELADA = 60

# situações em que a conta só abre a aba Assinatura
SO_ASSINATURA = {"teste_encerrado", "aguardando", "suspensa", "cancelada"}
# situações em que a conta não gasta créditos (planilha, disparo, compra de avulso)
SEM_GASTO = SO_ASSINATURA | {"restrita"}


def plano(c: Conta | None) -> Plano | None:
    """Plano da conta, ou None para a WEAP e contas antigas sem plano (sem trava de plano)."""
    if not c or c.id == CONTA_WEAP or not c.plano:
        return None
    return PLANOS.get(c.plano)


def tem(c: Conta | None, recurso: str) -> bool:
    p = plano(c)
    if (
        c
        and p
        and p.codigo != "teste"
        and c.situacao in SEM_GASTO
        and recurso == DISPARO
    ):
        return False
    return p is None or recurso in p.recursos


def exige(c: Conta | None, recurso: str) -> None:
    if not tem(c, recurso):
        p = plano(c)
        if p and p.codigo == "teste":
            msg = "No teste grátis isso fica travado. Assine para liberar."
        elif c and c.situacao in SEM_GASTO:
            msg = "A conta tem fatura em atraso. Pague em Assinatura para liberar."
        else:
            msg = "Seu plano não inclui isso. Veja os planos em Assinatura."
        raise HTTPException(status_code=402, detail=msg)


def max_usuarios(c: Conta | None) -> int | None:
    p = plano(c)
    return p.usuarios if p else None


def max_numeros(c: Conta | None) -> int | None:
    p = plano(c)
    if not p or not c:
        return None
    return p.numeros + (c.numeros_extras if DISPARO in p.recursos else 0)


def leads_do_ciclo(c: Conta | None) -> int:
    """Cota de leads do ciclo; 0 = sem limite (WEAP)."""
    if not c or c.id == CONTA_WEAP:
        return 0
    p = plano(c)
    return p.leads if p else c.leads_mes


def hoje() -> date:
    return datetime.now(FUSO).date()


def mesmo_dia(ano: int, mes: int, dia: int) -> date:
    """O dia `dia` no mês pedido, ou o último dia do mês se ele for mais curto."""
    return date(ano, mes, min(dia, calendar.monthrange(ano, mes)[1]))


def mais_meses(d: date, n: int, dia: int | None = None) -> date:
    m = d.month - 1 + n
    return mesmo_dia(d.year + m // 12, m % 12 + 1, dia or d.day)


def inicio_do_ciclo(c: Conta | None, agora: datetime | None = None) -> date:
    """Começo do ciclo mensal de leads: o último 'aniversário' do 1º pagamento (vale também
    para o anual, que renova a cota todo mês). Sem pagamento ainda: dia 1 do mês; no teste: o
    dia em que o teste começou (a cota do teste vale para o teste inteiro)."""
    d = (agora or datetime.now(FUSO)).astimezone(FUSO).date()
    if c and c.situacao in ("teste", "teste_encerrado") and c.teste_ate:
        return (c.teste_ate.astimezone(FUSO) - timedelta(days=TESTE_DIAS)).date()
    if not c or not c.ciclo_inicio:
        return d.replace(day=1)
    a = c.ciclo_inicio
    if d < a:
        return a
    inicio = mesmo_dia(d.year, d.month, a.day)
    if inicio > d:
        inicio = mais_meses(inicio, -1, a.day)
    return inicio


def fim_do_ciclo(c: Conta | None, agora: datetime | None = None) -> date:
    """Último dia do ciclo mensal atual (o dia antes da renovação)."""
    i = inicio_do_ciclo(c, agora)
    dia = c.ciclo_inicio.day if c and c.ciclo_inicio else i.day
    return mais_meses(i, 1, dia) - timedelta(days=1)


def preco_assinatura(codigo: str, periodicidade: str, extras: int) -> int:
    """Valor de cada fatura da assinatura (plano + números extras), em centavos."""
    p = PLANOS[codigo]
    extra = NUMERO_EXTRA_CENTAVOS * max(extras, 0)
    if periodicidade == "anual":
        return p.anual_centavos + extra * 10
    return p.mensal_centavos + extra


def reais(centavos: int) -> str:
    v = f"{centavos / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {v}"
