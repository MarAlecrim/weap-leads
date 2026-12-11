"""Assinatura do Clientto pelo Asaas: teste grátis, assinar, trocar de plano, avulsos, número
extra, cancelar, e o que fazer com cada aviso (webhook) do Asaas.

Regra: o Asaas só diz se o dinheiro entrou. Quem libera, limita e bloqueia é o Clientto, a partir
do que está no banco (crm_conta, crm_cobranca, crm_credito). Ver docs/plano.md e o documento
"Clientto: plano de contratação integrada ao Asaas".

Estados da conta (crm_conta.situacao):
  teste -> (7 dias) teste_encerrado            teste/encerrado/cancelada -> (assinou) aguardando
  aguardando -> (1ª fatura paga) ativa         ativa -> (fatura venceu) atrasada
  atrasada -> (dia 4) restrita -> (dia 11) suspensa -> (dia 31) cancelada
  atrasada/restrita/suspensa -> (pagou) ativa  ativa -> (cancelou) cancelada no fim do ciclo
"""

import logging
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import text
from sqlmodel import Session, col, func, select

from app import asaas, planos
from app.core.config import settings
from app.models import (
    CONTA_WEAP,
    AsaasEvento,
    Cobranca,
    Conta,
    ContaEvento,
    Credito,
    User,
)

log = logging.getLogger(__name__)

PAGO = {"CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH"}
TRAVA = 7_233_501  # advisory lock da rotina (a api tem mais de um processo)
INTERVALO_S = 15 * 60


def agora() -> datetime:
    return datetime.now(timezone.utc)


def registra(
    session: Session, c: Conta, origem: str, texto: str, quem: str = ""
) -> None:
    session.add(
        ContaEvento(conta_id=c.id or 0, origem=origem, quem=quem, texto=texto[:1000])
    )


def trava_disparo(c: Conta) -> None:
    """Conta sem poder gastar (restrita, suspensa, cancelada...) tem os números pausados no
    disparo do n8n; quando volta a ficar em dia, a pausa sai."""
    from app.leads import repo

    try:
        repo.trava_por_assinatura(c.id or 0, c.situacao in planos.SEM_GASTO)
    except Exception:
        log.exception("não consegui pausar/retomar o disparo da conta %s", c.id)


def _ref(c: Conta, tipo: str) -> str:
    return f"conta:{c.id}:{tipo}"


def _conta_da_ref(session: Session, ref: str | None) -> Conta | None:
    partes = (ref or "").split(":")
    if len(partes) >= 2 and partes[0] == "conta" and partes[1].isdigit():
        return session.get(Conta, int(partes[1]))
    return None


def _volta() -> str:
    return settings.CLIENTTO_HOST.rstrip("/") + "/assinatura?pago=1"


# ======================= teste grátis =======================
def so_digitos(v: str) -> str:
    return "".join(ch for ch in v if ch.isdigit())


def comeca_teste(
    session: Session,
    *,
    nome: str,
    empresa: str,
    cnpj: str,
    email: str,
    celular: str,
    senha: str,
) -> tuple[Conta, User]:
    """Cria a conta em teste (7 dias, 50 leads) e o administrador dela."""
    from app import crud
    from app.models import UserCreate

    cnpj = so_digitos(cnpj)
    if len(cnpj) != 14:
        raise HTTPException(status_code=422, detail="CNPJ inválido.")
    cel = so_digitos(celular)
    if session.exec(select(Conta.id).where(Conta.cnpj == cnpj)).first():
        raise HTTPException(
            status_code=409,
            detail="Este CNPJ já tem conta no Clientto. Entre com o seu e-mail ou fale com a gente.",
        )
    if cel and session.exec(select(Conta.id).where(Conta.celular == cel)).first():
        raise HTTPException(
            status_code=409, detail="Este celular já foi usado em outro teste."
        )
    if crud.get_user_by_email(session=session, email=email):
        raise HTTPException(status_code=409, detail="Este e-mail já tem cadastro.")
    c = Conta(
        nome=empresa.strip()[:120],
        plano="teste",
        situacao="teste",
        teste_ate=agora() + timedelta(days=planos.TESTE_DIAS),
        cnpj=cnpj,
        razao_social=empresa.strip()[:200],
        email_cobranca=email,
        celular=cel,
    )
    session.add(c)
    session.commit()
    session.refresh(c)
    u = crud.create_user(
        session=session,
        user_create=UserCreate(
            email=email,
            password=senha,
            full_name=nome.strip()[:255],
            perfil="admin",
            is_superuser=True,
            conta_id=c.id,
            celular_aviso=celular or None,
        ),
    )
    registra(session, c, "cliente", "Começou o teste grátis de 7 dias.", email)
    session.commit()
    return c, u


