"""Tela Conectar meu WhatsApp, com a Evolution de mentira."""

import os
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlmodel import Session, col, delete

from app import contas, crud
from app.core.config import settings
from app.leads import evolution, repo
from app.models import Conta, ContaNumero, User, UserCreate, WhatsappPendente
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

API = settings.API_V1_STR
URL = os.environ.get("AGENTE_DB_URL_TESTE", "")


class EvolutionFalsa:
    def __init__(self) -> None:
        self.estados: dict[str, str] = {}
        self.criadas: list[str] = []
        self.apagadas: list[str] = []

    def instalar(self, mp: pytest.MonkeyPatch) -> None:
        mp.setattr(evolution, "criar_instancia", self.criar)
        mp.setattr(evolution, "estado", lambda i: self.estados.get(i, "não achado"))
        mp.setattr(evolution, "qr_code", lambda i: "data:image/png;base64,QR2")
        mp.setattr(evolution, "numero_de", lambda i: "5541988887777")
        mp.setattr(
            evolution, "desconectar", lambda i: self.estados.update({i: "desconectado"})
        )
        mp.setattr(evolution, "apagar", self.apagadas.append)
        mp.setattr(
            evolution,
            "conexoes",
            lambda: {"configurado": True, "estados": dict(self.estados), "falhas": []},
        )

    def criar(self, instancia: str) -> str:
        self.criadas.append(instancia)
        self.estados[instancia] = "conectando"
        return "data:image/png;base64,QR1"


@pytest.fixture()
def cenario(
    db: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> Generator[dict[str, Any], None, None]:
    if not URL:
        pytest.skip("sem banco do agente de teste (AGENTE_DB_URL_TESTE)")
    monkeypatch.setattr(settings, "AGENTE_DB_URL", URL)
    repo._engine_agente.cache_clear()
    evo = EvolutionFalsa()
    evo.instalar(monkeypatch)
    conta = Conta(nome="Loja Zap")
    db.add(conta)
    db.commit()
    db.refresh(conta)
    senha = random_lower_string()
    admin = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=senha, perfil="admin", conta_id=conta.id
        ),
    )
    h = user_authentication_headers(client=client, email=admin.email, password=senha)
    yield {"conta": conta, "h": h, "evo": evo}
    eng = create_engine(URL)
    with eng.begin() as c:
        c.execute(
            text(
                "DELETE FROM sdr_instancias WHERE instancia LIKE 'Clientto-%' "
                "OR instancia LIKE 'Weap-______'"
            )
        )
    db.execute(delete(WhatsappPendente))
    db.execute(delete(ContaNumero).where(col(ContaNumero.conta_id) == conta.id))
    db.execute(delete(User).where(col(User.conta_id) == conta.id))
    db.execute(delete(Conta).where(col(Conta.id) == conta.id))
    db.commit()
    repo._engine_agente.cache_clear()


def test_conecta_numero_pelo_qr_code(
    client: TestClient, db: Session, cenario: dict[str, Any]
) -> None:
    h, conta, evo = cenario["h"], cenario["conta"], cenario["evo"]
    r = client.post(
        f"{API}/whatsapp/",
        headers=h,
        json={"responsavel": "Dono da Loja", "aviso": "41 99999-0000", "aceite": True},
    )
    assert r.status_code == 201, r.text
    novo = r.json()
    inst = novo["instancia"]
    assert inst.startswith(f"Clientto-{conta.id}-")
    assert novo["qr"] == "data:image/png;base64,QR1"
    assert evo.criadas == [inst]

    lista = client.get(f"{API}/whatsapp/", headers=h).json()
    assert [(n["instancia"], n["estado"], n["pendente"]) for n in lista] == [
        (inst, "aguardando", True)
    ]
    # ainda não leu: QR novo
    r = client.get(f"{API}/whatsapp/{inst}/qr", headers=h).json()
    assert (r["estado"], r["qr"]) == ("aguardando", "data:image/png;base64,QR2")

    # celular leu o QR code
    evo.estados[inst] = "conectado"
    r = client.get(f"{API}/whatsapp/{inst}/qr", headers=h).json()
    assert (r["estado"], r["numero"]) == ("conectado", "5541988887777")
    assert db.get(WhatsappPendente, inst) is None
    db.expire_all()
    assert contas.numeros(db, conta.id) == [inst]
    linha = next(n for n in repo.numeros() or [] if n["instancia"] == inst)
    assert (linha["numero"], linha["responsavel"], linha["aviso"], linha["ativo"]) == (
        "5541988887777",
        "Dono da Loja",
        "5541999990000",
        True,
    )
    lista = client.get(f"{API}/whatsapp/", headers=h).json()
    assert [(n["instancia"], n["estado"], n["pendente"]) for n in lista] == [
        (inst, "conectado", False)
    ]
    # o número novo começa aquecendo: 20 contatos no primeiro dia
    assert (
        lista[0]["enviados_hoje"],
        lista[0]["limite_hoje"],
        lista[0]["pausado"],
    ) == (
        0,
        20,
        "",
    )
    # desconectar mantém o cadastro
    r = client.post(f"{API}/whatsapp/{inst}/desconectar", headers=h)
    assert r.json()["estado"] == "desconectado"
    # excluir apaga do disparo, da conta e da Evolution
    assert client.delete(f"{API}/whatsapp/{inst}", headers=h).status_code == 204
    assert evo.apagadas == [inst]
    db.expire_all()
    assert contas.numeros(db, conta.id) == []
    assert inst not in [n["instancia"] for n in repo.numeros() or []]
    assert client.get(f"{API}/whatsapp/", headers=h).json() == []
    assert client.delete(f"{API}/whatsapp/{inst}", headers=h).status_code == 404


