"""Créditos de leads, telefone e e-mail borrados, termos de uso e lista de descadastro."""

import os
from collections.abc import Generator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlmodel import Session, col, delete

from app import creditos, crud, termos
from app.core.config import settings
from app.leads import repo
from app.models import Aceite, Consumo, ConsumoLead, Conta, User, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

API = settings.API_V1_STR
URL = os.environ.get("AGENTE_DB_URL_TESTE", "")
# a planilha do teste vem do repo de mentira; os marcados só precisam existir
MARCADOS = {"filtros": {}, "cnpjs": ["00000000000000"]}


def test_contatos_borrados_para_cliente() -> None:
    lead = {
        "telefone1": "(41) 99134-8881",
        "telefone2": "(41) 3333-4444",
        "whatsapp": "41991348881",
        "email": "joao@silva.com.br",
    }
    assert creditos.esconde_contatos(1, lead) == lead
    # o número e o e-mail de verdade não saem do servidor; só o DDD fica
    assert creditos.esconde_contatos(2, lead) == {
        "telefone1": "(41) 90000-0000",
        "telefone2": "(41) 3000-0000",
        "whatsapp": "41900000000",
        "email": "contato@empresa.com.br",
        "oculto": True,
    }
    sem = {"telefone1": "", "telefone2": "", "whatsapp": "", "email": ""}
    assert creditos.esconde_contatos(2, sem) == sem | {"oculto": True}


def test_inicio_do_mes_no_horario_de_brasilia() -> None:
    # 1º de dezembro, 1h UTC = 30 de novembro, 22h em Brasília: ainda é novembro
    agora = datetime.fromisoformat("2026-12-01T01:00:00+00:00")
    assert creditos.inicio_do_mes(agora).isoformat() == "2026-11-01T00:00:00-03:00"


@pytest.fixture()
def conta(db: Session, client: TestClient) -> Generator[dict[str, Any], None, None]:
    c = Conta(nome="Conta Créditos", leads_mes=10)
    db.add(c)
    db.commit()
    db.refresh(c)
    senha = random_lower_string()
    u = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=senha, perfil="admin", conta_id=c.id
        ),
    )
    h = user_authentication_headers(client=client, email=u.email, password=senha)
    yield {"conta": c, "user": u, "h": h}
    db.execute(delete(ConsumoLead).where(col(ConsumoLead.conta_id) == c.id))
    db.execute(delete(Consumo).where(col(Consumo.conta_id) == c.id))
    db.execute(delete(Aceite).where(col(Aceite.conta_id) == c.id))
    db.execute(delete(User).where(col(User.conta_id) == c.id))
    db.execute(delete(Conta).where(col(Conta.id) == c.id))
    db.commit()


def _linhas(n: int, de: int = 0) -> list[dict[str, Any]]:
    return [
        {
            "nome": f"Empresa {i}",
            "whatsapp": f"4199000{i:04d}",
            "no_disparo": False,
            "endereco": "",
            "atividade": "",
            "decisor": "",
            "email": "",
            "cnpj": f"{i:014d}",
            "nota": 50,
            "cidade": "Curitiba",
            "uf": "PR",
        }
        for i in range(de, de + n)
    ]