# ======================= assinar =======================
def _garante_cliente(session: Session, c: Conta) -> str:
    if c.asaas_cliente:
        return c.asaas_cliente
    if not c.cnpj:
        raise HTTPException(
            status_code=422, detail="Informe o CNPJ da empresa nos dados de cobrança."
        )
    c.asaas_cliente = asaas.cria_cliente(
        c.razao_social or c.nome,
        c.cnpj,
        c.email_cobranca,
        c.celular,
        _ref(c, "cliente"),
    )
    session.add(c)
    session.commit()
    return c.asaas_cliente


def _guarda_cobranca(
    session: Session,
    c: Conta,
    p: dict[str, Any],
    tipo: str,
    referencia: dict[str, Any] | None = None,
) -> Cobranca:
    cob = session.get(Cobranca, p["id"]) or Cobranca(
        id=p["id"], conta_id=c.id or 0, tipo=tipo, valor_centavos=0
    )
    cob.valor_centavos = asaas.centavos(p.get("value"))
    cob.situacao = p.get("status") or cob.situacao
    if p.get("dueDate"):
        cob.vencimento = date.fromisoformat(p["dueDate"])
    cob.link = p.get("invoiceUrl") or cob.link
    if referencia is not None:
        cob.referencia = referencia
    session.add(cob)
    return cob


def assinar(
    session: Session,
    c: Conta,
    u: User,
    *,
    plano: str,
    periodicidade: str,
    extras: int,
    implantacao: bool,
    forma: str = "UNDEFINED",
) -> str:
    """Cria a assinatura no Asaas (e a cobrança da implantação). A conta só muda de plano quando
    a 1ª fatura for paga (aviso do Asaas). Devolve o link da 1ª fatura."""
    if c.id == CONTA_WEAP:
        raise HTTPException(status_code=400, detail="A WEAP não assina.")
    if plano not in planos.ORDEM or periodicidade not in ("mensal", "anual"):
        raise HTTPException(status_code=422, detail="Plano inválido.")
    if c.situacao not in ("teste", "teste_encerrado", "cancelada", "aguardando") and (
        c.plano or c.asaas_assinatura
    ):
        raise HTTPException(
            status_code=409, detail="A conta já tem assinatura. Use Trocar de plano."
        )
    p = planos.PLANOS[plano]
    extras = extras if planos.DISPARO in p.recursos else 0
    valor = planos.preco_assinatura(plano, periodicidade, extras)
    cliente = _garante_cliente(session, c)
    # assinatura antiga em aberto (assinou e não pagou, quer trocar): apaga antes
    if c.asaas_assinatura:
        try:
            asaas.cancela_assinatura(c.asaas_assinatura)
        except asaas.AsaasErro as e:
            log.warning("não apagou assinatura antiga %s: %s", c.asaas_assinatura, e)
    hoje = planos.hoje()
    sub = asaas.cria_assinatura(
        cliente,
        valor,
        "YEARLY" if periodicidade == "anual" else "MONTHLY",
        f"Clientto {p.nome} ({periodicidade})"
        + (f" + {extras} número(s) extra(s)" if extras else ""),
        _ref(c, f"assinatura:{plano}"),
        hoje,
        forma,
        _volta(),
    )
    try:
        asaas.configura_nota(sub["id"])
    except asaas.AsaasErro as e:
        log.warning("nota fiscal não configurada na assinatura %s: %s", sub["id"], e)
    c.asaas_assinatura = sub["id"]
    c.plano_pendente, c.periodicidade_pendente = plano, periodicidade
    c.numeros_extras = extras
    c.preco_centavos = valor
    c.cancelar_em = None
    if c.situacao != "teste":  # quem está no teste continua usando até pagar
        c.situacao = "aguardando"
    link = ""
    for pg in asaas.cobrancas_da_assinatura(sub["id"]):
        cob = _guarda_cobranca(session, c, pg, "mensalidade", {"plano": plano})
        link = link or cob.link
    if implantacao:
        imp = asaas.cria_cobranca(
            cliente,
            planos.IMPLANTACAO_CENTAVOS,
            "Clientto: implantação assistida",
            _ref(c, "implantacao"),
            hoje + timedelta(days=3),
            forma,
        )
        _guarda_cobranca(session, c, imp, "implantacao", {})
    registra(
        session,
        c,
        "cliente",
        f"Assinou o {p.nome} {periodicidade} ({planos.reais(valor)})"
        + (" com implantação" if implantacao else "")
        + ". Aguardando o pagamento.",
        u.email,
    )
    session.add(c)
    session.commit()
    return link


