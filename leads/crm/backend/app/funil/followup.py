"""Follow-up com lembretes (docs/plano.md, "Follow-up com lembretes").

O follow-up é a próxima ação do card (texto + data). Este módulo:
- traz a data de retorno que o agente grava em sdr_leads.retornar_em (o lead pediu contato mais tarde);
- manda no WhatsApp do vendedor o lembrete na hora marcada e, às 8h de dia útil, o resumo do dia;
- roda num verificador a cada 5 minutos dentro da api (só um processo por vez, trava no banco).

Quem é lembrado: o celular para avisos do responsável do card; sem ele, o celular de aviso do número
(sdr_instancias.responsavel_whatsapp). O lembrete sai pelo número de avisos do agente
(sdr_config.instancia_avisos) ou, sem ele, pelo número do próprio lead.
"""

import logging
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from datetime import time as dtime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlmodel import Session, col, select

from app.core.config import settings
from app.funil import etapas, sincronia
from app.leads import repo, whatsapp
from app.models import (
    CONTA_WEAP,
    Negocio,
    NegocioNota,
    ResumoEnviado,
    User,
)

log = logging.getLogger(__name__)

BRT = ZoneInfo("America/Sao_Paulo")
INTERVALO_S = 300
HORA_RESUMO = 8
TRAVA = 4243
MAX_ATRASO = timedelta(
    days=2
)  # lembrete que passou disso sem sair (CRM parado) não sai mais


# ---------- datas ----------


def ajusta_retorno(d: datetime) -> datetime:
    """Data de retorno vinda do agente: sem fuso = Brasília; meia-noite = 9h; sábado e domingo = segunda."""
    if d.tzinfo is None:
        d = d.replace(tzinfo=BRT)
    local = d.astimezone(BRT)
    if local.time() == dtime(0, 0):
        local = local.replace(hour=9)
    while local.weekday() >= 5:
        local += timedelta(days=1)
    return local.astimezone(timezone.utc)


def quando_txt(d: datetime, agora: datetime) -> str:
    local, hoje = d.astimezone(BRT), agora.astimezone(BRT).date()
    hora = local.strftime("%Hh%M").replace("h00", "h")
    if local.date() == hoje:
        return f"hoje às {hora}"
    if local.date() == hoje - timedelta(days=1):
        return f"ontem às {hora}"
    return local.strftime("%d/%m") + f" às {hora}"


# ---------- trazer o que o agente marcou ----------


def ler_retornos() -> list[dict[str, Any]]:
    """Leads com data de retorno no banco do agente. Vazio sem a coluna (SQL não rodou)."""
    eng = repo._engine_agente()
    if not eng:
        return []
    with eng.connect() as c:
        tem = c.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'sdr_leads' AND column_name = 'retornar_em')"
            )
        ).scalar()
        if not tem:
            return []
        rs = c.execute(
            text(
                "SELECT chave, retornar_em, retornar_motivo FROM sdr_leads "
                "WHERE retornar_em IS NOT NULL AND retornar_em > now() - interval '30 days'"
            )
        ).mappings()
        return [dict(r) for r in rs]


def aplicar_retornos(session: Session, linhas: list[dict[str, Any]]) -> int:
    """Cria o follow-up no card para cada data nova do agente. Uma data já trazida não volta
    (o vendedor pode ter remarcado ou concluído)."""
    if not linhas:
        return 0
    por_chave = {r["chave"]: r for r in linhas if r.get("chave")}
    cards = session.exec(
        select(Negocio).where(col(Negocio.chave).in_(list(por_chave)))
    ).all()
    mudou = 0
    for n in cards:
        r = por_chave[n.chave]
        em = r["retornar_em"]
        if em.tzinfo is None:
            em = em.replace(tzinfo=timezone.utc)
        if n.retorno_agente_em and abs((n.retorno_agente_em - em).total_seconds()) < 1:
            continue
        motivo = (r.get("retornar_motivo") or "").strip()
        n.retorno_agente_em = em
        n.proxima_acao = (
            ("Retomar contato: " + motivo)[:255]
            if motivo
            else "Retomar contato (o lead pediu)"
        )
        n.proxima_acao_em = ajusta_retorno(em)
        n.proxima_acao_origem = "agente"
        n.proxima_acao_avisado_em = None
        n.atualizado_em = datetime.now(timezone.utc)
        session.add(n)
        mudou += 1
    session.commit()
    return mudou


