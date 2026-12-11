"""Gestor (com a equipe dele) e vendedor só veem e só usam os números de WhatsApp atribuídos a eles
(filtros, disparo, campanhas, funil); "Clientes atuais" é só do administrador."""

from collections.abc import Generator
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, select

from app import contas, crud
from app.api.routes import campanhas as rotas_campanhas
from app.api.routes.leads import _instancias_da_conta
from app.core.config import settings
from app.models import Negocio, User, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

API = settings.API_V1_STR


def _user(perfil: str, numeros: list[str] | None = None) -> User:
    return User(
        email="x@example.com",
        hashed_password="x",
        perfil=perfil,
        is_superuser=perfil == "admin",
        numeros=numeros or [],
    )


def test_numeros_permitidos() -> None:
    assert contas.permitidos(_user("admin", ["A"])) is None
    assert contas.permitidos(_user("gestor")) == []  # só o administrador vê todos
    assert contas.permitidos(_user("gestor", ["A", "B"])) == ["A", "B"]
    assert contas.permitidos(_user("vendedor", ["A"])) == ["A"]
    assert contas.permitidos(_user("vendedor")) == []
    assert contas.so_permitidos(_user("gestor", ["B"]), ["A", "B", "C"]) == ["B"]
    assert contas.so_permitidos(_user("admin"), ["A", "B"]) == ["A", "B"]


def test_campanha_visivel_so_com_numero_do_usuario() -> None:
    g = _user("gestor", ["Weap-7001"])
    ve = rotas_campanhas.ve_campanha
    assert ve(g, {"instancias": ["Weap-7001", "Weap-7002"], "criado_por": "y"})
    assert not ve(g, {"instancias": ["Weap-7002"], "criado_por": g.email})
    assert ve(g, {"instancias": [], "criado_por": g.email})
    assert not ve(g, {"instancias": [], "criado_por": "outro@example.com"})
    assert ve(_user("admin"), {"instancias": ["Weap-7002"], "criado_por": "y"})


@pytest.fixture()
def gestor(db: Session) -> Generator[dict[str, Any], None, None]:
    senha = random_lower_string()
    u = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(),
            password=senha,
            perfil="gestor",
            numeros=["Weap-7001"],
        ),
    )
    for chave, nome, inst in (
        ("5597000000001", "Card do 7001", "Weap-7001"),
        ("5597000000002", "Card do 7002", "Weap-7002"),
    ):
        db.add(Negocio(chave=chave, nome=nome, instancia=inst, etapa="respondeu"))
    db.commit()
    yield {"user": u, "senha": senha}
    db.execute(delete(Negocio).where(col(Negocio.chave).like("5597%")))
    db.execute(delete(User).where(col(User.id) == u.id))
    db.commit()


def _h(client: TestClient, g: dict[str, Any]) -> dict[str, str]:
    return user_authentication_headers(
        client=client, email=g["user"].email, password=g["senha"]
    )


def test_gestor_com_numeros_ve_so_os_dele(
    client: TestClient, gestor: dict[str, Any]
) -> None:
    h = _h(client, gestor)
    r = client.get(f"{API}/funil/opcoes", headers=h)
    assert r.status_code == 200
    ids = {n["id"] for n in r.json()["numeros"]}
    assert "Weap-7001" in ids and "Weap-7002" not in ids
    r = client.get(f"{API}/funil/", headers=h)
    nomes = {c["nome"] for col_ in r.json()["colunas"] for c in col_["cards"]}
    assert "Card do 7001" in nomes and "Card do 7002" not in nomes


def test_admin_ve_todos_os_numeros(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    gestor: dict[str, Any],  # noqa: ARG001 (cards de teste)
) -> None:
    r = client.get(f"{API}/funil/opcoes", headers=superuser_token_headers)
    ids = {n["id"] for n in r.json()["numeros"]}
    assert {"Weap-7001", "Weap-7002"} <= ids


def test_clientes_atuais_so_para_o_admin(
    client: TestClient, gestor: dict[str, Any]
) -> None:
    r = client.get(f"{API}/leads/clientes", headers=_h(client, gestor))
    assert r.status_code == 403


def test_disparo_so_pelos_numeros_do_usuario(
    db: Session, gestor: dict[str, Any]
) -> None:
    u = gestor["user"]
    with pytest.raises(HTTPException) as e:
        _instancias_da_conta(db, u, ["Weap-7002"])
    assert e.value.status_code == 403
    assert _instancias_da_conta(db, u, ["Weap-7001"]) == ["Weap-7001"]
    # sem escolha: os números dele, não o automático de todos
    assert _instancias_da_conta(db, u, []) == ["Weap-7001"]
    sem = _user("vendedor")
    sem.conta_id = u.conta_id
    with pytest.raises(HTTPException) as e:
        _instancias_da_conta(db, sem, [])
    assert e.value.status_code == 409


