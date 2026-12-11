"""Consultas na base da Receita (schema receita) e a nota de cada lead.

A nota (0 a 100) mede o quanto a empresa se parece com quem já comprou a oferta
escolhida (view receita.perfil_oferta, montada a partir de receita.clientes_weap).
"""

import logging
import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import ProgrammingError
from sqlmodel import Session

from app.core.config import settings
from app.leads import notas, texto

log = logging.getLogger(__name__)

LIMITE_PLANILHA = 3000  # quem não tem exporta_tudo e o mandar para o disparo
LOTE_PLANILHA = 5000  # linhas lidas do banco por vez na planilha
POR_PAGINA = 50

# Pesos da nota. Somam 100.
PESOS = {
    "regiao": 25,  # mesma cidade dos clientes, ou região onde a Weap atende
    "dono": 20,  # 1 a 3 sócios: quem atende é quem decide
    "celular": 20,  # dá para chamar no WhatsApp
    "ramo": 15,  # mesmo ramo (divisão do CNAE) de algum cliente
    "porte": 10,  # mesmo porte de algum cliente
    "email": 5,
    "idade": 5,  # idade dentro da faixa dos clientes
}

MOTIVOS = {
    "regiao": "região onde a Weap já atende",
    "dono": "dono decide (1 a 3 sócios)",
    "celular": "tem celular (WhatsApp)",
    "ramo": "mesmo ramo de clientes atuais",
    "porte": "mesmo porte de clientes atuais",
    "email": "tem e-mail",
    "idade": "idade parecida com a dos clientes",
}

OFERTAS = {
    "geral": "Todos os serviços",
    "site": "Site",
    "redes": "Redes sociais",
    "sdr": "Automação SDR / WhatsApp",
    "simplestv": "SimplesTV (painel)",
    "manutencao": "Manutenção e serviços técnicos",
    "blog": "Blog com IA",
    "sistema": "Sistemas",
}


@dataclass
class Filtros:
    oferta: str = "geral"
    nicho: str = ""
    secundario: bool = False
    uf: str = ""
    cidade: str = ""
    bairro: str = ""
    nome: str = ""
    porte: list[str] = field(default_factory=list)
    capital_min: float | None = None
    capital_max: float | None = None
    anos_min: int | None = None
    anos_max: int | None = None
    celular: bool = True
    email: bool = False
    socio: bool = False
    nota_min: int | None = None
    esconder_disparo: bool = False
    cnpj: str = (
        ""  # só dígitos: 14 = um CNPJ, 8 = todas as filiais, outro = começo do CNPJ
    )
    cnae: list[str] = field(default_factory=list)  # códigos de 7 dígitos
    cnae_em: str = "principal"  # principal | secundario | ambos
    # (incluir, excluir) dos números cujo disparo conta como "no disparo" (contas.fila).
    # None = de todos os números.
    disparo_de: tuple[list[str] | None, list[str] | None] | None = None


CNAE_EM = ("principal", "secundario", "ambos")


def so_digitos(v: str) -> str:
    return re.sub(r"\D", "", v or "")


def _so_cnpj(f: Filtros) -> Filtros:
    """Com CNPJ, os outros filtros saem: a ideia é achar aquela empresa."""
    if not f.cnpj:
        return f
    return Filtros(oferta=f.oferta, cnpj=f.cnpj, celular=False, disparo_de=f.disparo_de)


CELULAR = "(receita.celular(e.telefone1) OR receita.celular(e.telefone2))"


def _where(f: Filtros, s: Session) -> tuple[str, dict[str, Any]]:
    w: list[str] = []
    p: dict[str, Any] = {}
    if cnpj := so_digitos(f.cnpj):
        if len(cnpj) == 14:
            w.append("e.cnpj = :cnpj")
            p["cnpj"] = cnpj
        elif len(cnpj) == 8:
            w.append("e.cnpj_basico = :cnpj")
            p["cnpj"] = cnpj
        else:
            w.append("e.cnpj LIKE :cnpj")
            p["cnpj"] = f"{cnpj[:14]}%"
    cnaes = [c for c in dict.fromkeys(so_digitos(x) for x in f.cnae) if len(c) == 7]
    if f.cnae:
        p["cnae"] = cnaes or ["0"]
        principal = "e.cnae_principal = ANY(CAST(:cnae AS text[]))"
        secundaria = "e.cnaes_secundarios && CAST(:cnae AS text[])"
        em = f.cnae_em if f.cnae_em in CNAE_EM else "principal"
        w.append(
            {
                "principal": principal,
                "secundario": secundaria,
                "ambos": f"({principal} OR {secundaria})",
            }[em]
        )
    if f.nicho:
        cnaes = [
            r[0]
            for r in s.execute(
                text("SELECT cnae FROM receita.nicho_cnaes WHERE nicho = :n"),
                {"n": f.nicho},
            )
        ] or ["0"]
        p["cnaes"] = cnaes
        w.append(
            "(e.cnae_principal = ANY(:cnaes) OR e.cnaes_secundarios && CAST(:cnaes AS text[]))"
            if f.secundario
            else "e.cnae_principal = ANY(:cnaes)"
        )
    if f.uf:
        w.append("e.uf = :uf")
        p["uf"] = f.uf
    if f.cidade:
        w.append("e.municipio = :cidade")
        p["cidade"] = f.cidade
    if f.bairro:
        if notas.tem_sem_acento(s):
            # receita.sem_acento tem índice de trigramas: não lê a tabela toda
            w.append("receita.sem_acento(e.bairro) ILIKE receita.sem_acento(:bairro)")
        else:
            w.append("unaccent(e.bairro) ILIKE unaccent(:bairro)")
        p["bairro"] = f"%{f.bairro}%"
    if f.nome:
        if notas.tem_sem_acento(s):
            # cada lado usa o índice da sua tabela (um OR entre as duas tabelas lia tudo)
            w.append(
                "(e.cnpj IN (SELECT x.cnpj FROM receita.estabelecimentos x"
                " WHERE receita.sem_acento(x.nome_fantasia) ILIKE receita.sem_acento(:nome))"
                " OR e.cnpj_basico IN (SELECT y.cnpj_basico FROM receita.empresas y"
                " WHERE receita.sem_acento(y.razao_social) ILIKE receita.sem_acento(:nome)))"
            )
        else:
            w.append(
                "(unaccent(e.nome_fantasia) ILIKE unaccent(:nome) OR unaccent(emp.razao_social) ILIKE unaccent(:nome))"
            )
        p["nome"] = f"%{f.nome}%"
    faixas = {
        "mei": "coalesce(si.mei, false)",
        "me": "(emp.porte = '01' AND NOT coalesce(si.mei, false))",
        "epp": "emp.porte = '03'",
        "media": "(emp.porte = '05' AND coalesce(emp.capital_social, 0) <= :cap_grande)",
        "grande": "(emp.porte = '05' AND emp.capital_social > :cap_grande)",
    }
    escolhidas = [faixas[x] for x in dict.fromkeys(f.porte) if x in faixas]
    if escolhidas:
        w.append("(" + " OR ".join(escolhidas) + ")")
        if any(x in ("media", "grande") for x in f.porte):
            p["cap_grande"] = texto.CAPITAL_GRANDE
    if f.capital_min is not None:
        w.append("coalesce(emp.capital_social, 0) >= :cmin")
        p["cmin"] = f.capital_min
    if f.capital_max is not None:
        w.append("coalesce(emp.capital_social, 0) <= :cmax")
        p["cmax"] = f.capital_max
    if f.anos_min is not None:
        w.append("e.data_abertura <= current_date - make_interval(years => :amin)")
        p["amin"] = max(0, f.anos_min)
    if f.anos_max is not None:
        w.append("e.data_abertura >= current_date - make_interval(years => :amax)")
        p["amax"] = max(0, f.anos_max)
    if f.celular:
        w.append(CELULAR)
    if f.email:
        w.append("e.email LIKE '%@%'")
    if f.socio:
        w.append(
            "EXISTS (SELECT 1 FROM receita.socios so WHERE so.cnpj_basico = e.cnpj_basico AND so.tipo = '2')"
        )
    return (" AND ".join(w) or "true"), p


