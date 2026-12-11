"""Contas do Clientto: cada cliente vê só os números, cards, conversas e usuários dele.

A WEAP é a conta 1 e continua dona de tudo o que já existia. Um número de WhatsApp (instância da
Evolution) é de uma conta quando está em crm_conta_numero; número que não está lá é da WEAP.
A base da Receita (busca) é a mesma para todas as contas.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy.orm import object_session
from sqlmodel import Session, select

from app.models import CONTA_WEAP, ContaNumero, User


def mapa(session: Session) -> dict[str, int]:
    """Instância -> conta, só das instâncias que não são da WEAP."""
    return {
        n.instancia: n.conta_id
        for n in session.exec(select(ContaNumero)).all()
        if n.conta_id != CONTA_WEAP
    }


def do_numero(m: dict[str, int], instancia: str | None) -> int:
    return m.get(instancia or "", CONTA_WEAP)


def filtra(m: dict[str, int], instancias: Iterable[str], conta_id: int) -> list[str]:
    """Só as instâncias da conta, na ordem em que vieram, sem repetir."""
    return list(
        dict.fromkeys(i for i in instancias if i and do_numero(m, i) == conta_id)
    )


def numeros(session: Session, conta_id: int) -> list[str]:
    """Instâncias que são de uma conta de cliente (a WEAP tem as que não estão em nenhuma)."""
    return sorted(i for i, c in mapa(session).items() if c == conta_id)


def equipe(u: User, session: Session | None = None) -> list[User]:
    """Vendedores ativos que o gestor gerencia (vazio para quem não é gestor)."""
    if u.perfil != "gestor" or u.id is None:
        return []
    session = session or object_session(u)  # type: ignore[assignment]
    if session is None:
        return []
    return list(
        session.exec(
            select(User).where(
                User.gestor_id == u.id, User.is_active, User.conta_id == u.conta_id
            )
        ).all()
    )


def pessoas(u: User, session: Session | None = None) -> list[uuid.UUID] | None:
    """Usuários cujos leads a pessoa vê. None = todos da conta (só o administrador).
    Gestor: ele e a equipe dele. Vendedor: só ele."""
    if u.is_superuser or u.perfil == "admin":
        return None
    return [u.id, *(v.id for v in equipe(u, session))]


def permitidos(u: User, session: Session | None = None) -> list[str] | None:
    """Números (instâncias) que o usuário pode ver e usar. None = todos os da conta.
    Só o administrador vê todos. Gestor: os dele e os dos vendedores que ele gerencia.
    Vendedor: só os dele (vale para filtros, disparo, campanhas, conversas e funil)."""
    if u.is_superuser or u.perfil == "admin":
        return None
    nums = list(u.numeros or [])
    for v in equipe(u, session):
        nums.extend(v.numeros or [])
    return list(dict.fromkeys(nums))


def so_permitidos(u: User, instancias: Iterable[str]) -> list[str]:
    """Filtra a lista pelos números que o usuário pode usar (mantém a ordem)."""
    p = permitidos(u)
    return [i for i in instancias if p is None or i in p]


def visiveis(
    session: Session, u: User, ve_tudo: bool
) -> tuple[list[str] | None, list[str] | None]:
    """(incluir, excluir) das instâncias que o usuário vê. incluir None = todas, menos as de excluir.
    Vendedor: só os números dele; gestor: os da equipe. Cliente: os da conta. WEAP: todos, menos os de outras contas."""
    m = mapa(session)
    if not ve_tudo:
        return filtra(m, permitidos(u, session) or [], u.conta_id), None
    if u.conta_id == CONTA_WEAP:
        return None, (sorted(m) or None)
    return numeros(session, u.conta_id), None


def fila(session: Session, conta_id: int) -> tuple[list[str] | None, list[str] | None]:
    """(incluir, excluir) para filtrar a sdr_fila pela conta.
    Cliente: só as levas dos números dele. WEAP: tudo, menos as levas dos números de outras contas."""
    m = mapa(session)
    if conta_id == CONTA_WEAP:
        return None, (sorted(m) or None)
    return sorted(i for i, c in m.items() if c == conta_id), None