# ---------- para quem e por onde ----------


def _numeros_agente() -> dict[str, str]:
    """Instância -> celular de aviso do número (sdr_instancias)."""
    return {
        n["instancia"]: whatsapp.numero_whatsapp(n["aviso"])
        for n in (repo.numeros() or [])
        if n.get("aviso")
    }


def _instancia_avisos() -> str | None:
    eng = repo._engine_agente()
    if not eng:
        return None
    try:
        with eng.connect() as c:
            return (
                c.execute(
                    text(
                        "SELECT valor FROM sdr_config WHERE chave = 'instancia_avisos'"
                    )
                ).scalar()
                or None
            )
    except Exception:
        log.info("sem acesso a sdr_config: lembrete sai pelo número do lead")
        return None


def _feriado_hoje() -> bool:
    eng = repo._engine_agente()
    if not eng:
        return False
    try:
        with eng.connect() as c:
            return bool(c.execute(text("SELECT sdr_feriado_hoje()")).scalar())
    except Exception:
        return False


def destino(
    n: Negocio, users: dict[Any, User], avisos_num: dict[str, str]
) -> str | None:
    u = users.get(n.responsavel_id)
    if u and u.celular_aviso:
        return u.celular_aviso
    return avisos_num.get(n.instancia or "")


def link(n: Negocio) -> str:
    host = (
        settings.FRONTEND_HOST if n.conta_id == CONTA_WEAP else settings.CLIENTTO_HOST
    )
    return f"{host.rstrip('/')}/conversas?lead={n.id}"


def texto_lembrete(n: Negocio, agora: datetime) -> str:
    quem = "o lead pediu" if n.proxima_acao_origem == "agente" else "marcado no CRM"
    return (
        f"⏰ Follow-up: {n.nome}\n"
        f"{n.proxima_acao or 'Retomar contato'} ({quem}, {quando_txt(n.proxima_acao_em or agora, agora)})\n"
        f"Abrir no CRM: {link(n)}"
    )


def texto_resumo(cards: list[Negocio], agora: datetime) -> str:
    hoje = agora.astimezone(BRT).date()
    atrasados = [
        n
        for n in cards
        if n.proxima_acao_em and n.proxima_acao_em.astimezone(BRT).date() < hoje
    ]
    do_dia = [n for n in cards if n not in atrasados]
    linhas = [f"📋 Follow-ups de hoje ({hoje.strftime('%d/%m')})"]
    for titulo, grupo in (("Hoje", do_dia), ("Atrasados", atrasados)):
        if not grupo:
            continue
        linhas.append(f"\n{titulo}:")
        for n in grupo[:15]:
            linhas.append(
                f"• {n.nome}: {n.proxima_acao or 'Retomar contato'} ({quando_txt(n.proxima_acao_em or agora, agora)}) {link(n)}"
            )
        if len(grupo) > 15:
            linhas.append(f"… e mais {len(grupo) - 15}. Veja tudo na Agenda do CRM.")
    return "\n".join(linhas)


def _envia(fone: str, texto: str, instancias: list[str | None]) -> bool:
    for inst in [i for i in instancias if i]:
        try:
            whatsapp._envia(inst, fone, texto)
            return True
        except whatsapp.ErroConversa as e:
            log.warning("lembrete não saiu por %s: %s", inst, e)
    return False


# ---------- a rodada ----------


def lembretes(session: Session, agora: datetime) -> int:
    """Manda o lembrete de cada follow-up que chegou na hora. Devolve quantos saíram."""
    vencidos = session.exec(
        select(Negocio).where(
            col(Negocio.proxima_acao_em).is_not(None),
            col(Negocio.proxima_acao_em) <= agora,
            col(Negocio.proxima_acao_em) > agora - MAX_ATRASO,
            col(Negocio.proxima_acao_avisado_em).is_(None),
        )
    ).all()
    if not vencidos:
        return 0
    users = {u.id: u for u in session.exec(select(User).where(User.is_active)).all()}
    avisos_num = _numeros_agente()
    inst_avisos = _instancia_avisos()
    saiu = 0
    for n in vencidos:
        fone = destino(n, users, avisos_num)
        if not fone:
            n.proxima_acao_avisado_em = (
                agora  # ninguém para avisar: aparece só na Agenda
            )
        elif _envia(fone, texto_lembrete(n, agora), [inst_avisos, n.instancia]):
            n.proxima_acao_avisado_em = agora
            saiu += 1
        else:
            continue  # tenta de novo na próxima rodada
        session.add(n)
        session.commit()
    return saiu