def _partes(suf: str = "") -> dict[str, str]:
    """Condições de cada critério da nota. O perfil da oferta vem por parâmetro
    (:mun, :div, :por, :amin, :amax, com o sufixo da oferta) e :atende_cod são os
    códigos das cidades onde a Weap atende."""
    return {
        "regiao": f"(e.municipio = ANY(CAST(:mun{suf} AS text[])) OR e.municipio = ANY(CAST(:atende_cod AS text[])))",
        "dono": "coalesce(emp.n_socios, 0) BETWEEN 1 AND 3",
        "celular": CELULAR,
        "ramo": f"left(e.cnae_principal, 2) = ANY(CAST(:div{suf} AS text[]))",
        "porte": f"emp.porte = ANY(CAST(:por{suf} AS text[]))",
        "email": "coalesce(e.email, '') LIKE '%@%'",
        "idade": f"extract(year FROM age(current_date, e.data_abertura)) BETWEEN CAST(:amin{suf} AS int) AND CAST(:amax{suf} AS int)",
    }


def _nota_expr(suf: str = "") -> str:
    return " + ".join(
        f"(CASE WHEN {c} THEN {PESOS[k]} ELSE 0 END)" for k, c in _partes(suf).items()
    )


def _motivos_expr(suf: str = "") -> str:
    motivos = ", ".join(
        f"CASE WHEN {c} THEN '{k}' END" for k, c in _partes(suf).items()
    )
    return f"array_remove(ARRAY[{motivos}], NULL)"


COLUNAS = """
  SELECT e.cnpj, e.cnpj_basico,
         coalesce(nullif(e.nome_fantasia, ''), emp.razao_social) AS nome,
         emp.razao_social, emp.porte, emp.capital_social, coalesce(emp.n_socios, 0) AS n_socios,
         coalesce(si.mei, false) AS mei, coalesce(si.simples, false) AS simples,
         e.data_abertura, e.cnae_principal, c.descricao AS atividade,
         e.logradouro, e.numero, e.complemento, e.bairro, e.cep,
         cid.nome AS cidade, e.uf, e.telefone1, e.telefone2, e.email,
         (SELECT s.nome FROM receita.socios s
           WHERE s.cnpj_basico = e.cnpj_basico AND s.tipo = '2'
           ORDER BY (s.qualificacao IN ('49','05','16')) DESC, s.data_entrada LIMIT 1) AS decisor,
"""

JUNTA = """
    JOIN receita.empresas emp ON emp.cnpj_basico = e.cnpj_basico
    LEFT JOIN receita.simples si ON si.cnpj_basico = e.cnpj_basico
    LEFT JOIN receita.cnaes c ON c.codigo = e.cnae_principal
    LEFT JOIN receita.cidades cid ON cid.municipio = e.municipio
"""

# nota calculada na hora (sem a tabela receita.notas)
SELECT = f"""{COLUNAS}
         ({_nota_expr()}) AS nota, {_motivos_expr()} AS motivos
    FROM receita.estabelecimentos e {JUNTA}"""


def _select_notas(col: str) -> str:
    """Mesmas colunas, com a nota já guardada em receita.notas (ver notas.py)."""
    return f"""{COLUNAS}
         n.{col} AS nota, {_motivos_expr()} AS motivos
    FROM receita.notas n
    JOIN receita.estabelecimentos e ON e.cnpj = n.cnpj {JUNTA}"""


def _atende(s: Session) -> list[str]:
    nomes = [
        c.strip().upper() for c in settings.CIDADES_ATENDIDAS.split(",") if c.strip()
    ]
    return [
        r[0]
        for r in s.execute(
            text("SELECT codigo FROM receita.municipios WHERE nome = ANY(:n)"),
            {"n": nomes},
        )
    ]


def _perfil(s: Session, oferta: str, suf: str = "") -> dict[str, Any]:
    r = (
        s.execute(
            text(
                "SELECT municipios, divisoes, portes, anos_min, anos_max "
                "FROM receita.perfil_oferta WHERE oferta = :o"
            ),
            {"o": oferta},
        )
        .mappings()
        .first()
    )
    return {
        f"mun{suf}": list(r["municipios"] or []) if r else [],
        f"div{suf}": list(r["divisoes"] or []) if r else [],
        f"por{suf}": list(r["portes"] or []) if r else [],
        f"amin{suf}": r["anos_min"] if r else None,
        f"amax{suf}": r["anos_max"] if r else None,
    }


def _oferta(f: Filtros) -> str:
    return f.oferta if f.oferta in OFERTAS else "geral"


def _params_base(f: Filtros, s: Session) -> dict[str, Any]:
    return _perfil(s, _oferta(f)) | {"atende_cod": _atende(s)}


