"""Nota dos leads guardada em receita.notas, para a busca não calcular a nota de
1,4 milhão de empresas toda vez que abre.

A tabela tem uma linha por estabelecimento, com a nota de cada oferta
(nota_geral, nota_site...), o celular e a data de abertura, e um índice por
oferta na ordem da busca. Ela é refeita sozinha, em segundo plano, quando muda
algo que mexe na nota:
- a importação mensal (que termina com ANALYZE em receita.estabelecimentos);
- a lista de clientes atuais (receita.clientes_weap);
- as cidades atendidas (CIDADES_ATENDIDAS) ou o cálculo da nota no código.
Durante o recálculo a busca usa a tabela anterior. Se ainda não existe
nenhuma (primeira vez), calcula a nota na hora, como antes.
"""

import hashlib
import logging
import threading
import time

from sqlalchemy import text
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine

log = logging.getLogger(__name__)

TRAVA = 4243  # pg_advisory_lock: um só recálculo por vez, entre os processos
TRAVA_INDICES = 4244  # idem, para criar os índices da busca por nome e bairro
CHECAR_A_CADA = 60  # segundos

# Muda quando a tabela ganha colunas: força refazer. v2: uf, municipio e
# cnae_principal na própria tabela de notas, para a contagem e os filtros de
# estado, cidade e atividade não lerem receita.estabelecimentos (grande, sai do
# cache do banco e aí cada busca lia o disco).
# v3: índices que já trazem o celular (a contagem por estado, cidade ou
# atividade lê só o índice) e VACUUM antes de trocar a tabela (sem ele o banco
# ainda abre a tabela para cada linha do índice).
VERSAO_TABELA = "v3"
COLUNAS_FILTRO = ("uf", "municipio", "cnae_principal")

_estado: dict[str, float | bool] = {
    "pronta": False,
    "com_filtros": False,
    "checado": 0.0,
    "sem_acento": False,
    "sem_acento_checado": 0.0,
}
_rodando = threading.Lock()
_criando_indices = threading.Lock()

# Busca por nome e bairro sem acento. unaccent() não pode ir num índice (não é
# IMMUTABLE), então a busca usa receita.sem_acento, que pode, com estes índices
# de trigramas. Criados sozinhos, em segundo plano, sem travar a tabela.
SEM_ACENTO = """CREATE FUNCTION receita.sem_acento(t text) RETURNS text
  LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
  AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, t) $$"""
INDICES = {
    "est_fantasia_sa_idx": "receita.estabelecimentos USING gin (receita.sem_acento(nome_fantasia) gin_trgm_ops)",
    "est_bairro_sa_idx": "receita.estabelecimentos USING gin (receita.sem_acento(bairro) gin_trgm_ops)",
    "emp_razao_sa_idx": "receita.empresas USING gin (receita.sem_acento(razao_social) gin_trgm_ops)",
}


def _indices_prontos(s: Session) -> bool:
    """A função sem_acento existe e os índices dela estão prontos (válidos)."""
    return bool(
        s.execute(
            text(
                """SELECT to_regprocedure('receita.sem_acento(text)') IS NOT NULL
                      AND (SELECT count(*) FROM pg_index i
                             JOIN pg_class c ON c.oid = i.indexrelid
                             JOIN pg_namespace n ON n.oid = c.relnamespace
                            WHERE n.nspname = 'receita' AND c.relname = ANY(:nomes)
                              AND i.indisvalid) = :qtd"""
            ),
            {"nomes": list(INDICES), "qtd": len(INDICES)},
        ).scalar()
    )


def tem_sem_acento(s: Session) -> bool:
    """A busca por nome e bairro pode usar receita.sem_acento (e os índices dela)?
    Se ainda não, começa a criar em segundo plano e a busca usa unaccent()."""
    agora = time.monotonic()
    if agora - _estado["sem_acento_checado"] > CHECAR_A_CADA:
        try:
            _estado["sem_acento"] = _indices_prontos(s)
        except Exception:
            log.exception("não deu para conferir os índices da busca")
            s.rollback()
            _estado["sem_acento"] = False
        _estado["sem_acento_checado"] = agora
        if not _estado["sem_acento"]:
            _criar_indices_em_segundo_plano()
    return bool(_estado["sem_acento"])


def _criar_indices_em_segundo_plano() -> None:
    if _criando_indices.locked():
        return
    threading.Thread(target=_criar_indices_seguro, daemon=True).start()