# ======================= trocar de plano =======================
def _proporcional(c: Conta, valor_novo: int) -> int:
    """Diferença a pagar no upgrade: (novo − atual) × dias que faltam ÷ dias do período pago."""
    hoje = planos.hoje()
    if c.periodicidade == "anual" and c.ciclo_inicio:
        inicio = c.ciclo_inicio
        while planos.mais_meses(inicio, 12, c.ciclo_inicio.day) <= hoje:
            inicio = planos.mais_meses(inicio, 12, c.ciclo_inicio.day)
        fim = planos.mais_meses(inicio, 12, c.ciclo_inicio.day)
    else:
        inicio = planos.inicio_do_ciclo(c)
        fim = planos.fim_do_ciclo(c) + timedelta(days=1)
    total = max((fim - inicio).days, 1)
    faltam = max((fim - hoje).days, 0)
    return max(round((valor_novo - c.preco_centavos) * faltam / total), 0)


def trocar_plano(session: Session, c: Conta, u: User, plano: str) -> dict[str, Any]:
    """Upgrade: cobra a diferença proporcional e libera quando pagar. Downgrade: vale no
    próximo ciclo, sem devolução."""
    if c.situacao not in ("ativa",) or plano not in planos.ORDEM or plano == c.plano:
        raise HTTPException(
            status_code=409,
            detail="Só dá para trocar de plano com a conta ativa e em dia.",
        )
    novo = planos.PLANOS[plano]
    extras = c.numeros_extras if planos.DISPARO in novo.recursos else 0
    valor_novo = planos.preco_assinatura(plano, c.periodicidade, extras)
    sobe = planos.ORDEM.index(plano) > planos.ORDEM.index(c.plano or "lista")
    if sobe:
        dif = _proporcional(c, valor_novo)
        asaas.altera_assinatura(
            c.asaas_assinatura,
            value=asaas.reais(valor_novo),
            description=f"Clientto {novo.nome} ({c.periodicidade})",
            updatePendingPayments=True,
        )
        c.preco_centavos = valor_novo
        c.plano_proximo, c.plano_proximo_em = "", None
        if dif < 500:  # menos de R$ 5: libera sem cobrar
            _aplica_plano(session, c, plano, "Subiu de plano sem diferença a pagar.")
            session.commit()
            return {"link": "", "valor_centavos": 0}
        cob = asaas.cria_cobranca(
            c.asaas_cliente,
            dif,
            f"Clientto: diferença para o {novo.nome}",
            _ref(c, f"upgrade:{plano}"),
            planos.hoje() + timedelta(days=1),
        )
        _guarda_cobranca(session, c, cob, "upgrade", {"plano": plano})
        registra(
            session,
            c,
            "cliente",
            f"Pediu upgrade para o {novo.nome}: diferença de {planos.reais(dif)}.",
            u.email,
        )
        session.add(c)
        session.commit()
        return {"link": cob.get("invoiceUrl", ""), "valor_centavos": dif}
    quando = planos.fim_do_ciclo(c) + timedelta(days=1)
    if c.periodicidade == "anual":
        raise HTTPException(
            status_code=409,
            detail="No plano anual, a troca para um plano menor vale na renovação. "
            "Fale com a gente.",
        )
    asaas.altera_assinatura(
        c.asaas_assinatura,
        value=asaas.reais(valor_novo),
        description=f"Clientto {novo.nome} ({c.periodicidade})",
        updatePendingPayments=True,
    )
    c.plano_proximo, c.plano_proximo_em = plano, quando
    c.preco_centavos = valor_novo
    registra(
        session,
        c,
        "cliente",
        f"Agendou a troca para o {novo.nome} em {quando:%d/%m/%Y}.",
        u.email,
    )
    session.add(c)
    session.commit()
    return {"link": "", "valor_centavos": 0, "vale_em": quando.isoformat()}


def _aplica_plano(session: Session, c: Conta, plano: str, motivo: str) -> None:
    c.plano = plano
    novo = planos.PLANOS[plano]
    if planos.DISPARO not in novo.recursos:
        c.numeros_extras = 0
    _ajusta_ao_limite(session, c)
    registra(session, c, "sistema", f"{motivo} Plano agora: {novo.nome}.")
    session.add(c)


def _ajusta_ao_limite(session: Session, c: Conta) -> None:
    """Plano menor: desativa os usuários mais novos além do limite (não apaga)."""
    lim = planos.max_usuarios(c)
    if lim is None:
        return
    ativos = list(
        session.exec(
            select(User)
            .where(User.conta_id == c.id, User.is_active)
            .order_by(col(User.is_superuser).desc(), col(User.created_at))
        ).all()
    )
    for x in ativos[lim:]:
        x.is_active = False
        session.add(x)
        registra(
            session, c, "sistema", f"Usuário {x.email} desativado: limite do plano."
        )