def test_planilha_gasta_creditos(
    client: TestClient,
    db: Session,
    conta: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c, h = conta["conta"], conta["h"]
    monkeypatch.setattr(
        repo,
        "planilha_em_lotes",
        lambda s, f, cnpjs, **kw: iter([_linhas(5), _linhas(3, de=5)]),
    )
    # conta de cliente só baixa os marcados
    r = client.post(f"{API}/leads/planilha", headers=h, json={"filtros": {"uf": "PR"}})
    assert r.status_code == 422
    r = client.post(f"{API}/leads/planilha", headers=h, json=MARCADOS)
    assert r.status_code == 200
    assert creditos.usados(db, c.id) == 8
    minha = client.get(f"{API}/contas/minha", headers=h).json()
    assert (minha["leads_mes"], minha["usados_mes"]) == (10, 8)
    # sobram 2: uma lista de 8 leads novos não cabe mais
    monkeypatch.setattr(
        repo, "planilha_em_lotes", lambda s, f, cnpjs, **kw: iter([_linhas(8, de=8)])
    )
    r = client.post(f"{API}/leads/planilha", headers=h, json=MARCADOS)
    assert r.status_code == 402
    assert "2 créditos" in r.json()["detail"]
    assert creditos.usados(db, c.id) == 8


def test_mesmo_lead_nao_gasta_duas_vezes_no_mes(
    client: TestClient,
    db: Session,
    conta: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c, h = conta["conta"], conta["h"]
    lotes = {"agora": [_linhas(6)]}
    monkeypatch.setattr(
        repo, "planilha_em_lotes", lambda s, f, cnpjs, **kw: iter(lotes["agora"])
    )
    assert (
        client.post(f"{API}/leads/planilha", headers=h, json=MARCADOS).status_code
        == 200
    )
    assert creditos.usados(db, c.id) == 6
    # baixar os mesmos 6 de novo não gasta
    assert (
        client.post(f"{API}/leads/planilha", headers=h, json=MARCADOS).status_code
        == 200
    )
    assert creditos.usados(db, c.id) == 6
    # 4 repetidos e 4 novos: gasta só os 4 novos (e cabe nos 4 que sobram)
    lotes["agora"] = [_linhas(8, de=2)]
    assert (
        client.post(f"{API}/leads/planilha", headers=h, json=MARCADOS).status_code
        == 200
    )
    assert creditos.usados(db, c.id) == 10
    assert creditos.a_cobrar(db, c.id, [f"{i:014d}" for i in range(12)]) == [
        f"{i:014d}" for i in (10, 11)
    ]
    # mandar ao disparo quem já saiu na planilha não gasta; quem é novo gasta
    monkeypatch.setattr(
        "app.api.routes.leads._instancias_da_conta", lambda s, cid, esc: ["x"]
    )
    monkeypatch.setattr(
        "app.api.routes.leads._linhas_do_pedido", lambda s, u, p: _linhas(10)
    )
    monkeypatch.setattr(
        repo,
        "mandar_para_fila",
        lambda linhas, por, inst: {
            "adicionados": len(linhas),
            "cnpjs": [r["cnpj"] for r in linhas],
            "ja_no_disparo": 0,
            "sem_whatsapp": 0,
        },
    )
    r = client.post(f"{API}/leads/disparo", headers=h, json={"filtros": {}})
    assert r.status_code == 200, r.text
    assert creditos.usados(db, c.id) == 10


def test_so_admin_da_weap_libera_planilha_completa(
    client: TestClient,
    db: Session,
    conta: dict[str, Any],
    superuser_token_headers: dict[str, str],
) -> None:
    u, h = conta["user"], conta["h"]
    # o administrador do cliente não consegue se liberar
    r = client.patch(f"{API}/users/{u.id}", headers=h, json={"exporta_tudo": True})
    assert r.status_code == 200
    assert r.json()["exporta_tudo"] is False
    r = client.post(
        f"{API}/users/",
        headers=h,
        json={
            "email": random_email(),
            "password": random_lower_string(),
            "exporta_tudo": True,
        },
    )
    assert r.status_code == 200
    assert r.json()["exporta_tudo"] is False
    novo = r.json()["id"]
    # o administrador da WEAP libera
    r = client.patch(
        f"{API}/users/{u.id}",
        headers=superuser_token_headers,
        json={"exporta_tudo": True},
    )
    assert r.json()["exporta_tudo"] is True
    # mexer em outro campo não desliga
    r = client.patch(
        f"{API}/users/{u.id}", headers=superuser_token_headers, json={"full_name": "X"}
    )
    assert r.json()["exporta_tudo"] is True
    db.execute(delete(User).where(col(User.id) == novo))
    db.commit()


def test_weap_nao_tem_limite(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        repo, "planilha_em_lotes", lambda s, f, cnpjs, **kw: iter([_linhas(50)])
    )
    r = client.post(
        f"{API}/leads/planilha", headers=superuser_token_headers, json={"filtros": {}}
    )
    assert r.status_code == 200


def test_termos(
    client: TestClient, conta: dict[str, Any], superuser_token_headers: dict[str, str]
) -> None:
    h = conta["h"]
    assert client.get(f"{API}/contas/minha", headers=h).json()["termos_pendente"]
    t = client.get(f"{API}/contas/termos", headers=h).json()
    assert t["versao"] == termos.VERSAO and "LGPD" in t["texto"]
    r = client.post(f"{API}/contas/termos/aceitar?versao=velha", headers=h)
    assert r.status_code == 409
    r = client.post(f"{API}/contas/termos/aceitar?versao={termos.VERSAO}", headers=h)
    assert r.json()["termos_pendente"] is False
    assert not client.get(
        f"{API}/contas/minha", headers=superuser_token_headers
    ).json()["termos_pendente"]


@pytest.fixture()
def agente(monkeypatch: pytest.MonkeyPatch) -> Generator[Any, None, None]:
    if not URL:
        pytest.skip("sem banco do agente de teste (AGENTE_DB_URL_TESTE)")
    eng = create_engine(URL)
    with eng.connect() as c:
        if not c.execute(
            text("SELECT to_regclass('sdr_descadastro') IS NOT NULL")
        ).scalar():
            pytest.skip("banco do agente sem sdr_descadastro")
    monkeypatch.setattr(settings, "AGENTE_DB_URL", URL)
    repo._engine_agente.cache_clear()
    yield eng
    with eng.begin() as c:
        c.execute(text("DELETE FROM sdr_descadastro WHERE chave LIKE '55417777%'"))
        c.execute(text("DELETE FROM sdr_fila WHERE chave LIKE '55417777%'"))
        c.execute(text("DELETE FROM sdr_leads WHERE chave LIKE '55417777%'"))
    repo._engine_agente.cache_clear()


def test_descadastro(
    client: TestClient, superuser_token_headers: dict[str, str], agente: Any
) -> None:
    h = superuser_token_headers
    with agente.begin() as c:
        c.execute(
            text(
                "INSERT INTO sdr_fila (chave, telefone, nome_empresa) "
                "VALUES (sdr_chave('5541977770001'), '5541977770001@s.whatsapp.net', 'Na fila')"
            )
        )
    r = client.post(
        f"{API}/leads/descadastro",
        headers=h,
        json={"telefone": "41 97777-0001", "motivo": "pediu por e-mail"},
    )
    assert r.status_code == 201, r.text
    assert (
        client.post(
            f"{API}/leads/descadastro", headers=h, json={"telefone": "41977770001"}
        ).status_code
        == 409
    )
    lista = client.get(f"{API}/leads/descadastro?busca=77770001", headers=h).json()
    assert [(x["origem"], x["motivo"]) for x in lista] == [
        ("manual", "pediu por e-mail")
    ]
    chave = lista[0]["chave"]
    assert chave in repo.chaves_no_disparo({chave})
    with agente.begin() as c:
        # quem esperava na fila sai dela, e não entra de novo
        st = c.execute(
            text("SELECT status FROM sdr_fila WHERE chave = :c"), {"c": chave}
        ).scalar()
        assert st == "pulado"
        c.execute(text("DELETE FROM sdr_fila WHERE chave = :c"), {"c": chave})
        n = c.execute(
            text(
                "INSERT INTO sdr_fila (chave, telefone) VALUES (:c, '5541977770001@s.whatsapp.net') "
                "RETURNING id"
            ),
            {"c": chave},
        ).fetchall()
        assert n == []
        # o agente marcou opt_out em outro lead: entra na lista sozinho
        c.execute(
            text(
                "INSERT INTO sdr_leads (chave, telefone, instancia, opt_out) "
                "VALUES (sdr_chave('5541977770002'), '5541977770002', 'Weap-1111', true)"
            )
        )
    lista = client.get(f"{API}/leads/descadastro?busca=77770002", headers=h).json()
    assert [x["origem"] for x in lista] == ["agente"]
    assert (
        client.delete(
            f"{API}/leads/descadastro/{lista[0]['chave']}", headers=h
        ).status_code
        == 422
    )
    assert (
        client.delete(f"{API}/leads/descadastro/{chave}", headers=h).status_code == 204
    )


def test_termos_e_privacidade_sem_login(client: TestClient) -> None:
    t = client.get(f"{API}/contas/termos").json()
    p = client.get(f"{API}/contas/privacidade").json()
    assert t["versao"] == p["versao"] == termos.VERSAO
    assert "(/privacidade)" in t["texto"]
    assert "Suboperadores" in p["texto"] or "suboperadores" in p["texto"]
    # nada de campo por preencher no que o cliente vai aceitar
    assert "PREENCHER" not in t["texto"] + p["texto"]
