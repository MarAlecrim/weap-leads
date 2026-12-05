"""Conversa pelo CRM: responder pela Evolution (httpx.post trocado), assumir e devolver para a IA, e a
caixa de conversas. Usa o banco do agente de teste (AGENTE_DB_URL_TESTE, administrador) e, se houver,
AGENTE_DB_URL_TESTE_CRM (usuário leads_crm, com o SQL n8n/atualizacao-conversa-no-crm rodado)."""

import os
from collections.abc import Generator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlmodel import Session, col, delete, select

from app import crud
from app.core.config import settings
from app.leads import evolution, repo, whatsapp
from app.models import Negocio, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

URL = os.environ.get("AGENTE_DB_URL_TESTE", "")
URL_CRM = os.environ.get("AGENTE_DB_URL_TESTE_CRM", "")
API = f"{settings.API_V1_STR}/funil"
CHAVE = "5599988887777"


def _usa(monkeypatch: pytest.MonkeyPatch, url: str | None) -> None:
    monkeypatch.setattr(settings, "AGENTE_DB_URL", url)
    repo._engine_agente.cache_clear()


class _Resp:
    def __init__(self, dados: Any, status: int = 200) -> None:
        self._dados, self.status_code = dados, status
        self.text = str(dados)

    def json(self) -> Any:
        return self._dados