def _linha(r: dict[str, Any], no_disparo: set[str]) -> dict[str, Any]:
    zap = texto.whatsapp(r["telefone1"], r["telefone2"])
    chaves = {texto.chave(r["telefone1"]), texto.chave(r["telefone2"])} - {None}
    return {
        "cnpj": r["cnpj"],
        "nome": texto.nome_bonito(r["nome"]),
        "razao_social": texto.nome_bonito(r["razao_social"]),
        "atividade": r["atividade"] or "",
        "cnae": r["cnae_principal"],
        "porte": texto.FAIXAS.get(
            texto.faixa(r["porte"], r["mei"], r["capital_social"]), "Não informado"
        ),
        "simples": bool(r["simples"]),
        "capital_social": float(r["capital_social"] or 0),
        "anos": texto.anos(r["data_abertura"]),
        "bairro": texto.nome_bonito(r["bairro"]),
        "cidade": texto.nome_bonito(r["cidade"]),
        "uf": r["uf"],
        "endereco": texto.endereco(r),
        "telefone1": texto.fone_bonito(r["telefone1"]),
        "telefone2": texto.fone_bonito(r["telefone2"]),
        "whatsapp": zap,
        "email": r["email"] or "",
        "decisor": texto.nome_bonito(r["decisor"]),
        "n_socios": r["n_socios"],
        "nota": int(r["nota"]),
        "motivos": [MOTIVOS[m] for m in r["motivos"]],
        "no_disparo": bool(chaves & no_disparo),
    }


@lru_cache(maxsize=1)
def _engine_agente() -> Engine | None:
    if not settings.AGENTE_DB_URL:
        return None
    # no máximo 4 conexões por processo (2 processos): o usuário leads_crm tem limite no banco do agente
    return create_engine(
        settings.AGENTE_DB_URL, pool_pre_ping=True, pool_size=2, max_overflow=2
    )


def chaves_no_disparo(
    chaves: set[str],
    disparo_de: tuple[list[str] | None, list[str] | None] | None = None,
) -> set[str]:
    """Quais telefones já estão no banco do agente (weap_sdr): contatados ou na fila do disparo.
    `disparo_de` (incluir, excluir): só o disparo desses números conta (a conta não vê o
    disparo das outras). O descadastro vale para todos. Sem conexão, devolve vazio."""
    eng = _engine_agente()
    if not eng or not chaves:
        return set()
    incluir, excluir = disparo_de or (None, None)
    try:
        with eng.connect() as c:
            k: dict[str, Any] = {"k": list(chaves)}
            lista = incluir if incluir is not None else excluir
            onde_lead = "TRUE"
            if lista is not None:
                cond = "coalesce(instancia = ANY(:fi), false)"
                onde_lead = cond if incluir is not None else f"NOT {cond}"
            achou = {
                r[0]
                for r in c.execute(
                    text(
                        f"SELECT chave FROM sdr_leads WHERE chave = ANY(:k) AND {onde_lead}"
                    ),
                    k | ({"fi": lista} if lista is not None else {}),
                )
            }
            for tabela in ("sdr_fila", "sdr_descadastro"):
                if c.execute(
                    text("SELECT to_regclass(:t) IS NOT NULL"), {"t": tabela}
                ).scalar():
                    onde, params = (
                        filtro_fila(c, incluir, excluir)
                        if tabela == "sdr_fila"
                        else ("TRUE", {})
                    )
                    achou |= {
                        r[0]
                        for r in c.execute(
                            text(
                                f"SELECT chave FROM {tabela} WHERE chave = ANY(:k) AND {onde}"
                            ),
                            k | params,
                        )
                    }
            return achou
    except Exception:  # banco do agente fora do ar não pode derrubar a busca
        log.exception("Falha ao consultar o banco do agente")
        return set()


class SemBancoDoAgente(RuntimeError):
    """O CRM não está ligado ao banco do agente (AGENTE_DB_URL vazio)."""


def _fila_tem(c: Any, coluna: str) -> bool:
    return bool(
        c.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'sdr_fila' AND column_name = :col "
                "AND table_schema = current_schema())"
            ),
            {"col": coluna},
        ).scalar()
    )


def _fila_tem_uf(c: Any) -> bool:
    return _fila_tem(c, "uf")


class SemEscolhaDeNumeros(RuntimeError):
    """O banco do agente ainda não guarda os números escolhidos (sdr_fila.instancias)."""


class NumeroDesconhecido(ValueError):
    """Número (instância) que não está em sdr_instancias."""


def numeros() -> list[dict[str, Any]] | None:
    """Números de WhatsApp do disparo (sdr_instancias). None se o banco do agente não estiver ligado."""
    eng = _engine_agente()
    if not eng:
        return None
    try:
        with eng.connect() as c:
            rs = c.execute(
                text(
                    "SELECT instancia, numero, responsavel_nome, responsavel_whatsapp, cidade, ativo, "
                    "coalesce(to_jsonb(i) -> 'ufs', 'null') AS ufs "
                    "FROM sdr_instancias i ORDER BY NOT ativo, instancia"
                )
            ).mappings()
            return [
                {
                    "instancia": r["instancia"],
                    "numero": r["numero"] or "",
                    "responsavel": r["responsavel_nome"] or "",
                    "aviso": r["responsavel_whatsapp"] or "",
                    "cidade": r["cidade"] or "",
                    "ativo": bool(r["ativo"]),
                    "ufs": list(r["ufs"] or []),
                }
                for r in rs
            ]
    except Exception:
        log.exception("Falha ao ler os números do disparo")
        return None


def disparo_dos_clientes() -> dict[str, dict[str, Any]]:
    """Travas do disparo de cada número de cliente: enviados hoje, limite de hoje (aquecimento),
    e pausa automática. Vazio sem o SQL
    n8n/atualizacao-disparo-clientes ou sem o banco do agente."""
    eng = _engine_agente()
    if not eng:
        return {}
    try:
        with eng.connect() as c:
            if not c.execute(
                text("SELECT to_regprocedure('sdr_limite_hoje(text)') IS NOT NULL")
            ).scalar():
                return {}
            rs = c.execute(
                text(
                    """SELECT instancia, sdr_enviados_hoje(instancia) AS enviados_hoje,
                              sdr_limite_hoje(instancia) AS limite_hoje,
                              coalesce(pausado_motivo, '') AS pausado
                         FROM sdr_instancias WHERE conta_id IS NOT NULL"""
                )
            ).mappings()
            return {r["instancia"]: dict(r) for r in rs}
    except Exception:
        log.exception("Falha ao ler as travas do disparo")
        return {}


def retomar_disparo(instancia: str) -> bool:
    """Tira a pausa automática do número. False se ele não estava pausado."""
    eng = _engine_agente()
    if not eng:
        raise SemBancoDoAgente()
    with eng.begin() as c:
        r = c.execute(
            text(
                """UPDATE sdr_instancias SET pausado_em = NULL, pausado_motivo = NULL
                    WHERE instancia = :i AND pausado_em IS NOT NULL"""
            ),
            {"i": instancia},
        )
        return bool(r.rowcount)