def test_weap_exclui_numero_de_cliente(
    client: TestClient,
    db: Session,
    cenario: dict[str, Any],
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
) -> None:
    h, evo = cenario["h"], cenario["evo"]
    inst = client.post(
        f"{API}/whatsapp/",
        headers=h,
        json={"responsavel": "Dono", "aviso": "41999990000", "aceite": True},
    ).json()["instancia"]
    evo.estados[inst] = "conectado"
    client.get(f"{API}/whatsapp/{inst}/qr", headers=h)
    # vendedor não apaga
    assert (
        client.delete(
            f"{API}/whatsapp/{inst}", headers=normal_user_token_headers
        ).status_code
        == 403
    )
    r = client.delete(f"{API}/whatsapp/{inst}", headers=superuser_token_headers)
    assert r.status_code == 204, r.text
    assert evo.apagadas == [inst]
    db.expire_all()
    assert db.get(ContaNumero, inst) is None
    assert inst not in [n["instancia"] for n in repo.numeros() or []]


def test_cancela_e_nao_mexe_em_numero_de_outra_conta(
    client: TestClient,
    cenario: dict[str, Any],
    superuser_token_headers: dict[str, str],
) -> None:
    h, evo = cenario["h"], cenario["evo"]
    inst = client.post(
        f"{API}/whatsapp/",
        headers=h,
        json={"responsavel": "Dono", "aviso": "41999990000", "aceite": True},
    ).json()["instancia"]
    # a WEAP não vê nem mexe no número que o cliente está conectando
    assert (
        client.get(
            f"{API}/whatsapp/{inst}/qr", headers=superuser_token_headers
        ).status_code
        == 404
    )
    assert inst not in [
        n["instancia"]
        for n in client.get(f"{API}/whatsapp/", headers=superuser_token_headers).json()
    ]
    assert client.delete(f"{API}/whatsapp/{inst}", headers=h).status_code == 204
    assert evo.apagadas == [inst]
    assert client.get(f"{API}/whatsapp/", headers=h).json() == []


def test_aviso_invalido(client: TestClient, cenario: dict[str, Any]) -> None:
    r = client.post(
        f"{API}/whatsapp/",
        headers=cenario["h"],
        json={"responsavel": "Dono", "aviso": "123456789", "aceite": True},
    )
    assert r.status_code == 422
    assert cenario["evo"].criadas == []


def test_precisa_aceitar_o_aviso(client: TestClient, cenario: dict[str, Any]) -> None:
    r = client.post(
        f"{API}/whatsapp/",
        headers=cenario["h"],
        json={"responsavel": "Dono", "aviso": "41999990000"},
    )
    assert r.status_code == 422
    assert "aceite" in r.json()["detail"]
    assert cenario["evo"].criadas == []


def test_pausa_automatica_e_a_weap_retoma(
    client: TestClient,
    cenario: dict[str, Any],
    superuser_token_headers: dict[str, str],
) -> None:
    h, evo = cenario["h"], cenario["evo"]
    inst = client.post(
        f"{API}/whatsapp/",
        headers=h,
        json={"responsavel": "Dono", "aviso": "41999990000", "aceite": True},
    ).json()["instancia"]
    evo.estados[inst] = "conectado"
    client.get(f"{API}/whatsapp/{inst}/qr", headers=h)
    eng = create_engine(URL)
    with eng.begin() as c:
        c.execute(
            text(
                "INSERT INTO sdr_leads (chave, telefone, instancia) "
                "SELECT '554177770' || n, '554177770' || n, :i FROM generate_series(1, 3) n"
            ),
            {"i": inst},
        )
        c.execute(
            text(
                "INSERT INTO sdr_descadastro (chave, origem) "
                "SELECT '554177770' || n, 'opt_out' FROM generate_series(1, 3) n"
            )
        )
        c.execute(text("SELECT count(*) FROM sdr_clientes_para_disparar()"))
    try:
        n = client.get(f"{API}/whatsapp/", headers=h).json()[0]
        assert n["pausado"] == "3 pedidos para parar nas últimas 24 horas"
        # o cliente não retoma; a WEAP vê a pausa em Admin → Números e retoma
        r = client.post(f"{API}/leads/numeros/{inst}/retomar", headers=h)
        assert r.status_code in (401, 403)
        todos = client.get(
            f"{API}/leads/numeros?todas=true", headers=superuser_token_headers
        ).json()
        assert next(x for x in todos if x["instancia"] == inst)["pausado"]
        r = client.post(
            f"{API}/leads/numeros/{inst}/retomar", headers=superuser_token_headers
        )
        assert r.status_code == 204
        assert client.get(f"{API}/whatsapp/", headers=h).json()[0]["pausado"] == ""
        r = client.post(
            f"{API}/leads/numeros/{inst}/retomar", headers=superuser_token_headers
        )
        assert r.status_code == 422
    finally:
        with eng.begin() as c:
            c.execute(text("DELETE FROM sdr_descadastro WHERE chave LIKE '554177770%'"))
            c.execute(text("DELETE FROM sdr_leads WHERE chave LIKE '554177770%'"))
