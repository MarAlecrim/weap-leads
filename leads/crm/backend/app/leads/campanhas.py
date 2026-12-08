"""Campanhas do disparo (sdr_campanhas no banco do agente, weap_sdr).

Uma campanha junta público e região (filtros da busca), os números que disparam e a oferta.
Os leads dela entram na sdr_fila com campanha_id e com os números dela em `instancias`, então os
workflows do n8n disparam como na escolha de números do "Mandar para o disparo".
Pausar troca os leads que esperam de 'novo' para 'pausado' (o n8n só pega 'novo'); encerrar tira
da fila os que não saíram (voltam para a base). Cada conta só vê as campanhas dela.
"""

import json
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.leads import repo

log = logging.getLogger(__name__)
T = TypeVar("T")

SITUACOES = ("rascunho", "rodando", "pausada", "encerrada")
# status do sdr_leads que contam como interessado (ver funil.etapas.DO_AGENTE)
INTERESSADO = ("interessado", "humano", "agendamento_pendente", "agendado")


class SemCampanhas(RuntimeError):
    """O banco do agente ainda não tem sdr_campanhas (falta o SQL n8n/atualizacao-campanhas)."""


class SemPermissao(RuntimeError):
    """O usuário do CRM ainda não pode mudar as campanhas (falta o SQL das campanhas)."""


class SituacaoInvalida(ValueError):
    """A campanha não está numa situação que permite isso."""


def _engine() -> Any:
    eng = repo._engine_agente()
    if not eng:
        raise repo.SemBancoDoAgente()
    return eng


def _confere_tabela(c: Any) -> None:
    if not c.execute(text("SELECT to_regclass('sdr_campanhas') IS NOT NULL")).scalar():
        raise SemCampanhas()


def disponivel() -> bool:
    eng = repo._engine_agente()
    if not eng:
        return False
    try:
        with eng.connect() as c:
            return bool(
                c.execute(
                    text("SELECT to_regclass('sdr_campanhas') IS NOT NULL")
                ).scalar()
            )
    except Exception:
        log.exception("Falha ao consultar o banco do agente")
        return False


_SQL_LISTA = f"""
SELECT c.id, c.conta_id, c.nome, c.filtros, c.instancias, c.oferta, c.total, c.situacao,
       c.criado_por, c.criado_em, c.atualizado_em,
       count(f.id) FILTER (WHERE f.status IN ('novo', 'pegando')) AS na_fila,
       count(f.id) FILTER (WHERE f.status = 'pausado') AS pausados,
       count(f.id) FILTER (WHERE f.status = 'enviado') AS enviados,
       count(f.id) FILTER (WHERE f.status IN ('pulado', 'erro')) AS pulados,
       count(l.chave) FILTER (WHERE f.status = 'enviado' AND l.ultima_resposta_em IS NOT NULL) AS responderam,
       count(l.chave) FILTER (WHERE f.status = 'enviado'
                                AND l.status IN ({", ".join(f"'{s}'" for s in INTERESSADO)})) AS interessados,
       count(l.chave) FILTER (WHERE f.status = 'enviado' AND l.opt_out) AS descadastros
  FROM sdr_campanhas c
  LEFT JOIN sdr_fila f ON f.campanha_id = c.id
  LEFT JOIN sdr_leads l ON l.chave = f.chave
 WHERE c.conta_id = :conta {{onde}}
 GROUP BY c.id
 ORDER BY c.situacao = 'encerrada', c.id DESC
"""