@pytest.fixture()
def envios(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setattr(settings, "EVOLUTION_APIS", "https://zap.x|k1")
    feitos: list[dict[str, Any]] = []

    def post(
        url: str, headers: dict[str, str], json: dict[str, Any], **_kw: Any
    ) -> _Resp:
        feitos.append({"url": url, "apikey": headers["apikey"], **json})
        if json["text"] == "falha":
            return _Resp({"error": "instance not connected"}, 400)
        return _Resp({"key": {"id": f"MSG{len(feitos)}"}})

    monkeypatch.setattr(httpx, "post", post)
    return feitos


@pytest.fixture()
def agente(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> Generator[Engine, None, None]:
    if not URL:
        pytest.skip("sem banco do agente de teste (AGENTE_DB_URL_TESTE)")
    eng = create_engine(URL)

    def limpa() -> None:
        with eng.begin() as c:
            c.execute(text("DELETE FROM sdr_leads WHERE chave LIKE '5599%'"))
        db.execute(delete(Negocio).where(col(Negocio.chave).like("5599%")))
        db.commit()

    limpa()
    with eng.begin() as c:
        lid = c.execute(
            text(
                """INSERT INTO sdr_leads (chave, telefone, whatsapp, instancia, nome_empresa, status,
                                          ultimo_contato_em, ultima_resposta_em)
                   VALUES (:k, '43 98888-7777', '5543988887777', 'Teste-7777', 'Oficina do Zé',
                           'respondeu', now() - interval '1 hour', now() - interval '30 minutes')
                   RETURNING id"""
            ),
            {"k": CHAVE},
        ).scalar()
        c.execute(
            text(
                """INSERT INTO sdr_mensagens (lead_id, instancia, direcao, autor, texto, criado_em) VALUES
                   (:id, 'Teste-7777', 'out', 'disparo', 'Oi, tudo bem?', now() - interval '1 hour'),
                   (:id, 'Teste-7777', 'in', 'lead', 'Quanto custa um site?', now() - interval '30 minutes')"""
            ),
            {"id": lid},
        )
    db.add(
        Negocio(
            chave=CHAVE,
            nome="Oficina do Zé",
            etapa="respondeu",
            instancia="Teste-7777",
            telefone="5543988887777",
        )
    )
    db.commit()
    _usa(monkeypatch, URL_CRM or URL)
    yield eng
    limpa()
    repo._engine_agente.cache_clear()


def _id(db: Session) -> int:
    db.expire_all()
    n = db.exec(select(Negocio).where(Negocio.chave == CHAVE)).one()
    return int(n.id)


def _lead(eng: Engine) -> Any:
    with eng.connect() as c:
        return c.execute(
            text("SELECT ia_pausada, status FROM sdr_leads WHERE chave = :k"),
            {"k": CHAVE},
        ).one()


def test_numero_whatsapp() -> None:
    assert whatsapp.numero_whatsapp("(43) 98888-7777") == "5543988887777"
    assert whatsapp.numero_whatsapp("4388887777") == "554388887777"
    assert whatsapp.numero_whatsapp("5543988887777") == "5543988887777"
    assert whatsapp.numero_whatsapp(None) == ""


def test_responde_pausa_e_devolve(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    agente: Engine,
    envios: list[dict[str, Any]],
) -> None:
    nid = _id(db)
    h = superuser_token_headers
    # A conversa aparece na caixa, esperando (a IA não respondeu em 15 min)
    r = client.get(f"{settings.API_V1_STR}/conversas/", headers=h)
    assert r.status_code == 200, r.text
    item = next(i for i in r.json()["itens"] if i["negocio_id"] == nid)
    assert item["esperando"] and item["ultima_autor"] == "lead"

    f = client.get(f"{API}/{nid}", headers=h).json()
    assert f["pode_responder"] and not f["ia_pausada"]

    r = client.post(
        f"{API}/{nid}/mensagens", headers=h, json={"texto": "  Oi! Sou o Márcio.  "}
    )
    assert r.status_code == 200, r.text
    assert envios == [
        {
            "url": "https://zap.x/message/sendText/Teste-7777",
            "apikey": "k1",
            "number": "5543988887777",
            "text": "Oi! Sou o Márcio.",
        }
    ]
    f = r.json()
    assert f["ia_pausada"]
    ultima = f["mensagens"][-1]
    assert (ultima["autor"], ultima["texto"]) == ("humano", "Oi! Sou o Márcio.")
    assert ultima["usuario"]  # quem escreveu, do CRM
    assert tuple(_lead(agente)) == (True, "humano")
    with agente.connect() as c:
        assert (
            c.execute(
                text("SELECT count(*) FROM sdr_mensagens WHERE msg_id = 'MSG1'")
            ).scalar()
            == 1
        )

    # Já respondida: sai do "esperando"
    r = client.get(
        f"{settings.API_V1_STR}/conversas/", headers=h, params={"so_esperando": True}
    )
    assert nid not in [i["negocio_id"] for i in r.json()["itens"]]

    # Devolve para a IA (mesma regra do link "Reativar IA")
    r = client.post(f"{API}/{nid}/ia", headers=h, json={"ligada": True})
    assert r.status_code == 200, r.text
    assert not r.json()["ia_pausada"]
    assert tuple(_lead(agente)) == (False, "respondeu")

    # Assume de novo sem escrever
    r = client.post(f"{API}/{nid}/ia", headers=h, json={"ligada": False})
    assert r.json()["ia_pausada"]
    assert tuple(_lead(agente)) == (True, "humano")


def test_evolution_recusa_nao_grava(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    agente: Engine,
    envios: list[dict[str, Any]],
) -> None:
    nid = _id(db)
    r = client.post(
        f"{API}/{nid}/mensagens",
        headers=superuser_token_headers,
        json={"texto": "falha"},
    )
    assert r.status_code == 502
    assert "desconectado" in r.json()["detail"]
    assert len(envios) == 1
    assert tuple(_lead(agente)) == (False, "respondeu")


def test_opt_out_nao_envia(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    agente: Engine,
    envios: list[dict[str, Any]],
) -> None:
    with agente.begin() as c:
        c.execute(
            text("UPDATE sdr_leads SET opt_out = true WHERE chave = :k"), {"k": CHAVE}
        )
    nid = _id(db)
    h = superuser_token_headers
    assert not client.get(f"{API}/{nid}", headers=h).json()["pode_responder"]
    r = client.post(f"{API}/{nid}/mensagens", headers=h, json={"texto": "Oi"})
    assert r.status_code == 409
    assert envios == []


def test_vendedor_de_outro_numero_nao_ve(
    client: TestClient,
    db: Session,
    agente: Engine,
    envios: list[dict[str, Any]],
) -> None:
    nid = _id(db)
    email, senha = random_email(), random_lower_string()
    crud.create_user(
        session=db,
        user_create=UserCreate(
            email=email, password=senha, perfil="vendedor", numeros=["Outro-1234"]
        ),
    )
    h = user_authentication_headers(client=client, email=email, password=senha)
    r = client.post(f"{API}/{nid}/mensagens", headers=h, json={"texto": "Oi"})
    assert r.status_code == 404
    r = client.get(f"{settings.API_V1_STR}/conversas/", headers=h)
    assert nid not in [i["negocio_id"] for i in r.json()["itens"]]
    assert envios == []
    assert tuple(_lead(agente)) == (False, "respondeu")


def test_filtra_por_etapa(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    agente: Engine,  # noqa: ARG001
) -> None:
    nid = _id(db)
    h = superuser_token_headers
    url = f"{settings.API_V1_STR}/conversas/"

    def ids(etapa: str) -> list[int]:
        r = client.get(url, headers=h, params={"etapa": etapa})
        assert r.status_code == 200, r.text
        return [i["negocio_id"] for i in r.json()["itens"]]

    assert nid in ids("respondeu")
    assert nid in ids("sem_perdidos")
    assert nid not in ids("interessado")
    n = db.get(Negocio, nid)
    assert n
    n.etapa, n.movido_manual = "perdido", True
    db.add(n)
    db.commit()
    assert nid not in ids("sem_perdidos")
    assert nid in ids("perdido")
    assert nid in ids("")


def test_etapa_invalida(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.get(
        f"{settings.API_V1_STR}/conversas/",
        headers=superuser_token_headers,
        params={"etapa": "xyz"},
    )
    assert r.status_code == 422


def test_sem_banco_do_agente(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _usa(monkeypatch, None)
    r = client.get(f"{settings.API_V1_STR}/conversas/", headers=superuser_token_headers)
    assert r.status_code == 200
    assert r.json() == {"disponivel": False, "esperando": 0, "itens": []}


def test_servidor_da_instancia(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "EVOLUTION_APIS", "https://a.x|k1;https://b.x|k2")
    evolution._cache.update(em=0.0, estados=None)
    evolution._onde.clear()

    def get(url: str, **_kw: Any) -> Any:
        nome = "Weap-1" if "a.x" in url else "Weap-2"
        return type(
            "R",
            (),
            {
                "raise_for_status": lambda s: None,
                "json": lambda s: [{"name": nome, "connectionStatus": "open"}],
            },
        )()

    monkeypatch.setattr(httpx, "get", get)
    assert evolution.servidor_de("Weap-2") == ("https://b.x", "k2")
    assert evolution.servidor_de("Nenhum") is None