# ======================= avulsos e número extra =======================
def comprar_pacote(session: Session, c: Conta, u: User, quantidade: int) -> str:
    if quantidade not in planos.PACOTES:
        raise HTTPException(status_code=422, detail="Pacote inválido.")
    if c.situacao not in ("ativa", "atrasada") or not c.plano or c.plano == "teste":
        raise HTTPException(
            status_code=409,
            detail="Pacotes avulsos só para quem tem um plano ativo e em dia.",
        )
    preco = planos.PACOTES[quantidade]
    cob = asaas.cria_cobranca(
        _garante_cliente(session, c),
        preco,
        f"Clientto: pacote de {quantidade} leads",
        _ref(c, f"avulso:{quantidade}"),
        planos.hoje() + timedelta(days=1),
        volta=_volta(),
    )
    _guarda_cobranca(session, c, cob, "avulso", {"pacote": quantidade})
    registra(
        session,
        c,
        "cliente",
        f"Pediu pacote de {quantidade} leads ({planos.reais(preco)}).",
        u.email,
    )
    session.commit()
    return str(cob.get("invoiceUrl", ""))


def comprar_numero(
    session: Session, c: Conta, u: User, quantidade: int = 1
) -> dict[str, Any]:
    p = planos.plano(c)
    if c.situacao != "ativa" or not p or planos.DISPARO not in p.recursos:
        raise HTTPException(
            status_code=409,
            detail="Número extra só nos planos Prospecção e Completo, com a conta em dia.",
        )
    quantidade = max(1, min(quantidade, 10))
    total = c.numeros_extras + quantidade
    valor_novo = planos.preco_assinatura(c.plano, c.periodicidade, total)
    dif = _proporcional(c, valor_novo)
    asaas.altera_assinatura(
        c.asaas_assinatura, value=asaas.reais(valor_novo), updatePendingPayments=True
    )
    c.preco_centavos = valor_novo
    if dif < 500:
        c.numeros_extras = total
        registra(
            session, c, "cliente", f"Comprou {quantidade} número(s) extra(s).", u.email
        )
        session.add(c)
        session.commit()
        return {"link": "", "valor_centavos": 0}
    cob = asaas.cria_cobranca(
        c.asaas_cliente,
        dif,
        f"Clientto: {quantidade} número(s) de WhatsApp extra(s), proporcional",
        _ref(c, f"extra:{quantidade}"),
        planos.hoje() + timedelta(days=1),
        volta=_volta(),
    )
    _guarda_cobranca(session, c, cob, "extra", {"quantidade": quantidade})
    registra(
        session,
        c,
        "cliente",
        f"Pediu {quantidade} número(s) extra(s): {planos.reais(dif)} proporcional.",
        u.email,
    )
    session.add(c)
    session.commit()
    return {"link": cob.get("invoiceUrl", ""), "valor_centavos": dif}


# ======================= cancelar =======================
def reembolso_anual(c: Conta, pago_centavos: int, hoje: date | None = None) -> int:
    """Anual cancelado: devolve o pago menos os meses usados a preço mensal cheio (o desconto
    de 2 meses só vale para quem fica o ano todo). Mês começado conta como usado."""
    if not c.ciclo_inicio or not c.plano:
        return 0
    hoje = hoje or planos.hoje()
    meses = 0
    while planos.mais_meses(c.ciclo_inicio, meses, c.ciclo_inicio.day) <= hoje:
        meses += 1
    meses = (meses - 1) % 12 + 1  # meses usados no ano atual da assinatura
    mensal = planos.preco_assinatura(c.plano, "mensal", c.numeros_extras)
    return max(pago_centavos - meses * mensal, 0)


