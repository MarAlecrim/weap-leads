"""Contas do Clientto: cada cliente vê só os números, cards, conversas e usuários dele.

A WEAP é a conta 1 e continua dona de tudo o que já existia. Um número de WhatsApp (instância da
Evolution) é de uma conta quando está em crm_conta_numero; número que não está lá é da WEAP.
A base da Receita (busca) é a mesma para todas as contas.
"""

from collections.abc import Iterable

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


def permitidos(u: User) -> list[str] | None:
    """Números (instâncias) que o usuário pode ver e usar. None = todos os da conta.
    Administrador: todos. Gestor sem número atribuído: todos. Gestor com números e vendedor:
    só os atribuídos a ele (vale para filtros, disparo, campanhas, conversas e funil)."""
    if u.is_superuser or u.perfil == "admin":
        return None
    if u.perfil == "gestor" and not u.numeros:
        return None
    return list(u.numeros or [])


def so_permitidos(u: User, instancias: Iterable[str]) -> list[str]:
    """Filtra a lista pelos números que o usuário pode usar (mantém a ordem)."""
    p = permitidos(u)
    return [i for i in instancias if p is None or i in p]


def visiveis(
    session: Session, u: User, ve_tudo: bool
) -> tuple[list[str] | None, list[str] | None]:
    """(incluir, excluir) das instâncias que o usuário vê. incluir None = todas, menos as de excluir.
    Vendedor: só os números dele. Cliente: os da conta. WEAP: todos, menos os de outras contas."""
    m = mapa(session)
    if not ve_tudo:
        return filtra(m, u.numeros or [], u.conta_id), None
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