MOTIVO_ASSINATURA = "assinatura em atraso ou encerrada"


def trava_por_assinatura(conta_id: int, travar: bool) -> int:
    """Pausa (ou tira a pausa) do disparo de todos os números da conta por causa da assinatura.
    Não mexe em número pausado por outro motivo (descadastro, bloqueio)."""
    eng = _engine_agente()
    if not eng:
        return 0
    with eng.begin() as c:
        if travar:
            r = c.execute(
                text(
                    """UPDATE sdr_instancias SET pausado_em = now(), pausado_motivo = :m
                        WHERE conta_id = :id AND pausado_em IS NULL"""
                ),
                {"id": conta_id, "m": MOTIVO_ASSINATURA},
            )
        else:
            r = c.execute(
                text(
                    """UPDATE sdr_instancias SET pausado_em = NULL, pausado_motivo = NULL
                        WHERE conta_id = :id AND pausado_motivo = :m"""
                ),
                {"id": conta_id, "m": MOTIVO_ASSINATURA},
            )
        return int(r.rowcount or 0)


class SemPermissaoNosNumeros(RuntimeError):
    """O usuário do CRM ainda não pode mudar sdr_instancias (falta o SQL da tela de números)."""


class NumeroJaExiste(ValueError):
    """Já existe um número com essa instância."""


def salvar_numero(dados: dict[str, Any], novo: bool) -> bool:
    """Cadastra (novo=True) ou altera um número em sdr_instancias.
    Devolve False se for alteração de um número que não existe."""
    eng = _engine_agente()
    if not eng:
        raise SemBancoDoAgente()
    p = {
        "instancia": dados["instancia"],
        "numero": dados["numero"] or None,
        "resp": dados["responsavel"],
        "aviso": dados["aviso"],
        "cidade": dados["cidade"] or None,
        "ufs": dados["ufs"] or None,
        "ativo": dados["ativo"],
    }
    try:
        with eng.begin() as c:
            if novo:
                r = c.execute(
                    text(
                        """INSERT INTO sdr_instancias (instancia, numero, responsavel_nome,
                                    responsavel_whatsapp, tipo, cidade, ufs, ativo)
                           VALUES (:instancia, :numero, :resp, :aviso, 'prospeccao', :cidade,
                                   CAST(:ufs AS text[]), :ativo)
                           ON CONFLICT (instancia) DO NOTHING"""
                    ),
                    p,
                )
                if not r.rowcount:
                    raise NumeroJaExiste(dados["instancia"])
                return True
            r = c.execute(
                text(
                    """UPDATE sdr_instancias
                          SET numero = :numero, responsavel_nome = :resp,
                              responsavel_whatsapp = :aviso, cidade = :cidade,
                              ufs = CAST(:ufs AS text[]), ativo = :ativo
                        WHERE instancia = :instancia"""
                ),
                p,
            )
            return bool(r.rowcount)
    except ProgrammingError as e:
        if "permission denied" in str(e).lower():
            raise SemPermissaoNosNumeros() from e
        raise


def apagar_numero(instancia: str, antes_de_gravar: Callable[[], None]) -> bool:
    """Apaga o número de sdr_instancias. `antes_de_gravar` roda depois do DELETE e antes do commit
    (apaga na Evolution): se ele falhar, o número fica no banco. Devolve False se não existia."""
    eng = _engine_agente()
    if not eng:
        raise SemBancoDoAgente()
    try:
        with eng.begin() as c:
            r = c.execute(
                text("DELETE FROM sdr_instancias WHERE instancia = :i"),
                {"i": instancia},
            )
            if not r.rowcount:
                return False
            antes_de_gravar()
            return True
    except ProgrammingError as e:
        if "permission denied" in str(e).lower():
            raise SemPermissaoNosNumeros() from e
        raise


def mandar_para_fila(
    linhas: list[dict[str, Any]],
    criado_por: str,
    instancias: list[str] | None = None,
    campanha_id: int | None = None,
    pausado: bool = False,
) -> dict[str, Any]:
    """Coloca os leads na fila do disparo (sdr_fila). Quem já está no disparo ou na fila fica de fora.
    Devolve as contagens e, em "cnpjs", os CNPJs que entraram (para cobrar os créditos).

    `instancias`: números escolhidos para esta lista (só eles disparam); vazio = automático por estado.
    `campanha_id`: campanha dos leads (sdr_fila.campanha_id); `pausado`: a campanha está pausada,
    os leads entram esperando a retomada.
    """
    eng = _engine_agente()
    if not eng:
        raise SemBancoDoAgente()
    instancias = list(dict.fromkeys(i for i in (instancias or []) if i))
    if instancias:
        with eng.connect() as c:
            if not _fila_tem(c, "instancias"):
                raise SemEscolhaDeNumeros()
            conhecidas = {
                r[0]
                for r in c.execute(
                    text(
                        "SELECT instancia FROM sdr_instancias WHERE instancia = ANY(:i)"
                    ),
                    {"i": instancias},
                )
            }
        if faltam := [i for i in instancias if i not in conhecidas]:
            raise NumeroDesconhecido(", ".join(faltam))
    sem_zap = sum(1 for r in linhas if not r["whatsapp"])
    ja = sum(1 for r in linhas if r["whatsapp"] and r["no_disparo"])
    novos = [r for r in linhas if r["whatsapp"] and not r["no_disparo"]]
    adicionados = 0
    cnpjs: list[str] = []
    if novos:
        with eng.begin() as c:
            # o estado (uf) só é gravado depois que a coluna existir no banco do agente
            # (n8n/atualizacao-atendimento-por-estado); antes disso a fila segue como era
            com_uf = _fila_tem_uf(c)
            col_uf, val_uf = (", uf", ", nullif(u, '')") if com_uf else ("", "")
            if instancias:
                col_uf += ", instancias"
                val_uf += ", CAST(:inst AS text[])"
            if campanha_id is not None:
                col_uf += ", campanha_id, status"
                val_uf += ", :camp, :st"
            rs = c.execute(
                text(
                    f"""INSERT INTO sdr_fila (chave, telefone, nome_empresa, endereco, cidade, especialidades,
                                            decisor, email, cnpj, nota, origem, criado_por{col_uf})
                       SELECT sdr_chave(t), t || '@s.whatsapp.net', n, en, ci, es, de, em, cn, no, 'receita', :por{val_uf}
                         FROM unnest(CAST(:t AS text[]), CAST(:n AS text[]), CAST(:en AS text[]),
                                     CAST(:ci AS text[]), CAST(:es AS text[]), CAST(:de AS text[]),
                                     CAST(:em AS text[]), CAST(:cn AS text[]), CAST(:no AS int[]),
                                     CAST(:u AS text[]))
                              AS x(t, n, en, ci, es, de, em, cn, no, u)
                        WHERE sdr_chave(t) IS NOT NULL
                       ON CONFLICT (chave) DO NOTHING
                       RETURNING cnpj"""
                ),
                {
                    "t": ["55" + r["whatsapp"] for r in novos],
                    "n": [r["nome"] for r in novos],
                    "en": [r["endereco"] for r in novos],
                    "ci": [r["cidade"] for r in novos],
                    "es": [r["atividade"] for r in novos],
                    "de": [r["decisor"] for r in novos],
                    "em": [r["email"] for r in novos],
                    "cn": [r["cnpj"] for r in novos],
                    "no": [r["nota"] for r in novos],
                    "u": [r.get("uf") or "" for r in novos],
                    "inst": instancias,
                    "por": criado_por,
                    "camp": campanha_id,
                    "st": "pausado" if pausado else "novo",
                },
            )
            cnpjs = [r[0] for r in rs.fetchall()]
            adicionados = len(cnpjs)
    return {
        "adicionados": adicionados,
        "ja_no_disparo": ja + (len(novos) - adicionados),
        "sem_whatsapp": sem_zap,
        "cnpjs": cnpjs,
    }