def test_campanhas_do_gestor(
    client: TestClient, gestor: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lista só as campanhas com número dele; ao alterar, só mexe nos números dele e mantém os
    dos outros."""
    base = {
        "filtros": {},
        "oferta": "",
        "total": 0,
        "situacao": "rascunho",
        "criado_por": "outro@example.com",
        "criado_em": "2026-12-09T00:00:00Z",
        "atualizado_em": "2026-12-09T00:00:00Z",
        **dict.fromkeys(
            (
                "na_fila",
                "pausados",
                "enviados",
                "pulados",
                "responderam",
                "interessados",
                "descadastros",
            ),
            0,
        ),
    }
    banco = {
        1: base | {"id": 1, "nome": "Mista", "instancias": ["Weap-7001", "Weap-7002"]},
        2: base | {"id": 2, "nome": "Alheia", "instancias": ["Weap-7002"]},
    }
    salvo: dict[str, Any] = {}

    def alterar(_conta: int, cid: int, d: dict[str, Any]) -> bool:
        salvo.update(d)
        banco[cid] = banco[cid] | {"instancias": d["instancias"]}
        return True

    c = rotas_campanhas.campanhas
    monkeypatch.setattr(c, "disponivel", lambda: True)
    monkeypatch.setattr(c, "listar", lambda _conta: list(banco.values()))
    monkeypatch.setattr(c, "obter", lambda _conta, cid: banco.get(cid))
    monkeypatch.setattr(c, "alterar", alterar)
    monkeypatch.setattr(rotas_campanhas, "_filtros_do_pedido", lambda *_a: {})
    h = _h(client, gestor)

    r = client.get(f"{API}/campanhas/", headers=h)
    assert [x["nome"] for x in r.json()["campanhas"]] == ["Mista"]
    assert client.get(f"{API}/campanhas/2", headers=h).status_code == 404
    assert client.post(f"{API}/campanhas/2/pausar", headers=h).status_code == 404

    # sem nenhum número dele a campanha sumiria da tela dele
    dados = {"nome": "Mista", "filtros": {}, "oferta": "", "instancias": ["Weap-7002"]}
    r = client.put(f"{API}/campanhas/1", headers=h, json=dados)
    assert r.status_code == 422
    # a tela não manda o número do outro (ele não vê): continua na campanha
    dados["instancias"] = ["Weap-7001"]
    r = client.put(f"{API}/campanhas/1", headers=h, json=dados)
    assert r.status_code == 200, r.text
    assert salvo["instancias"] == ["Weap-7001", "Weap-7002"]


def test_gestor_ve_a_equipe_e_vendedor_so_o_dele(
    client: TestClient, db: Session, gestor: dict[str, Any]
) -> None:
    """Issue #61: gestor vê os vendedores que ele gerencia; vendedor não vê os outros."""
    g = gestor["user"]
    senha = random_lower_string()
    vend = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(),
            password=senha,
            perfil="vendedor",
            numeros=["Weap-7002"],
            gestor_id=g.id,
        ),
    )
    outro = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(),
            password=random_lower_string(),
            perfil="vendedor",
            numeros=["Weap-7003"],
        ),
    )
    db.add(
        Negocio(
            chave="5597000000003",
            nome="Card do 7003",
            instancia="Weap-7003",
            etapa="respondeu",
        )
    )
    db.commit()
    try:
        assert contas.permitidos(g, db) == ["Weap-7001", "Weap-7002"]
        h = _h(client, gestor)
        r = client.get(f"{API}/funil/opcoes", headers=h).json()
        assert {n["id"] for n in r["numeros"]} >= {"Weap-7001", "Weap-7002"}
        assert "Weap-7003" not in {n["id"] for n in r["numeros"]}
        assert {x["id"] for x in r["responsaveis"]} == {str(g.id), str(vend.id)}
        cards = client.get(f"{API}/funil/", headers=h).json()["colunas"]
        nomes = {c["nome"] for col_ in cards for c in col_["cards"]}
        assert {"Card do 7001", "Card do 7002"} <= nomes and "Card do 7003" not in nomes

        hv = user_authentication_headers(
            client=client, email=vend.email, password=senha
        )
        r = client.get(f"{API}/funil/opcoes", headers=hv).json()
        assert {n["id"] for n in r["numeros"]} == {"Weap-7002"}
        # vendedor: ele e o gestor dele, nunca os outros vendedores
        assert {x["id"] for x in r["responsaveis"]} == {str(vend.id), str(g.id)}
        card = db.exec(select(Negocio).where(Negocio.chave == "5597000000002")).one()
        r = client.patch(
            f"{API}/funil/{card.id}", headers=hv, json={"responsavel_id": str(outro.id)}
        )
        assert r.status_code == 403
    finally:
        db.execute(delete(User).where(col(User.id).in_([vend.id, outro.id])))
        db.commit()


def test_numero_passado_para_outro_leva_os_cards_antigos(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    gestor: dict[str, Any],
) -> None:
    """Número do Fabiano passado para o Cesar: os cards antigos deixam de mostrar o Fabiano."""
    fab = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(),
            password=random_lower_string(),
            perfil="vendedor",
            numeros=["Weap-7002"],
        ),
    )
    card = db.exec(select(Negocio).where(Negocio.chave == "5597000000002")).one()
    card.responsavel_id = fab.id
    db.add(card)
    db.commit()
    g = gestor["user"]
    try:
        r = client.patch(
            f"{API}/users/{fab.id}",
            headers=superuser_token_headers,
            json={"numeros": []},
        )
        assert r.status_code == 200
        r = client.patch(
            f"{API}/users/{g.id}",
            headers=superuser_token_headers,
            json={"numeros": ["Weap-7001", "Weap-7002"]},
        )
        assert r.status_code == 200
        db.refresh(card)
        assert card.responsavel_id == g.id
    finally:
        db.execute(delete(User).where(col(User.id) == fab.id))
        db.commit()
