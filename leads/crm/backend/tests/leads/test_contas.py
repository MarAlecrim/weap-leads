"""Contas do Clientto: cada cliente só vê o que é dele; a WEAP (conta 1) continua com tudo o que já existia."""

import os
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlmodel import Session, col, delete, select

from app import contas, crud
from app.core.config import settings
from app.funil import sincronia
from app.leads import repo
from app.models import CONTA_WEAP, Conta, ContaNumero, Negocio, User, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

API = settings.API_V1_STR


@pytest.fixture()
def cliente(db: Session) -> Generator[dict[str, Any], None, None]:
    """Uma conta de cliente com o número Cli-2222, um administrador dela e cards das duas contas."""
    conta = Conta(nome="Cliente Teste")
    db.add(conta)
    db.commit()
    db.refresh(conta)
    assert conta.id and conta.id != CONTA_WEAP
    db.add(ContaNumero(instancia="Cli-2222", conta_id=conta.id))
    senha = random_lower_string()
    admin = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=senha, perfil="admin", conta_id=conta.id
        ),
    )
    db.add(
        Negocio(
            chave="5598000000001",
            nome="Card da WEAP",
            instancia="Weap-1111",
            etapa="respondeu",
        )
    )
    db.add(
        Negocio(
            chave="5598000000002",
            nome="Card do cliente",
            instancia="Cli-2222",
            etapa="respondeu",
            conta_id=conta.id,
        )
    )
    db.commit()
    yield {"conta": conta, "admin": admin, "senha": senha}
    db.execute(delete(Negocio).where(col(Negocio.chave).like("5598%")))
    db.execute(delete(User).where(col(User.conta_id) == conta.id))
    db.execute(delete(Conta).where(col(Conta.id) == conta.id))
    db.commit()


def _h(client: TestClient, c: dict[str, Any]) -> dict[str, str]:
    return user_authentication_headers(
        client=client, email=c["admin"].email, password=c["senha"]
    )


def _nomes_no_funil(client: TestClient, h: dict[str, str]) -> set[str]:
    r = client.get(f"{API}/funil/", headers=h)
    assert r.status_code == 200
    return {card["nome"] for col_ in r.json()["colunas"] for card in col_["cards"]}


def test_cada_conta_ve_so_o_seu_funil(
    client: TestClient, cliente: dict[str, Any], superuser_token_headers: dict[str, str]
) -> None:
    do_cliente = _nomes_no_funil(client, _h(client, cliente))
    assert "Card do cliente" in do_cliente and "Card da WEAP" not in do_cliente
    da_weap = _nomes_no_funil(client, superuser_token_headers)
    assert "Card da WEAP" in da_weap and "Card do cliente" not in da_weap


def test_cliente_nao_abre_card_da_weap(
    client: TestClient, cliente: dict[str, Any], db: Session
) -> None:
    n = db.exec(select(Negocio).where(Negocio.chave == "5598000000001")).one()
    h = _h(client, cliente)
    assert client.get(f"{API}/funil/{n.id}", headers=h).status_code == 404
    assert (
        client.patch(
            f"{API}/funil/{n.id}", headers=h, json={"etapa": "ganho"}
        ).status_code
        == 404
    )


def test_admin_do_cliente_nao_mexe_no_que_e_de_todos(
    client: TestClient, cliente: dict[str, Any]
) -> None:
    h = _h(client, cliente)
    assert client.get(f"{API}/contas/", headers=h).status_code == 403
    assert client.get(f"{API}/leads/nichos", headers=h).status_code == 403
    assert (
        client.post(
            f"{API}/leads/numeros", headers=h, json={"instancia": "X"}
        ).status_code
        == 403
    )
    r = client.get(f"{API}/contas/minha", headers=h)
    assert (r.json()["id"], r.json()["nome"]) == (cliente["conta"].id, "Cliente Teste")