def filtro_fila(
    c: Any, incluir: list[str] | None, excluir: list[str] | None
) -> tuple[str, dict[str, Any]]:
    """WHERE da sdr_fila por números: `incluir` = só as levas desses números (o número que pegou ou os
    escolhidos na leva); `excluir` = tudo menos essas. Sem a coluna instancias, olha só o que já foi pego."""
    lista = incluir if incluir is not None else excluir
    if lista is None:
        return "TRUE", {}
    cond = "coalesce(instancia = ANY(:fi), false)"
    if _fila_tem(c, "instancias"):
        cond += " OR coalesce(instancias && CAST(:fi AS text[]), false)"
    cond = f"({cond})"
    return (cond if incluir is not None else f"NOT {cond}"), {"fi": lista}


def resumo_fila(
    incluir: list[str] | None = None, excluir: list[str] | None = None
) -> dict[str, int] | None:
    """Quantos leads há em cada situação da fila do disparo. None se o banco do agente não estiver ligado.
    `incluir`/`excluir`: números da conta (ver filtro_fila)."""
    eng = _engine_agente()
    if not eng:
        return None
    try:
        with eng.connect() as c:
            if not c.execute(
                text("SELECT to_regclass('sdr_fila') IS NOT NULL")
            ).scalar():
                return None
            onde, params = filtro_fila(c, incluir, excluir)
            r = (
                c.execute(
                    text(
                        f"""SELECT count(*) FILTER (WHERE status = 'novo') AS aguardando,
                              count(*) FILTER (WHERE status = 'pegando') AS enviando,
                              count(*) FILTER (WHERE status = 'enviado'
                                 AND enviado_em >= date_trunc('day', now() AT TIME ZONE 'America/Sao_Paulo')
                                                   AT TIME ZONE 'America/Sao_Paulo') AS enviados_hoje,
                              count(*) FILTER (WHERE status = 'enviado') AS enviados,
                              count(*) FILTER (WHERE status IN ('pulado', 'erro')) AS pulados
                         FROM sdr_fila WHERE {onde}"""
                    ),
                    params,
                )
                .mappings()
                .one()
            )
            return {k: int(v) for k, v in r.items()}
    except Exception:
        log.exception("Falha ao ler a fila do disparo")
        return None


def _marca(
    linhas: list[dict[str, Any]],
    disparo_de: tuple[list[str] | None, list[str] | None] | None = None,
) -> list[dict[str, Any]]:
    chaves = {
        k
        for r in linhas
        for k in (texto.chave(r["telefone1"]), texto.chave(r["telefone2"]))
        if k
    }
    no = chaves_no_disparo(chaves, disparo_de)
    return [_linha(r, no) for r in linhas]


def _consulta(s: Session, f: Filtros, w: str, limite: str) -> tuple[str, str | None]:
    """Monta a consulta da página e, quando a tabela de notas está em dia, a
    contagem rápida. Devolve (consulta, coluna da nota ou None)."""
    col = notas.coluna(s, _oferta(f))
    if col:
        if f.nota_min:
            w += f" AND n.{col} >= {int(f.nota_min)}"
        # celular vem pronto em notas.celular: deixa o índice da nota trabalhar
        w = w.replace(CELULAR, "n.celular")
        return (
            f"{_select_notas(col)} WHERE {w} "
            f"ORDER BY n.{col} DESC, n.data_abertura DESC NULLS LAST, n.cnpj {limite}",
            col,
        )
    nota_min = f"WHERE nota >= {int(f.nota_min)}" if f.nota_min else ""
    return (
        f"SELECT * FROM ({SELECT} WHERE {w}) x {nota_min} "
        f"ORDER BY nota DESC, data_abertura DESC NULLS LAST, cnpj {limite}",
        None,
    )


def _na_notas(where: str) -> str:
    """Estado, cidade e atividade principal saem da própria tabela de notas
    (pequena, fica no cache) em vez de receita.estabelecimentos."""
    where = where.replace(CELULAR, "n.celular")
    if notas.com_filtros():
        for c in notas.COLUNAS_FILTRO:
            where = where.replace(f"e.{c} ", f"n.{c} ")
    return where


def _juntas(where: str) -> str:
    """Só junta as tabelas que os filtros usam (cada junção a mais custa caro
    quando passam muitas empresas)."""
    juntas = []
    if "e." in where or "emp." in where or "si." in where:
        juntas.append("JOIN receita.estabelecimentos e ON e.cnpj = n.cnpj")
    if "emp." in where or "si." in where:
        juntas.append("JOIN receita.empresas emp ON emp.cnpj_basico = e.cnpj_basico")
    if "si." in where:
        juntas.append("LEFT JOIN receita.simples si ON si.cnpj_basico = e.cnpj_basico")
    return " ".join(juntas)


def _so_os_usados(where: str, p: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in p.items() if f":{k}" in where}


# Até quantas empresas na busca vale juntar as que passam nos filtros e ordenar
# (ver _pagina_com_notas). Acima disso, andar no índice da nota acha a página antes.
FILTRAR_ANTES_ATE = 60_000