def _linha(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["instancias"] = list(d["instancias"] or [])
    d["filtros"] = dict(d["filtros"] or {})
    return d


def listar(conta_id: int) -> list[dict[str, Any]]:
    with _engine().connect() as c:
        _confere_tabela(c)
        rs = c.execute(text(_SQL_LISTA.format(onde="")), {"conta": conta_id})
        return [_linha(r) for r in rs.mappings()]


def obter(conta_id: int, campanha_id: int) -> dict[str, Any] | None:
    with _engine().connect() as c:
        _confere_tabela(c)
        r = (
            c.execute(
                text(_SQL_LISTA.format(onde="AND c.id = :id")),
                {"conta": conta_id, "id": campanha_id},
            )
            .mappings()
            .first()
        )
        return _linha(r) if r else None


def _escreve(fn: Callable[[Any], T]) -> T:
    try:
        with _engine().begin() as c:
            _confere_tabela(c)
            return fn(c)
    except ProgrammingError as e:
        if "permission denied" in str(e).lower():
            raise SemPermissao() from e
        raise


def criar(conta_id: int, dados: dict[str, Any], por: str) -> int:
    def f(c: Any) -> int:
        return int(
            c.execute(
                text(
                    """INSERT INTO sdr_campanhas (conta_id, nome, filtros, instancias, oferta, criado_por)
                       VALUES (:conta, :nome, CAST(:filtros AS jsonb), CAST(:inst AS text[]), :oferta, :por)
                       RETURNING id"""
                ),
                _params(dados) | {"conta": conta_id, "por": por},
            ).scalar_one()
        )

    return _escreve(f)


def _params(dados: dict[str, Any]) -> dict[str, Any]:
    return {
        "nome": dados["nome"],
        "filtros": json.dumps(dados.get("filtros") or {}),
        "inst": list(dados.get("instancias") or []),
        "oferta": dados.get("oferta") or "",
    }


def alterar(conta_id: int, campanha_id: int, dados: dict[str, Any]) -> bool:
    """Muda nome, filtros, números e oferta. Os números novos valem também para os leads que
    ainda esperam na fila. Campanha encerrada não muda."""

    def f(c: Any) -> bool:
        atual = c.execute(
            text(
                "SELECT situacao FROM sdr_campanhas WHERE id = :id AND conta_id = :conta FOR UPDATE"
            ),
            {"id": campanha_id, "conta": conta_id},
        ).scalar()
        if atual is None:
            return False
        if atual == "encerrada":
            raise SituacaoInvalida("A campanha está encerrada.")
        p = _params(dados) | {"id": campanha_id}
        c.execute(
            text(
                """UPDATE sdr_campanhas
                      SET nome = :nome, filtros = CAST(:filtros AS jsonb), instancias = CAST(:inst AS text[]),
                          oferta = :oferta, atualizado_em = now()
                    WHERE id = :id"""
            ),
            p,
        )
        if p["inst"]:
            c.execute(
                text(
                    """UPDATE sdr_fila SET instancias = CAST(:inst AS text[])
                        WHERE campanha_id = :id AND status IN ('novo', 'pausado')"""
                ),
                p,
            )
        return True

    return bool(_escreve(f))


def somar(campanha_id: int, adicionados: int) -> None:
    """Depois de pôr leads na fila: soma no total e tira do rascunho."""

    def f(c: Any) -> None:
        c.execute(
            text(
                """UPDATE sdr_campanhas
                      SET total = total + :n, atualizado_em = now(),
                          situacao = CASE WHEN situacao = 'rascunho' THEN 'rodando' ELSE situacao END
                    WHERE id = :id"""
            ),
            {"id": campanha_id, "n": adicionados},
        )

    _escreve(f)


# situação atual permitida -> nova situação, e o que acontece com os leads que esperam
_MUDANCAS = {
    "pausar": (
        ("rodando",),
        "pausada",
        "UPDATE sdr_fila SET status = 'pausado' WHERE campanha_id = :id AND status = 'novo'",
    ),
    "retomar": (
        ("pausada",),
        "rodando",
        "UPDATE sdr_fila SET status = 'novo' WHERE campanha_id = :id AND status = 'pausado'",
    ),
    "encerrar": (
        ("rascunho", "rodando", "pausada"),
        "encerrada",
        "DELETE FROM sdr_fila WHERE campanha_id = :id AND status IN ('novo', 'pausado')",
    ),
}


def mudar(conta_id: int, campanha_id: int, acao: str) -> int | None:
    """pausar, retomar ou encerrar. Devolve quantos leads da fila mudaram (None = campanha não existe)."""
    de, para, sql_fila = _MUDANCAS[acao]

    def f(c: Any) -> int | None:
        atual = c.execute(
            text(
                "SELECT situacao FROM sdr_campanhas WHERE id = :id AND conta_id = :conta FOR UPDATE"
            ),
            {"id": campanha_id, "conta": conta_id},
        ).scalar()
        if atual is None:
            return None
        if atual not in de:
            raise SituacaoInvalida(f"Não dá para {acao} uma campanha {atual}.")
        n = c.execute(text(sql_fila), {"id": campanha_id}).rowcount
        c.execute(
            text(
                "UPDATE sdr_campanhas SET situacao = :s, atualizado_em = now() WHERE id = :id"
            ),
            {"s": para, "id": campanha_id},
        )
        return int(n or 0)

    return _escreve(f)