def _criar_indices_seguro() -> None:
    if not _criando_indices.acquire(blocking=False):
        return
    try:
        criar_indices()
    except Exception:
        log.exception("criação dos índices da busca falhou")
    finally:
        _criando_indices.release()


def criar_indices() -> bool:
    """Cria receita.sem_acento e os índices dela (CONCURRENTLY: a busca e a
    importação seguem funcionando). Devolve False se outro processo já está criando."""
    with engine.connect() as c:
        c = c.execution_options(isolation_level="AUTOCOMMIT")
        if not c.execute(
            text("SELECT pg_try_advisory_lock(:t)"), {"t": TRAVA_INDICES}
        ).scalar():
            return False
        try:
            inicio = time.monotonic()
            if not c.execute(
                text("SELECT to_regprocedure('receita.sem_acento(text)') IS NOT NULL")
            ).scalar():
                c.execute(text(SEM_ACENTO))
            for nome, alvo in INDICES.items():
                invalido = c.execute(
                    text(
                        """SELECT NOT i.indisvalid FROM pg_index i
                             JOIN pg_class x ON x.oid = i.indexrelid
                             JOIN pg_namespace n ON n.oid = x.relnamespace
                            WHERE n.nspname = 'receita' AND x.relname = :n"""
                    ),
                    {"n": nome},
                ).scalar()
                if invalido:  # sobra de uma criação interrompida
                    c.execute(text(f"DROP INDEX CONCURRENTLY IF EXISTS receita.{nome}"))
                c.execute(
                    text(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {nome} ON {alvo}")
                )
            _estado["sem_acento_checado"] = 0.0
            log.info("índices da busca prontos em %.0f s", time.monotonic() - inicio)
            return True
        finally:
            c.execute(text("SELECT pg_advisory_unlock(:t)"), {"t": TRAVA_INDICES})


def _marca(s: Session) -> str:
    """O que, se mudar, muda a nota."""
    from app.leads import repo

    base = s.execute(
        text(
            """SELECT coalesce((SELECT last_analyze::text FROM pg_stat_user_tables
                                 WHERE schemaname = 'receita' AND relname = 'estabelecimentos'), '')
                   || '|' ||
                   coalesce((SELECT md5(string_agg(coalesce(cnpj, '') || ':' || array_to_string(ofertas, ','),
                                                   ';' ORDER BY nome, cnpj))
                               FROM receita.clientes_weap), '')"""
        )
    ).scalar_one()
    codigo = (
        repo._nota_expr()
        + repr(sorted(repo.OFERTAS))
        + settings.CIDADES_ATENDIDAS
        + VERSAO_TABELA
    )
    return hashlib.md5((base + "|" + codigo).encode()).hexdigest()


def _existe(s: Session) -> bool:
    return bool(
        s.execute(
            text(
                "SELECT to_regclass('receita.notas') IS NOT NULL "
                "AND to_regclass('receita.notas_info') IS NOT NULL"
            )
        ).scalar()
    )


def _tem_colunas_filtro(s: Session) -> bool:
    return (
        s.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema = 'receita' AND table_name = 'notas' "
                "AND column_name = ANY(:c)"
            ),
            {"c": list(COLUNAS_FILTRO)},
        ).scalar()
        == len(COLUNAS_FILTRO)
    )


def com_filtros() -> bool:
    """A tabela de notas já tem uf, municipio e cnae_principal (ver coluna())."""
    return bool(_estado["pronta"] and _estado["com_filtros"])


def _em_dia(s: Session) -> bool:
    ok = s.execute(
        text(
            "SELECT to_regclass('receita.notas') IS NOT NULL "
            "AND to_regclass('receita.notas_info') IS NOT NULL"
        )
    ).scalar()
    if not ok:
        return False
    feita = s.execute(
        text("SELECT marca FROM receita.notas_info WHERE id = 1")
    ).scalar()
    return feita == _marca(s)