# Contagem guardada por alguns minutos: trocar de página não conta tudo de novo.
_CONTAGENS: dict[tuple[Any, ...], tuple[float, int]] = {}
CONTAGEM_VALE = 300  # segundos
_contagens_trava = threading.Lock()


def _chave_contagem(sql: str, p: dict[str, Any]) -> tuple[Any, ...]:
    return (
        sql,
        tuple(sorted((k, repr(v)) for k, v in p.items())),
    )


def _contar(s: Session, sql: str, p: dict[str, Any]) -> int:
    chave = _chave_contagem(sql, p)
    agora = time.monotonic()
    with _contagens_trava:
        guardada = _CONTAGENS.get(chave)
    if guardada and agora - guardada[0] < CONTAGEM_VALE:
        return guardada[1]
    total = int(s.execute(text(sql), p).scalar_one())
    with _contagens_trava:
        if len(_CONTAGENS) > 500:
            _CONTAGENS.clear()
        _CONTAGENS[chave] = (agora, total)
    return total


def _total(s: Session, f: Filtros, w: str, p: dict[str, Any], col: str | None) -> int:
    if col is None:
        nota_min = f"WHERE nota >= {int(f.nota_min)}" if f.nota_min else ""
        return _contar(s, f"SELECT count(*) FROM ({SELECT} WHERE {w}) x {nota_min}", p)
    conds = [] if w == "true" else w.split(" AND ")
    nmin = [f"n.{col} >= {int(f.nota_min)}"] if f.nota_min else []
    if all(c == CELULAR for c in conds):
        # sem filtro além do celular: conta só na tabela de notas (rápido)
        where = " AND ".join((["n.celular"] if conds else []) + nmin) or "true"
        return _contar(s, f"SELECT count(*) FROM receita.notas n WHERE {where}", {})
    where = " AND ".join([_na_notas(w), *nmin])
    return _contar(
        s,
        f"SELECT count(*) FROM receita.notas n {_juntas(where)} WHERE {where}",
        _so_os_usados(where, p),
    )


def _pagina_com_notas(
    s: Session, f: Filtros, w: str, p: dict[str, Any], col: str, total: int, pagina: int
) -> list[dict[str, Any]]:
    """A página em dois passos: 1) acha os CNPJs da página só com as tabelas que
    os filtros usam; 2) traz os dados completos (decisor, cidade, atividade...)
    só desses. Juntar tudo antes de ordenar custava caro com milhares de empresas.

    No passo 1, com muitas empresas o banco anda no índice da nota (da maior para
    a menor) e para quando junta a página. Com poucas (uma cidade, um nicho),
    andar no índice faz olhar centenas de milhares até achar 50: aí é melhor
    juntar primeiro as que passam e ordenar ("+ 0" tira o índice da jogada)."""
    where = " AND ".join(
        [_na_notas(w)] + ([f"n.{col} >= {int(f.nota_min)}"] if f.nota_min else [])
    )
    nota = f"(n.{col} + 0)" if total <= FILTRAR_ANTES_ATE else f"n.{col}"
    ordem = "n.data_abertura DESC NULLS LAST, n.cnpj"
    cnpjs = [
        r[0]
        for r in s.execute(
            text(
                f"SELECT n.cnpj FROM receita.notas n {_juntas(where)} WHERE {where} "
                f"ORDER BY {nota} DESC, {ordem} LIMIT :lim OFFSET :off"
            ),
            _so_os_usados(where, p)
            | {
                "lim": POR_PAGINA * (4 if f.esconder_disparo else 1),
                "off": (max(pagina, 1) - 1) * POR_PAGINA,
            },
        )
    ]
    if not cnpjs:
        return []
    return [
        dict(r)
        for r in s.execute(
            text(
                f"{_select_notas(col)} WHERE n.cnpj = ANY(:cnpjs) "
                f"ORDER BY n.{col} DESC, {ordem}"
            ),
            p | {"cnpjs": cnpjs},
        ).mappings()
    ]


def buscar(s: Session, f: Filtros, pagina: int = 1) -> tuple[list[dict[str, Any]], int]:
    inicio = time.monotonic()
    f = _so_cnpj(f)
    w, p = _where(f, s)
    p |= _params_base(f, s)
    col = notas.coluna(s, _oferta(f))
    total = _total(s, f, w, p, col)
    contou = time.monotonic()
    if col:
        rs = _pagina_com_notas(s, f, w, p, col, total, pagina)
    else:
        sql, _ = _consulta(s, f, w, "LIMIT :lim OFFSET :off")
        p |= {
            "lim": POR_PAGINA * (4 if f.esconder_disparo else 1),
            "off": (max(pagina, 1) - 1) * POR_PAGINA,
        }
        rs = [dict(r) for r in s.execute(text(sql), p).mappings()]
    leu = time.monotonic()
    linhas = _marca(rs, f.disparo_de)
    if f.esconder_disparo:
        linhas = [r for r in linhas if not r["no_disparo"]][:POR_PAGINA]
    fim = time.monotonic()
    log.info(
        "busca: %d empresas, contagem %.0f ms, página %.0f ms, disparo %.0f ms, total %.0f ms",
        total,
        (contou - inicio) * 1000,
        (leu - contou) * 1000,
        (fim - leu) * 1000,
        (fim - inicio) * 1000,
    )
    return linhas, total


def para_planilha(
    s: Session, f: Filtros, cnpjs: list[str] | None = None
) -> list[dict[str, Any]]:
    f = _so_cnpj(f)
    w, p = _where(f, s)
    p |= _params_base(f, s)
    if cnpjs:
        w += " AND e.cnpj = ANY(:cnpjs)"
        p["cnpjs"] = [c.upper() for c in cnpjs]
    sql, _ = _consulta(s, f, w, f"LIMIT {LIMITE_PLANILHA}")
    rs = s.execute(text(sql), p).mappings()
    return _marca([dict(r) for r in rs], f.disparo_de)


def planilha_em_lotes(
    s: Session,
    f: Filtros,
    cnpjs: list[str] | None = None,
    limite: int | None = LIMITE_PLANILHA,
    so_celular: bool = True,
) -> Iterator[list[dict[str, Any]]]:
    """A busca em lotes, lida com cursor no servidor para não carregar centenas de
    milhares de empresas na memória. Sem limite (None) traz a busca inteira.
    Com so_celular, o filtro de celular já vai na consulta (a planilha do disparo
    só leva quem tem WhatsApp); sem ele, vale o filtro de celular da própria busca."""
    f = _so_cnpj(f)
    if so_celular:
        f = replace(f, celular=True)
    w, p = _where(f, s)
    p |= _params_base(f, s)
    if cnpjs:
        w += " AND e.cnpj = ANY(:cnpjs)"
        p["cnpjs"] = [c.upper() for c in cnpjs]
    sql, _ = _consulta(s, f, w, f"LIMIT {int(limite)}" if limite else "")
    rs = s.execute(
        text(sql),
        p,
        execution_options={"stream_results": True, "yield_per": LOTE_PLANILHA},
    ).mappings()
    for lote in rs.partitions(LOTE_PLANILHA):
        yield _marca([dict(r) for r in lote], f.disparo_de)