def cancelar(session: Session, c: Conta, u: User, motivo: str) -> dict[str, Any]:
    if c.situacao in ("cancelada",) or not c.asaas_assinatura:
        raise HTTPException(status_code=409, detail="A conta não tem assinatura ativa.")
    devolve = 0
    if c.periodicidade == "anual" and c.situacao == "ativa":
        ultima = session.exec(
            select(Cobranca)
            .where(
                Cobranca.conta_id == c.id,
                Cobranca.tipo == "mensalidade",
                col(Cobranca.situacao).in_(PAGO),
            )
            .order_by(col(Cobranca.pago_em).desc())
        ).first()
        if ultima:
            devolve = reembolso_anual(c, ultima.valor_centavos)
            if devolve:
                ultima.referencia = (ultima.referencia or {}) | {
                    "reembolso_cancelamento": True
                }
                session.add(ultima)
                session.commit()
                asaas.estorna(ultima.id, devolve, "Cancelamento do plano anual")
        quando = planos.fim_do_ciclo(c)
    elif c.situacao == "ativa":
        quando = planos.fim_do_ciclo(c)
    else:  # aguardando, atrasada...: encerra já
        quando = planos.hoje()
    try:
        asaas.cancela_assinatura(c.asaas_assinatura)
    except asaas.AsaasErro as e:
        log.warning("assinatura %s não cancelada no Asaas: %s", c.asaas_assinatura, e)
    c.cancelar_em = quando
    c.plano_proximo, c.plano_proximo_em = "", None
    if quando <= planos.hoje():
        _encerra(session, c, "Cancelada pelo cliente.")
    registra(
        session,
        c,
        "cliente",
        f"Cancelou a assinatura (motivo: {motivo or 'não informado'}). Funciona até "
        f"{quando:%d/%m/%Y}."
        + (f" Reembolso de {planos.reais(devolve)}." if devolve else ""),
        u.email,
    )
    session.add(c)
    session.commit()
    trava_disparo(c)
    return {"funciona_ate": quando.isoformat(), "reembolso_centavos": devolve}


def _encerra(session: Session, c: Conta, motivo: str) -> None:
    c.situacao = "cancelada"
    c.cancelada_em = agora()
    c.cancelar_em = None
    c.plano_pendente = ""
    c.asaas_assinatura = ""
    registra(session, c, "sistema", motivo)
    session.add(c)


# ======================= avisos do Asaas (webhook) =======================
def recebe(session: Session, corpo: dict[str, Any]) -> bool:
    """Grava o aviso (id único) e tenta aplicar na hora. Devolve False se já tinha recebido."""
    eid = str(corpo.get("id") or "")
    if not eid:
        # aviso sem id (versão antiga): monta um id estável com o tipo e o objeto
        obj = (
            corpo.get("payment")
            or corpo.get("subscription")
            or corpo.get("invoice")
            or {}
        )
        eid = f"{corpo.get('event')}:{obj.get('id')}:{obj.get('status')}:{corpo.get('dateCreated')}"
    if session.get(AsaasEvento, eid):
        return False
    ev = AsaasEvento(id=eid, tipo=str(corpo.get("event") or ""), conteudo=corpo)
    session.add(ev)
    session.commit()
    processa(session, ev)
    return True


def processa(session: Session, ev: AsaasEvento) -> None:
    try:
        aplica(session, ev.tipo, ev.conteudo or {})
        ev.processado_em = agora()
        ev.erro = ""
    except Exception as e:  # fica para a rotina tentar de novo
        session.rollback()
        log.exception("aviso do Asaas %s falhou", ev.id)
        ev = session.get(AsaasEvento, ev.id) or ev
        ev.erro = str(e)[:1000]
    session.add(ev)
    session.commit()


def _conta_do_pagamento(
    session: Session, p: dict[str, Any]
) -> tuple[Conta | None, Cobranca | None]:
    cob = session.get(Cobranca, p.get("id"))
    if cob:
        return session.get(Conta, cob.conta_id), cob
    c = None
    if p.get("subscription"):
        c = session.exec(
            select(Conta).where(Conta.asaas_assinatura == p["subscription"])
        ).first()
    c = c or _conta_da_ref(session, p.get("externalReference"))
    if not c and p.get("customer"):
        c = session.exec(
            select(Conta).where(Conta.asaas_cliente == p["customer"])
        ).first()
    if not c:
        return None, None
    tipo, ref = "mensalidade", dict[str, Any]()
    partes = (p.get("externalReference") or "").split(":")
    if not p.get("subscription") and len(partes) >= 3:
        tipo = partes[2]
        if tipo == "avulso" and len(partes) > 3:
            ref = {"pacote": int(partes[3])}
        elif tipo == "upgrade" and len(partes) > 3:
            ref = {"plano": partes[3]}
        elif tipo == "extra" and len(partes) > 3:
            ref = {"quantidade": int(partes[3])}
    return c, _guarda_cobranca(session, c, p, tipo, ref)