def coluna(s: Session, oferta: str) -> str | None:
    """Coluna da nota da oferta em receita.notas, ou None se a tabela ainda não
    existe. Se ela não está em dia, começa o recálculo em segundo plano."""
    agora = time.monotonic()
    if agora - _estado["checado"] > CHECAR_A_CADA:
        em_dia = False
        try:
            _estado["pronta"] = _existe(s)
            _estado["com_filtros"] = bool(_estado["pronta"]) and _tem_colunas_filtro(s)
            em_dia = bool(_estado["pronta"]) and _em_dia(s)
        except Exception:
            log.exception("não deu para conferir a tabela de notas")
            s.rollback()
            _estado["pronta"] = False
        _estado["checado"] = agora
        if not em_dia:
            em_segundo_plano()
        # índices da busca por nome e bairro: cria logo, sem esperar a 1ª busca por nome
        tem_sem_acento(s)
    return f"nota_{oferta}" if _estado["pronta"] else None


def em_segundo_plano() -> None:
    if _rodando.locked():
        return
    threading.Thread(target=_recalcular_seguro, daemon=True).start()


def _recalcular_seguro() -> None:
    if not _rodando.acquire(blocking=False):
        return
    try:
        recalcular()
    except Exception:
        log.exception("recálculo das notas falhou")
    finally:
        _rodando.release()


def recalcular() -> bool:
    """Refaz receita.notas. Devolve False se outro processo já está refazendo."""
    from app.leads import repo

    with Session(engine) as s:
        if not s.execute(
            text("SELECT pg_try_advisory_lock(:t)"), {"t": TRAVA}
        ).scalar():
            return False
        try:
            inicio = time.monotonic()
            if _em_dia(s):
                return True
            marca = _marca(s)
            p: dict[str, object] = {"atende_cod": repo._atende(s)}
            for o in repo.OFERTAS:
                p |= repo._perfil(s, o, f"_{o}")
            notas = ",\n".join(
                f"({repo._nota_expr(f'_{o}')})::smallint AS nota_{o}"
                for o in repo.OFERTAS
            )
            s.execute(text("DROP TABLE IF EXISTS receita.notas_nova"))
            s.execute(
                text(
                    f"""CREATE TABLE receita.notas_nova AS
                        SELECT e.cnpj, e.data_abertura, x.cel AS celular,
                               e.uf, e.municipio, e.cnae_principal,
                               {notas.replace(repo.CELULAR, "x.cel")}
                          FROM receita.estabelecimentos e
                          JOIN receita.empresas emp ON emp.cnpj_basico = e.cnpj_basico
                          CROSS JOIN LATERAL (SELECT {repo.CELULAR} AS cel) x"""
                ),
                p,
            )
            sufixo = str(int(time.time()))
            s.execute(
                text(
                    f"CREATE UNIQUE INDEX notas_cnpj_{sufixo} ON receita.notas_nova (cnpj)"
                )
            )
            for o in repo.OFERTAS:
                s.execute(
                    text(
                        f"CREATE INDEX notas_{o}_{sufixo} ON receita.notas_nova "
                        f"(nota_{o} DESC, data_abertura DESC NULLS LAST, cnpj)"
                    )
                )
            s.execute(
                text(
                    f"CREATE INDEX notas_cidade_{sufixo} ON receita.notas_nova "
                    "(uf, municipio, cnae_principal) INCLUDE (celular)"
                )
            )
            s.execute(
                text(
                    f"CREATE INDEX notas_cnae_{sufixo} ON receita.notas_nova "
                    "(cnae_principal) INCLUDE (uf, municipio, celular)"
                )
            )
            s.commit()
            # VACUUM não roda dentro de transação: conexão à parte
            with engine.connect() as c:
                c.execution_options(isolation_level="AUTOCOMMIT").execute(
                    text("VACUUM (ANALYZE) receita.notas_nova")
                )
            # troca a tabela velha pela nova de uma vez
            s.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS receita.notas_info "
                    "(id int PRIMARY KEY, marca text NOT NULL, feito_em timestamptz NOT NULL)"
                )
            )
            s.execute(text("DROP TABLE IF EXISTS receita.notas"))
            s.execute(text("ALTER TABLE receita.notas_nova RENAME TO notas"))
            s.execute(
                text(
                    "INSERT INTO receita.notas_info VALUES (1, :m, now()) "
                    "ON CONFLICT (id) DO UPDATE SET marca = :m, feito_em = now()"
                ),
                {"m": marca},
            )
            s.commit()
            _estado["checado"] = 0.0
            log.info("notas recalculadas em %.0f s", time.monotonic() - inicio)
            return True
        finally:
            s.rollback()
            s.execute(text("SELECT pg_advisory_unlock(:t)"), {"t": TRAVA})
            s.commit()