def ficha(
    s: Session,
    cnpj: str,
    oferta: str = "geral",
    disparo_de: tuple[list[str] | None, list[str] | None] | None = None,
) -> dict[str, Any] | None:
    p = _params_base(Filtros(oferta=oferta), s) | {"cnpj": cnpj.upper()}
    r = s.execute(text(f"{SELECT} WHERE e.cnpj = :cnpj"), p).mappings().first()
    if not r:
        return None
    lead = _marca([dict(r)], disparo_de)[0]
    socios = s.execute(
        text(
            """SELECT s.nome, s.tipo, s.data_entrada, s.faixa_etaria,
                      coalesce(q.descricao, s.qualificacao) AS qualificacao,
                      s.qualificacao IN ('49','05','16') AS administra
                 FROM receita.socios s
                 LEFT JOIN receita.qualificacoes q ON q.codigo = s.qualificacao
                WHERE s.cnpj_basico = :b
                ORDER BY (s.qualificacao IN ('49','05','16')) DESC, s.data_entrada"""
        ),
        {"b": r["cnpj_basico"]},
    ).mappings()
    lead["socios"] = [
        {
            "nome": texto.nome_bonito(x["nome"]),
            "pessoa_fisica": x["tipo"] == "2",
            "qualificacao": x["qualificacao"] or "",
            "desde": x["data_entrada"].isoformat() if x["data_entrada"] else None,
            "administra": bool(x["administra"]),
        }
        for x in socios
    ]
    return lead


def cnaes(s: Session) -> list[dict[str, str]]:
    """Todas as atividades (CNAE) da Receita, para escolher na busca."""
    rs = s.execute(text("SELECT codigo, descricao FROM receita.cnaes ORDER BY codigo"))
    return [
        {"id": r[0], "nome": f"{texto.cnae(r[0])} {r[1] or ''}".strip()} for r in rs
    ]


class NichoInvalido(ValueError):
    pass


def chave_nicho(nome: str) -> str:
    return " ".join(nome.split()).lower()


def nichos_com_cnaes(s: Session) -> list[dict[str, Any]]:
    """Nichos da busca com as atividades de cada um (tela do Admin)."""
    rs = s.execute(
        text(
            """SELECT n.nicho, n.cnae, coalesce(c.descricao, n.rotulo, '') AS descricao
                 FROM receita.nicho_cnaes n
                 LEFT JOIN receita.cnaes c ON c.codigo = n.cnae
                ORDER BY n.nicho, n.cnae"""
        )
    ).mappings()
    saida: dict[str, dict[str, Any]] = {}
    for r in rs:
        n = saida.setdefault(
            r["nicho"],
            {"id": r["nicho"], "nome": texto.nome_nicho(r["nicho"]), "cnaes": []},
        )
        n["cnaes"].append(
            {
                "id": r["cnae"],
                "nome": f"{texto.cnae(r['cnae'])} {r['descricao']}".strip(),
            }
        )
    return list(saida.values())


def salvar_nicho(s: Session, nome: str, cnaes: list[str], antigo: str | None) -> str:
    """Cria ou troca um nicho (nome e atividades). `antigo` = nicho que está sendo editado."""
    chave = chave_nicho(nome)
    if antigo and chave == chave_nicho(texto.nome_nicho(antigo)):
        chave = antigo  # só reabriu e salvou: "Saúde" continua sendo "saude"
    if not chave:
        raise NichoInvalido("Dê um nome ao nicho.")
    codigos = list(dict.fromkeys(so_digitos(c) for c in cnaes))
    if not codigos:
        raise NichoInvalido("Escolha pelo menos uma atividade.")
    desc: dict[str, str] = {
        r[0]: r[1] or ""
        for r in s.execute(
            text("SELECT codigo, descricao FROM receita.cnaes WHERE codigo = ANY(:c)"),
            {"c": codigos},
        )
    }
    if faltam := [c for c in codigos if c not in desc]:
        raise NichoInvalido(
            "Atividade que não existe na Receita: "
            + ", ".join(texto.cnae(c) for c in faltam)
        )
    existe = s.execute(
        text("SELECT 1 FROM receita.nicho_cnaes WHERE nicho = :n LIMIT 1"),
        {"n": chave},
    ).first()
    if existe and chave != antigo:
        raise NichoInvalido("Já existe um nicho com esse nome.")
    s.execute(
        text("DELETE FROM receita.nicho_cnaes WHERE nicho = ANY(:n)"),
        {"n": [chave, antigo] if antigo else [chave]},
    )
    s.execute(
        text(
            "INSERT INTO receita.nicho_cnaes (nicho, cnae, rotulo) "
            "SELECT :n, x, (CAST(:d AS text[]))[i] FROM unnest(CAST(:c AS text[])) WITH ORDINALITY AS t(x, i)"
        ),
        {"n": chave, "c": codigos, "d": [desc[c] for c in codigos]},
    )
    s.commit()
    return chave


def apagar_nicho(s: Session, nicho: str) -> bool:
    r = s.execute(
        text("DELETE FROM receita.nicho_cnaes WHERE nicho = :n"), {"n": nicho}
    )
    s.commit()
    return bool(r.rowcount)  # type: ignore[attr-defined]


def nichos(s: Session) -> list[dict[str, str]]:
    rs = s.execute(
        text("SELECT DISTINCT nicho FROM receita.nicho_cnaes ORDER BY nicho")
    )
    return [{"id": r[0], "nome": texto.nome_nicho(r[0])} for r in rs]


def cidades(s: Session) -> list[dict[str, Any]]:
    rs = s.execute(
        text(
            "SELECT municipio, nome, uf, empresas FROM receita.cidades "
            "WHERE nome IS NOT NULL ORDER BY empresas DESC"
        )
    ).mappings()
    return [
        {
            "id": r["municipio"],
            "nome": f"{texto.nome_bonito(r['nome'])} - {r['uf']}",
            "uf": r["uf"],
            "empresas": r["empresas"],
        }
        for r in rs
    ]