def aplica(session: Session, tipo: str, corpo: dict[str, Any]) -> None:
    if tipo.startswith("PAYMENT_"):
        p = corpo.get("payment") or {}
        c, cob = _conta_do_pagamento(session, p)
        if not c or not cob:
            log.info("aviso %s de pagamento sem conta: %s", tipo, p.get("id"))
            return
        _guarda_cobranca(session, c, p, cob.tipo)
        if tipo in ("PAYMENT_CONFIRMED", "PAYMENT_RECEIVED") or (
            tipo == "PAYMENT_UPDATED" and p.get("status") in PAGO
        ):
            pago(session, c, cob)
        elif tipo == "PAYMENT_OVERDUE":
            atrasou(session, c, cob)
        elif tipo in ("PAYMENT_REFUNDED", "PAYMENT_PARTIALLY_REFUNDED"):
            estornou(session, c, cob)
        elif tipo == "PAYMENT_CHARGEBACK_REQUESTED":
            if c.situacao not in ("cancelada",):
                c.situacao = "suspensa"
                c.atraso_desde = c.atraso_desde or planos.hoje()
            registra(
                session,
                c,
                "asaas",
                f"Contestação no cartão da cobrança {cob.id}: conta suspensa. Ver no Asaas.",
            )
            _avisa_weap(c, f"Contestação (chargeback) na conta {c.nome}.")
        elif tipo == "PAYMENT_DELETED":
            registra(session, c, "asaas", f"Cobrança {cob.id} apagada no Asaas.")
        session.add(c)
        session.commit()
        trava_disparo(c)
        return
    if tipo.startswith("SUBSCRIPTION_"):
        s = corpo.get("subscription") or {}
        c = session.exec(
            select(Conta).where(Conta.asaas_assinatura == s.get("id"))
        ).first()
        if not c:
            return
        if (
            tipo in ("SUBSCRIPTION_DELETED", "SUBSCRIPTION_INACTIVATED")
            and not c.cancelar_em
        ):
            quando = planos.fim_do_ciclo(c) if c.situacao == "ativa" else planos.hoje()
            c.cancelar_em = quando
            registra(
                session,
                c,
                "asaas",
                f"Assinatura encerrada no Asaas: a conta funciona até {quando:%d/%m/%Y}.",
            )
            if quando <= planos.hoje():
                _encerra(session, c, "Assinatura encerrada no Asaas.")
        session.add(c)
        session.commit()
        trava_disparo(c)
        return
    if tipo.startswith("INVOICE_"):
        n = corpo.get("invoice") or {}
        cob = session.get(Cobranca, n.get("payment"))
        if cob and n.get("pdfUrl"):
            cob.nota_link = n["pdfUrl"]
            session.add(cob)
            session.commit()


def _confere_no_asaas(cob: Cobranca) -> bool:
    """Antes de liberar, pergunta ao Asaas se a cobrança foi mesmo paga (não confia só no
    aviso). Sem chave configurada (testes), confia no que está gravado."""
    if not asaas.ligado():
        return cob.situacao in PAGO
    p = asaas.cobranca(cob.id)
    cob.situacao = p.get("status") or cob.situacao
    return (
        cob.situacao in PAGO
        and asaas.centavos(p.get("value")) >= cob.valor_centavos - 1
    )


def pago(session: Session, c: Conta, cob: Cobranca) -> None:
    if cob.liberado_em:
        # já liberado; se a conta estava suspensa por contestação, volta
        if (
            c.situacao in ("atrasada", "restrita", "suspensa")
            and cob.tipo == "mensalidade"
        ):
            c.situacao, c.atraso_desde = "ativa", None
        return
    if not _confere_no_asaas(cob):
        raise RuntimeError(f"cobrança {cob.id} não está paga no Asaas ({cob.situacao})")
    cob.pago_em = cob.pago_em or agora()
    cob.liberado_em = agora()
    ref = cob.referencia or {}
    if cob.tipo == "mensalidade":
        if c.plano_pendente:  # 1º pagamento (ou reassinatura): ativa o plano
            c.plano = c.plano_pendente
            c.periodicidade = c.periodicidade_pendente or "mensal"
            c.plano_pendente = c.periodicidade_pendente = ""
            c.ciclo_inicio = planos.hoje()
            c.teste_ate = None
            c.cancelada_em = None
            c.ativo = True
            _ajusta_ao_limite(session, c)
            registra(
                session,
                c,
                "asaas",
                f"Pagamento confirmado: plano {planos.PLANOS[c.plano].nome} liberado.",
            )
            _boas_vindas(session, c)
        else:
            registra(
                session,
                c,
                "asaas",
                f"Mensalidade paga ({planos.reais(cob.valor_centavos)}).",
            )
        c.situacao, c.atraso_desde = "ativa", None
    elif cob.tipo == "avulso":
        n = int(ref.get("pacote") or 0)
        session.add(
            Credito(
                conta_id=c.id or 0,
                origem="avulso",
                quantidade=n,
                restante=n,
                valido_ate=planos.hoje() + timedelta(days=planos.VALIDADE_AVULSO_DIAS),
                cobranca_id=cob.id,
            )
        )
        registra(session, c, "asaas", f"Pacote de {n} leads pago e liberado.")
    elif cob.tipo == "upgrade" and ref.get("plano") in planos.PLANOS:
        _aplica_plano(session, c, ref["plano"], "Diferença do upgrade paga.")
    elif cob.tipo == "extra":
        c.numeros_extras += int(ref.get("quantidade") or 1)
        registra(session, c, "asaas", "Número extra pago e liberado.")
    elif cob.tipo == "implantacao":
        registra(session, c, "asaas", "Implantação paga: agendar com o cliente.")
        _avisa_weap(c, f"Implantação paga pela conta {c.nome}: agendar.")
    session.add(cob)
    session.add(c)