def test_usuarios_ficam_na_conta(
    client: TestClient,
    cliente: dict[str, Any],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    h = _h(client, cliente)
    r = client.get(f"{API}/users/", headers=h)
    assert r.status_code == 200
    assert {u["conta_id"] for u in r.json()["data"]} == {cliente["conta"].id}
    # pediu a conta da WEAP, mas o usuário nasce na conta de quem criou
    r = client.post(
        f"{API}/users/",
        headers=h,
        json={
            "email": random_email(),
            "password": random_lower_string(),
            "conta_id": CONTA_WEAP,
            "numeros": ["Cli-2222", "Weap-1111"],
        },
    )
    assert r.status_code == 200
    assert r.json()["conta_id"] == cliente["conta"].id
    assert r.json()["numeros"] == ["Cli-2222"]
    # não enxerga nem muda usuário da WEAP
    weap = crud.get_user_by_email(session=db, email=settings.FIRST_SUPERUSER)
    assert weap
    assert client.get(f"{API}/users/{weap.id}", headers=h).status_code == 404
    assert (
        client.patch(
            f"{API}/users/{weap.id}", headers=h, json={"full_name": "x"}
        ).status_code
        == 404
    )
    assert client.delete(f"{API}/users/{weap.id}", headers=h).status_code == 404
    # o administrador da WEAP vê as duas contas
    r = client.get(f"{API}/users/", headers=superuser_token_headers)
    contas_vistas = {u["conta_id"] for u in r.json()["data"]}
    assert {CONTA_WEAP, cliente["conta"].id} <= contas_vistas


def test_conta_desligada_nao_entra(
    client: TestClient, cliente: dict[str, Any], superuser_token_headers: dict[str, str]
) -> None:
    h = _h(client, cliente)
    conta = cliente["conta"]
    r = client.put(
        f"{API}/contas/{conta.id}",
        headers=superuser_token_headers,
        json={"nome": conta.nome, "ativo": False, "numeros": ["Cli-2222"]},
    )
    assert r.status_code == 200 and r.json()["ativo"] is False
    assert client.get(f"{API}/funil/", headers=h).status_code == 403
    r = client.post(
        f"{API}/login/access-token",
        data={"username": cliente["admin"].email, "password": cliente["senha"]},
    )
    assert r.status_code == 400


@pytest.mark.usefixtures("cliente")
def test_numero_so_em_uma_conta(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.post(
        f"{API}/contas/",
        headers=superuser_token_headers,
        json={"nome": "Outra", "numeros": ["Cli-2222"]},
    )
    assert r.status_code == 409
    r = client.put(
        f"{API}/contas/{CONTA_WEAP}",
        headers=superuser_token_headers,
        json={"nome": "WEAP", "ativo": False},
    )
    assert r.status_code == 422


def test_cliente_so_dispara_pelos_numeros_dele(
    client: TestClient, cliente: dict[str, Any], superuser_token_headers: dict[str, str]
) -> None:
    h = _h(client, cliente)
    pedido = {"cnpjs": ["00000000000000"], "instancias": ["Weap-1111"]}
    assert (
        client.post(f"{API}/leads/disparo", headers=h, json=pedido).status_code == 422
    )
    pedido["instancias"] = ["Cli-2222"]
    r = client.post(
        f"{API}/leads/disparo", headers=superuser_token_headers, json=pedido
    )
    assert r.status_code == 422


def test_sincronia_poe_o_card_na_conta_do_numero(
    db: Session, cliente: dict[str, Any]
) -> None:
    base: dict[str, Any] = {
        "telefone": None,
        "nome_empresa": "Novo",
        "status": "respondeu",
        "opt_out": False,
        "ia_pausada": False,
        "origem_agente": "prospeccao",
        "ultimo_contato_em": None,
        "ultima_resposta_em": None,
        "cnpj": None,
        "cidade": None,
        "nota": None,
        "origem": None,
        "fila_status": None,
    }
    sincronia.aplicar(
        db,
        [
            {**base, "chave": "5598000000003", "instancia": "Cli-2222"},
            {**base, "chave": "5598000000004", "instancia": "Weap-7407"},
        ],
    )
    db.expire_all()
    por_chave = {
        n.chave: n.conta_id
        for n in db.exec(select(Negocio).where(col(Negocio.chave).like("5598%"))).all()
    }
    assert por_chave["5598000000003"] == cliente["conta"].id
    assert por_chave["5598000000004"] == CONTA_WEAP


def test_numeros_visiveis(db: Session, cliente: dict[str, Any]) -> None:
    conta_id = cliente["conta"].id
    assert contas.numeros(db, conta_id) == ["Cli-2222"]
    assert contas.do_numero(contas.mapa(db), "Weap-1111") == CONTA_WEAP
    admin_weap = crud.get_user_by_email(session=db, email=settings.FIRST_SUPERUSER)
    assert admin_weap
    # a WEAP vê todos os números (inclusive os antigos), menos os de clientes
    assert contas.visiveis(db, admin_weap, True) == (None, ["Cli-2222"])
    assert contas.visiveis(db, cliente["admin"], True) == (["Cli-2222"], None)
    incluir, excluir = contas.fila(db, conta_id)
    assert (incluir, excluir) == (["Cli-2222"], None)
    assert contas.fila(db, CONTA_WEAP) == (None, ["Cli-2222"])


def test_resumo_da_fila_por_conta(
    db: Session, cliente: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = os.environ.get("AGENTE_DB_URL_TESTE", "")
    if not url:
        pytest.skip("sem banco do agente de teste")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("DELETE FROM sdr_fila WHERE chave LIKE '5598%'"))
        c.execute(
            text(
                "INSERT INTO sdr_fila (chave, telefone, nome_empresa, instancias) VALUES "
                "('5598000000011', '5598000000011', 'Leva do cliente', ARRAY['Cli-2222']),"
                "('5598000000012', '5598000000012', 'Leva da WEAP', NULL)"
            )
        )
    monkeypatch.setattr(settings, "AGENTE_DB_URL", url)
    repo._engine_agente.cache_clear()
    try:
        antes = repo.resumo_fila() or {}
        do_cliente = repo.resumo_fila(*contas.fila(db, cliente["conta"].id))
        da_weap = repo.resumo_fila(*contas.fila(db, CONTA_WEAP))
        assert do_cliente and do_cliente["aguardando"] == 1
        assert da_weap and da_weap["aguardando"] == antes["aguardando"] - 1
    finally:
        repo._engine_agente.cache_clear()
        with eng.begin() as c:
            c.execute(text("DELETE FROM sdr_fila WHERE chave LIKE '5598%'"))


ROTEIRO = {
    "ramo": "uma loja de pneus",
    "descricao": "Vende pneus para frotas.",
    "assunto": "pneus",
    "oferta": "pneus para frotas",
    "regras": "Pode falar o preço do alinhamento.",
}


def test_roteiro_da_conta(
    client: TestClient, cliente: dict[str, Any], superuser_token_headers: dict[str, str]
) -> None:
    conta = cliente["conta"]
    r = client.put(
        f"{API}/contas/{conta.id}",
        headers=superuser_token_headers,
        json={"nome": conta.nome, "numeros": ["Cli-2222"], **ROTEIRO},
    )
    assert r.status_code == 200
    assert r.json()["ramo"] == "uma loja de pneus"
    assert r.json()["agente"] in ("sem_agente", "gravado", "falta_sql")
    # o administrador do cliente lê e muda o roteiro da conta dele
    h = _h(client, cliente)
    r = client.get(f"{API}/contas/minha/roteiro", headers=h)
    assert r.status_code == 200, r.text
    assert (
        r.json()["empresa"] == "Cliente Teste"
        and r.json()["oferta"] == "pneus para frotas"
    )
    r = client.put(
        f"{API}/contas/minha/roteiro",
        headers=h,
        json={**ROTEIRO, "assunto": "pneus e rodas"},
    )
    assert r.status_code == 200 and r.json()["assunto"] == "pneus e rodas"
    # a WEAP não tem roteiro aqui (fica no n8n)
    r = client.get(f"{API}/contas/minha/roteiro", headers=superuser_token_headers)
    assert r.status_code == 404


def test_roteiro_vai_para_o_agente(
    cliente: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Grava sdr_contas e a conta dos números, e a consulta do agente (Monta contexto) acha o roteiro."""
    url = os.environ.get("AGENTE_DB_URL_TESTE", "")
    if not url:
        pytest.skip("sem banco do agente de teste")
    eng = create_engine(url)
    with eng.connect() as c:
        if not c.execute(text("SELECT to_regclass('sdr_contas') IS NOT NULL")).scalar():
            pytest.skip("banco do agente de teste sem o SQL do roteiro por conta")
    conta_id = cliente["conta"].id
    with eng.begin() as c:
        c.execute(
            text(
                "INSERT INTO sdr_instancias (instancia, numero, responsavel_nome, responsavel_whatsapp, ativo) VALUES "
                "('Cli-2222', '41900002222', 'Cliente', '', true), ('Cli-3333', '41900003333', 'Cliente', '', true) "
                "ON CONFLICT (instancia) DO NOTHING"
            )
        )
        c.execute(
            text(
                "UPDATE sdr_instancias SET conta_id = :id WHERE instancia = 'Cli-3333'"
            ),
            {"id": conta_id},
        )
        c.execute(
            text(
                "INSERT INTO sdr_leads (chave, telefone, instancia, nome_empresa) "
                "VALUES ('5598000000021', '5598000000021', 'Cli-2222', 'Lead do cliente')"
            )
        )
    monkeypatch.setattr(settings, "AGENTE_DB_URL", url)
    repo._engine_agente.cache_clear()
    try:
        assert repo.gravar_conta_no_agente(
            {"id": conta_id, "nome": "Cliente Teste", **ROTEIRO}, ["Cli-2222"]
        )
        caminho = os.path.join(
            os.path.dirname(__file__),
            "../../../../../n8n/atualizacao-agente-por-conta/3 - Monta contexto.sql",
        )
        sql = open(caminho, encoding="utf-8").read()
        with eng.connect() as c:
            lead_id = c.execute(
                text("SELECT id FROM sdr_leads WHERE chave = '5598000000021'")
            ).scalar()
            sql = sql.replace("$1::bigint", str(lead_id)).replace("$2::bigint", "0")
            ctx = c.execute(text(sql)).mappings().one()
            contas_dos_numeros = dict(
                c.execute(
                    text(
                        "SELECT instancia, conta_id FROM sdr_instancias "
                        "WHERE instancia IN ('Cli-2222', 'Cli-3333')"
                    )
                ).all()
            )
        assert ctx["conta"]["empresa"] == "Cliente Teste"
        assert ctx["conta"]["regras"] == ROTEIRO["regras"]
        # Cli-3333 saiu da conta: volta a ser da WEAP
        assert contas_dos_numeros == {"Cli-2222": conta_id, "Cli-3333": None}
    finally:
        repo._engine_agente.cache_clear()
        with eng.begin() as c:
            c.execute(text("DELETE FROM sdr_leads WHERE chave LIKE '5598%'"))
            c.execute(
                text(
                    "DELETE FROM sdr_instancias WHERE instancia IN ('Cli-2222', 'Cli-3333')"
                )
            )
            c.execute(
                text("DELETE FROM sdr_contas WHERE conta_id = :id"), {"id": conta_id}
            )


def test_admin_da_weap_ve_todos_os_numeros(
    client: TestClient,
    cliente: dict[str, Any],
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    linhas = [
        {"instancia": i, "numero": "", "responsavel": "X", "ativo": True, "ufs": []}
        for i in ("Weap-1111", "Cli-2222")
    ]
    monkeypatch.setattr(repo, "numeros", lambda: linhas)
    so_weap = client.get(f"{API}/leads/numeros", headers=superuser_token_headers)
    assert [n["instancia"] for n in so_weap.json()] == ["Weap-1111"]
    todas = client.get(
        f"{API}/leads/numeros?todas=true", headers=superuser_token_headers
    ).json()
    assert {n["instancia"]: n["conta"] for n in todas} == {
        "Weap-1111": "WEAP",
        "Cli-2222": "Cliente Teste",
    }
    h = user_authentication_headers(
        client=client, email=cliente["admin"].email, password=cliente["senha"]
    )
    # o cliente não vê os números das outras contas, mesmo pedindo todas
    r = client.get(f"{API}/leads/numeros?todas=true", headers=h)
    assert [n["instancia"] for n in r.json()] == ["Cli-2222"]