def resumo_do_dia(session: Session, agora: datetime) -> int:
    """Às 8h de dia útil (fora de feriado), um resumo por celular com os follow-ups de hoje e os atrasados."""
    local = agora.astimezone(BRT)
    if local.weekday() >= 5 or local.hour < HORA_RESUMO or local.hour >= 12:
        return 0
    hoje = local.date()
    fim_do_dia = datetime.combine(hoje + timedelta(days=1), dtime(0), BRT)
    cards = session.exec(
        select(Negocio)
        .where(
            col(Negocio.proxima_acao_em).is_not(None),
            col(Negocio.proxima_acao_em) < fim_do_dia,
            col(Negocio.proxima_acao_em) > agora - timedelta(days=30),
            col(Negocio.etapa).not_in(list(etapas.FECHADAS - {"perdido"})),
        )
        .order_by(col(Negocio.proxima_acao_em))
    ).all()
    if not cards:
        return 0
    enviados = set(
        session.exec(select(ResumoEnviado.fone).where(ResumoEnviado.dia == hoje)).all()
    )
    users = {u.id: u for u in session.exec(select(User).where(User.is_active)).all()}
    avisos_num = _numeros_agente()
    por_fone: dict[str, list[Negocio]] = defaultdict(list)
    for n in cards:
        fone = destino(n, users, avisos_num)
        if fone and fone not in enviados:
            por_fone[fone].append(n)
    if not por_fone or _feriado_hoje():
        return 0
    inst_avisos = _instancia_avisos()
    saiu = 0
    for fone, lista in por_fone.items():
        if _envia(fone, texto_resumo(lista, agora), [inst_avisos, lista[0].instancia]):
            session.add(ResumoEnviado(fone=fone, dia=hoje))
            session.commit()
            saiu += 1
    return saiu


def rodada(session: Session, agora: datetime | None = None) -> None:
    agora = agora or datetime.now(timezone.utc)
    try:
        sincronia.sincronizar(
            session
        )  # cards novos do agente (no máximo 1 vez por minuto)
    except Exception:
        log.exception("follow-up: sincronia falhou")
        session.rollback()
    try:
        aplicar_retornos(session, ler_retornos())
    except Exception:
        log.exception("follow-up: não consegui ler as datas de retorno do agente")
        session.rollback()
    lembretes(session, agora)
    resumo_do_dia(session, agora)
    session.commit()


def concluir(session: Session, n: Negocio, autor: str) -> None:
    """Follow-up feito: vira nota no card e sai da agenda."""
    if n.proxima_acao or n.proxima_acao_em:
        quando = (
            n.proxima_acao_em.astimezone(BRT).strftime("%d/%m %H:%M")
            if n.proxima_acao_em
            else ""
        )
        session.add(
            NegocioNota(
                negocio_id=n.id or 0,
                autor=autor,
                texto=f"Follow-up feito: {n.proxima_acao or 'Retomar contato'}"
                + (f" (marcado para {quando})" if quando else ""),
            )
        )
    n.proxima_acao = None
    n.proxima_acao_em = None
    n.proxima_acao_origem = None
    n.proxima_acao_avisado_em = None


def _laco() -> None:
    from app.core.db import engine

    time.sleep(30)  # deixa a api subir
    while True:
        try:
            # trava de sessão numa conexão só dela: a api tem mais de um processo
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
            log.exception("follow-up: rodada falhou")
        time.sleep(INTERVALO_S)


_iniciado = False


def iniciar() -> None:
    global _iniciado
    if (
        _iniciado
        or not settings.LEMBRETES_LIGADOS
        or settings.ENVIRONMENT == "local"
        and not settings.AGENTE_DB_URL
    ):
        return
    _iniciado = True
    threading.Thread(target=_laco, name="follow-up", daemon=True).start()