def atrasou(session: Session, c: Conta, cob: Cobranca) -> None:
    if cob.tipo != "mensalidade" or c.situacao != "ativa":
        return
    c.situacao = "atrasada"
    c.atraso_desde = cob.vencimento or planos.hoje()
    registra(session, c, "asaas", f"Fatura de {cob.vencimento} venceu sem pagamento.")
    _avisa_cliente(
        session,
        c,
        "Sua fatura do Clientto venceu",
        f"Sua fatura do Clientto venceu. Pague em até {planos.DIAS_RESTRITA - 1} dias para "
        f"não travar a exportação e o disparo: {cob.link}",
    )


def estornou(session: Session, c: Conta, cob: Cobranca) -> None:
    ref = cob.referencia or {}
    if cob.tipo == "mensalidade" and not ref.get("reembolso_cancelamento"):
        if c.situacao not in ("cancelada",):
            c.situacao = "suspensa"
            c.atraso_desde = c.atraso_desde or planos.hoje()
        registra(
            session, c, "asaas", f"Mensalidade {cob.id} estornada: conta suspensa."
        )
    elif cob.tipo == "avulso":
        for cr in session.exec(
            select(Credito).where(Credito.cobranca_id == cob.id)
        ).all():
            usados = cr.quantidade - cr.restante
            cr.restante = 0
            session.add(cr)
            registra(
                session,
                c,
                "asaas",
                f"Pacote estornado: créditos retirados ({usados} já tinham sido usados).",
            )
    else:
        registra(session, c, "asaas", f"Cobrança {cob.id} ({cob.tipo}) estornada.")


# ======================= avisos para o cliente e para a WEAP =======================
def _avisa_cliente(session: Session, c: Conta, assunto: str, texto: str) -> None:
    email = c.email_cobranca
    if not email:
        adm = session.exec(
            select(User).where(User.conta_id == c.id, User.is_superuser)
        ).first()
        email = adm.email if adm else ""
    try:
        from app.utils import send_email

        if settings.emails_enabled and email:
            send_email(email_to=email, subject=assunto, html_content=f"<p>{texto}</p>")
    except Exception:
        log.exception("aviso por e-mail falhou (conta %s)", c.id)
    try:
        from app.funil import followup

        if c.celular:
            fone = c.celular if c.celular.startswith("55") else "55" + c.celular
            followup._envia(fone, texto, [followup._instancia_avisos()])
    except Exception:
        log.info("aviso por WhatsApp não saiu (conta %s)", c.id)


def _avisa_weap(_c: Conta, texto: str) -> None:
    try:
        from app.utils import send_email

        if settings.emails_enabled and settings.EMAILS_FROM_EMAIL:
            send_email(
                email_to=str(settings.EMAILS_FROM_EMAIL),
                subject=f"Clientto: {texto}",
                html_content=f"<p>{texto}</p>",
            )
    except Exception:
        log.exception("aviso para a WEAP falhou")


def _boas_vindas(session: Session, c: Conta) -> None:
    _avisa_cliente(
        session,
        c,
        "Bem-vindo ao Clientto",
        f"Pagamento confirmado! Seu plano {planos.PLANOS[c.plano].nome} está liberado em "
        f"{settings.CLIENTTO_HOST}.",
    )