def ufs(s: Session) -> list[dict[str, str]]:
    """Estados que existem na base importada (RECEITA_UFS)."""
    rs = s.execute(
        text("SELECT DISTINCT uf FROM receita.cidades WHERE uf IS NOT NULL ORDER BY uf")
    )
    return [{"id": r[0], "nome": texto.UFS.get(r[0], r[0])} for r in rs]


def clientes(s: Session) -> list[dict[str, Any]]:
    rs = s.execute(
        text(
            """SELECT c.nome, c.ofertas, c.ativo, c.valor_cents, c.cnpj,
                      pc.cnae_descricao, pc.porte, pc.capital_social, pc.anos, pc.cidade, pc.uf,
                      pc.socios, pc.achou_na_receita,
                      coalesce((SELECT si.mei FROM receita.simples si
                                 WHERE si.cnpj_basico = left(c.cnpj, 8)), false) AS mei
                 FROM receita.clientes_weap c
                 JOIN receita.perfil_clientes pc ON pc.nome = c.nome
                ORDER BY c.ativo DESC, c.nome"""
        )
    ).mappings()
    return [
        {
            "nome": r["nome"],
            "ofertas": [OFERTAS.get(o, o) for o in r["ofertas"] if o != "hospedagem"],
            "ativo": r["ativo"],
            "valor": (r["valor_cents"] or 0) / 100,
            "cnpj": r["cnpj"],
            "atividade": r["cnae_descricao"] or "",
            "porte": texto.FAIXAS.get(
                texto.faixa(r["porte"], r["mei"], r["capital_social"]), ""
            )
            if r["achou_na_receita"]
            else "",
            "anos": r["anos"],
            "cidade": texto.nome_bonito(r["cidade"]),
            "socios": r["socios"],
            "achou": r["achou_na_receita"],
        }
        for r in rs
    ]


def perfis(s: Session) -> list[dict[str, Any]]:
    rs = s.execute(
        text("SELECT oferta, clientes FROM receita.perfil_oferta")
    ).mappings()
    qtd = {r["oferta"]: r["clientes"] for r in rs}
    return [{"id": k, "nome": v, "clientes": qtd.get(k, 0)} for k, v in OFERTAS.items()]


class SemRoteiroNoAgente(RuntimeError):
    """O banco do agente ainda não tem sdr_contas (falta o SQL do roteiro por conta)."""


def gravar_conta_no_agente(conta: dict[str, Any], numeros: list[str]) -> bool:
    """Grava o roteiro da conta em sdr_contas e marca a conta dos números em sdr_instancias.
    Número que saiu da conta volta a ser da WEAP (conta_id NULL). False se o agente não estiver ligado."""
    eng = _engine_agente()
    if not eng:
        return False
    try:
        with eng.begin() as c:
            c.execute(
                text(
                    """INSERT INTO sdr_contas (conta_id, empresa, ramo, descricao, assunto, oferta, regras)
                       VALUES (:id, :nome, :ramo, :descricao, :assunto, :oferta, :regras)
                       ON CONFLICT (conta_id) DO UPDATE
                          SET empresa = EXCLUDED.empresa, ramo = EXCLUDED.ramo,
                              descricao = EXCLUDED.descricao, assunto = EXCLUDED.assunto,
                              oferta = EXCLUDED.oferta, regras = EXCLUDED.regras,
                              atualizado_em = now()"""
                ),
                conta,
            )
            c.execute(
                text(
                    """UPDATE sdr_instancias SET conta_id = NULL
                        WHERE conta_id = :id AND NOT instancia = ANY(CAST(:n AS text[]))"""
                ),
                {"id": conta["id"], "n": numeros},
            )
            c.execute(
                text(
                    "UPDATE sdr_instancias SET conta_id = :id WHERE instancia = ANY(CAST(:n AS text[]))"
                ),
                {"id": conta["id"], "n": numeros},
            )
        return True
    except ProgrammingError as e:
        msg = str(e).lower()
        if "sdr_contas" in msg or "conta_id" in msg or "permission denied" in msg:
            raise SemRoteiroNoAgente() from e
        raise


# ---------- Descadastro (lista única: quem pediu para parar não recebe de nenhuma conta) ----------


class SemDescadastro(RuntimeError):
    """Falta o SQL n8n/atualizacao-descadastro no banco do agente."""


def _descadastro(fazer: Any) -> Any:
    eng = _engine_agente()
    if not eng:
        raise SemBancoDoAgente()
    try:
        with eng.begin() as c:
            if not c.execute(
                text("SELECT to_regclass('sdr_descadastro') IS NOT NULL")
            ).scalar():
                raise SemDescadastro()
            return fazer(c)
    except ProgrammingError as e:
        if "permission denied" in str(e).lower():
            raise SemDescadastro() from e
        raise


def descadastrados(busca: str = "", limite: int = 200) -> list[dict[str, Any]]:
    digitos = "".join(ch for ch in busca if ch.isdigit())

    def fazer(c: Any) -> list[dict[str, Any]]:
        rs = c.execute(
            text(
                """SELECT chave, coalesce(telefone, chave) AS telefone, coalesce(motivo, '') AS motivo,
                          origem, coalesce(criado_por, '') AS criado_por, criado_em
                     FROM sdr_descadastro
                    WHERE :d = '' OR chave LIKE '%' || :d || '%' OR telefone LIKE '%' || :d || '%'
                    ORDER BY criado_em DESC LIMIT :lim"""
            ),
            {"d": digitos, "lim": limite},
        ).mappings()
        return [dict(r) for r in rs]

    return list(_descadastro(fazer))


def descadastrar(telefone: str, motivo: str, por: str) -> bool:
    """Põe o telefone na lista. Devolve False se já estava."""

    def fazer(c: Any) -> bool:
        r = c.execute(
            text(
                """INSERT INTO sdr_descadastro (chave, telefone, motivo, origem, criado_por)
                   SELECT sdr_chave(:t), :t, :m, 'manual', :p WHERE sdr_chave(:t) IS NOT NULL
                   ON CONFLICT (chave) DO NOTHING"""
            ),
            {"t": telefone, "m": motivo, "p": por},
        )
        return bool(r.rowcount)

    return bool(_descadastro(fazer))


def tirar_do_descadastro(chave: str) -> bool:
    """Só para engano de digitação na lista manual (quem pediu na conversa não sai)."""

    def fazer(c: Any) -> bool:
        r = c.execute(
            text("DELETE FROM sdr_descadastro WHERE chave = :c AND origem = 'manual'"),
            {"c": chave},
        )
        return bool(r.rowcount)

    return bool(_descadastro(fazer))