# ======================= rotina (a cada 15 min, dentro da api) =======================
def rodada(session: Session) -> None:
    hoje = planos.hoje()
    # avisos que falharam: tenta de novo
    for ev in session.exec(
        select(AsaasEvento).where(
            col(AsaasEvento.processado_em).is_(None),
            AsaasEvento.recebido_em > agora() - timedelta(days=14),
        )
    ).all():
        processa(session, ev)
    for c in session.exec(select(Conta).where(Conta.id != CONTA_WEAP)).all():
        mudou = True
        if c.situacao == "teste" and c.teste_ate and c.teste_ate < agora():
            c.situacao = "teste_encerrado"
            registra(session, c, "sistema", "Teste grátis encerrado.")
            _avisa_cliente(
                session,
                c,
                "Seu teste do Clientto terminou",
                f"Seu teste grátis terminou. Assine para continuar: "
                f"{settings.CLIENTTO_HOST}/assinatura",
            )
        elif c.situacao in ("atrasada", "restrita", "suspensa") and c.atraso_desde:
            dias = (hoje - c.atraso_desde).days
            if dias >= planos.DIAS_CANCELA:
                if c.asaas_assinatura:
                    try:
                        asaas.cancela_assinatura(c.asaas_assinatura)
                    except asaas.AsaasErro as e:
                        log.warning("cancelar %s no Asaas: %s", c.asaas_assinatura, e)
                _encerra(session, c, f"Cancelada após {dias} dias de atraso.")
            elif dias >= planos.DIAS_SUSPENSA and c.situacao != "suspensa":
                c.situacao = "suspensa"
                registra(session, c, "sistema", f"Suspensa: {dias} dias de atraso.")
            elif (
                planos.DIAS_RESTRITA <= dias < planos.DIAS_SUSPENSA
                and c.situacao == "atrasada"
            ):
                c.situacao = "restrita"
                registra(session, c, "sistema", f"Restrita: {dias} dias de atraso.")
            else:
                mudou = False
        elif c.cancelar_em and c.cancelar_em <= hoje and c.situacao != "cancelada":
            _encerra(session, c, "Fim do período pago após o cancelamento.")
        elif c.plano_proximo and c.plano_proximo_em and c.plano_proximo_em <= hoje:
            _aplica_plano(session, c, c.plano_proximo, "Troca agendada de plano.")
            c.plano_proximo, c.plano_proximo_em = "", None
        else:
            mudou = False
        if mudou:
            session.add(c)
            session.commit()
            trava_disparo(c)
    if asaas.ligado():
        concilia(session)


def concilia(session: Session) -> None:
    """Compara as cobranças das assinaturas no Asaas com o banco: pega pagamento cujo aviso se
    perdeu (o Asaas pausa a fila depois de falhas e apaga eventos com mais de 14 dias)."""
    for c in session.exec(
        select(Conta).where(Conta.asaas_assinatura != "", Conta.id != CONTA_WEAP)
    ).all():
        try:
            for p in asaas.cobrancas_da_assinatura(c.asaas_assinatura):
                cob = _guarda_cobranca(session, c, p, "mensalidade")
                if p.get("status") in PAGO and not cob.liberado_em:
                    pago(session, c, cob)
                elif p.get("status") == "OVERDUE":
                    atrasou(session, c, cob)
            session.add(c)
            session.commit()
            trava_disparo(c)
        except Exception:
            session.rollback()
            log.exception("conciliação da conta %s falhou", c.id)


def _laco() -> None:
    from app.core.db import engine

    time.sleep(45)
    while True:
        try:
            with engine.connect() as trava:
                if trava.execute(
                    text("SELECT pg_try_advisory_lock(:t)"), {"t": TRAVA}
                ).scalar():
                    try:
                        with Session(engine) as s:
                            rodada(s)
                    finally:
                        trava.execute(
                            text("SELECT pg_advisory_unlock(:t)"), {"t": TRAVA}
                        )
                        trava.commit()
        except Exception:
            log.exception("assinatura: rodada falhou")
        time.sleep(INTERVALO_S)


_iniciado = False


def iniciar() -> None:
    global _iniciado
    if _iniciado or settings.ENVIRONMENT == "local" and not settings.ASAAS_API_KEY:
        return
    _iniciado = True
    threading.Thread(target=_laco, name="assinatura", daemon=True).start()


# ======================= painel da WEAP =======================
def mrr_centavos(c: Conta) -> int:
    if (
        c.situacao not in ("ativa", "atrasada", "restrita")
        or not c.plano
        or c.plano == "teste"
    ):
        return 0
    return c.preco_centavos // 10 if c.periodicidade == "anual" else c.preco_centavos


def da_cortesia(
    session: Session, c: Conta, u: User, quantidade: int, dias: int = 365
) -> None:
    session.add(
        Credito(
            conta_id=c.id or 0,
            origem="cortesia",
            quantidade=quantidade,
            restante=quantidade,
            valido_ate=planos.hoje() + timedelta(days=dias),
        )
    )
    registra(session, c, "weap", f"Cortesia de {quantidade} leads.", u.email)
    session.commit()


def token_ok(recebido: str | None) -> bool:
    esperado = settings.ASAAS_WEBHOOK_TOKEN
    return bool(esperado) and secrets.compare_digest(
        (recebido or "").encode(), esperado.encode()
    )


def usuarios_ativos(session: Session, conta_id: int) -> int:
    return int(
        session.exec(
            select(func.count())
            .select_from(User)
            .where(User.conta_id == conta_id, User.is_active)
        ).one()
    )
