"""Campanhas do disparo (sdr_campanhas no banco do agente). Precisa do banco weap_sdr de teste
com o SQL n8n/atualizacao-campanhas; sem ele, os testes são pulados. URL em AGENTE_DB_URL_TESTE."""

import os
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.api.routes import campanhas as rotas
from app.core.config import settings
from app.leads import campanhas, repo

URL = os.environ.get("AGENTE_DB_URL_TESTE", "")
NUMS = ["Teste-Camp-1", "Teste-Camp-2"]
API = f"{settings.API_V1_STR}/campanhas"


@pytest.fixture()
def agente(monkeypatch: pytest.MonkeyPatch):
    if not URL:
        pytest.skip("sem banco do agente de teste (AGENTE_DB_URL_TESTE)")
    eng = create_engine(URL)
    with eng.connect() as c:
        if not c.execute(
            text("SELECT to_regclass('sdr_campanhas') IS NOT NULL")
        ).scalar():
            pytest.skip("banco do agente sem sdr_campanhas")
    with eng.begin() as c:
        for n in NUMS:
            c.execute(
                text(
                    """INSERT INTO sdr_instancias (instancia, numero, responsavel_nome,
                              responsavel_whatsapp, tipo, ativo)
                       VALUES (:i, '5541900000001', 'Teste', '5541900000009', 'prospeccao', true)
                       ON CONFLICT (instancia) DO NOTHING"""
                ),
                {"i": n},
            )
    monkeypatch.setattr(settings, "AGENTE_DB_URL", URL)
    repo._engine_agente.cache_clear()
    yield eng
    repo._engine_agente.cache_clear()
    with eng.begin() as c:
        c.execute(text("DELETE FROM sdr_fila WHERE criado_por LIKE 'teste%'"))
        c.execute(
            text(
                "DELETE FROM sdr_fila WHERE campanha_id IN "
                "(SELECT id FROM sdr_campanhas WHERE nome LIKE 'Teste %')"
            )
        )
        c.execute(text("DELETE FROM sdr_campanhas WHERE nome LIKE 'Teste %'"))
        c.execute(
            text("DELETE FROM sdr_instancias WHERE instancia = ANY(:n)"), {"n": NUMS}
        )


def _linha(zap: str, no_disparo: bool = False) -> dict[str, Any]:
    return {
        "uf": "PR",
        "whatsapp": zap,
        "no_disparo": no_disparo,
        "nome": "Empresa Teste",
        "endereco": "Rua A, 1",
        "cidade": "Londrina",
        "atividade": "Oficina mecânica",
        "decisor": "Fulano",
        "email": "",
        "cnpj": "000000000001" + zap[-2:],
        "nota": 80,
    }


def _fila(eng: Any, campanha_id: int) -> dict[str, tuple[str, list[str]]]:
    with eng.connect() as c:
        return {
            r[0]: (r[1], r[2])
            for r in c.execute(
                text(
                    "SELECT chave, status, instancias FROM sdr_fila WHERE campanha_id = :id"
                ),
                {"id": campanha_id},
            )
        }


def test_pausar_retomar_e_encerrar(agente) -> None:
    cid = campanhas.criar(
        1,
        {"nome": "Teste Oficinas", "instancias": [NUMS[0]], "oferta": "Site"},
        "teste",
    )
    c = campanhas.obter(1, cid)
    assert c and c["situacao"] == "rascunho" and c["total"] == 0
    assert campanhas.obter(2, cid) is None  # outra conta não vê

    r = repo.mandar_para_fila(
        [_linha("43999880001"), _linha("43999880002")],
        "teste",
        [NUMS[0]],
        campanha_id=cid,
    )
    assert r["adicionados"] == 2
    campanhas.somar(cid, 2)
    c = campanhas.obter(1, cid)
    assert c and c["situacao"] == "rodando" and c["total"] == 2 and c["na_fila"] == 2

    assert campanhas.mudar(1, cid, "pausar") == 2
    assert {s for s, _ in _fila(agente, cid).values()} == {"pausado"}
    with pytest.raises(campanhas.SituacaoInvalida):
        campanhas.mudar(1, cid, "pausar")
    # completar com a campanha pausada: entra esperando a retomada
    repo.mandar_para_fila(
        [_linha("43999880003")], "teste", [NUMS[0]], campanha_id=cid, pausado=True
    )
    c = campanhas.obter(1, cid)
    assert c and c["pausados"] == 3 and c["na_fila"] == 0

    # trocar os números vale para quem ainda espera
    assert campanhas.alterar(
        1, cid, {"nome": "Teste Oficinas 2", "instancias": NUMS, "oferta": "Site"}
    )
    assert all(i == NUMS for _, i in _fila(agente, cid).values())

    assert campanhas.mudar(1, cid, "retomar") == 3
    assert {s for s, _ in _fila(agente, cid).values()} == {"novo"}

    # um saiu; encerrar tira da fila só os que não saíram
    with agente.begin() as cn:
        cn.execute(
            text(
                "UPDATE sdr_fila SET status = 'enviado', enviado_em = now(), instancia = :i "
                "WHERE chave = '554399880001'"
            ),
            {"i": NUMS[0]},
        )
    assert campanhas.mudar(1, cid, "encerrar") == 2
    assert list(_fila(agente, cid)) == ["554399880001"]
    c = campanhas.obter(1, cid)
    assert c and c["situacao"] == "encerrada" and c["enviados"] == 1
    with pytest.raises(campanhas.SituacaoInvalida):
        campanhas.alterar(1, cid, {"nome": "Teste X"})
    assert campanhas.mudar(1, 999_999, "pausar") is None


def test_rotas_da_campanha(
    agente,
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = superuser_token_headers
    leads = [_linha("43999880011"), _linha("43999880012"), _linha("43999880013")]
    monkeypatch.setattr(rotas, "_leads_do_filtro", lambda _s, _u, _c, q: leads[:q])
    r = client.post(
        f"{API}/",
        headers=h,
        json={
            "nome": "Teste Rota",
            "filtros": {"uf": "PR", "nicho": ""},
            "oferta": " Site ",
        },
    )
    assert r.status_code == 200, r.text
    c = r.json()
    assert (
        c["situacao"] == "rascunho"
        and c["filtros"] == {"uf": "PR"}
        and c["oferta"] == "Site"
    )

    # sem número não começa
    r = client.post(f"{API}/{c['id']}/iniciar", headers=h, json={"quantidade": 2})
    assert r.status_code == 422

    r = client.put(
        f"{API}/{c['id']}",
        headers=h,
        json={"nome": "Teste Rota", "filtros": {"uf": "PR"}, "instancias": [NUMS[1]]},
    )
    assert r.status_code == 200 and r.json()["instancias"] == [NUMS[1]]

    r = client.post(f"{API}/{c['id']}/iniciar", headers=h, json={"quantidade": 2})
    assert r.status_code == 200, r.text
    assert r.json()["adicionados"] == 2
    assert r.json()["campanha"]["situacao"] == "rodando"
    assert r.json()["campanha"]["na_fila"] == 2

    r = client.post(f"{API}/{c['id']}/iniciar", headers=h, json={"quantidade": 2})
    assert r.status_code == 409

    r = client.post(f"{API}/{c['id']}/pausar", headers=h)
    assert r.status_code == 200 and r.json()["pausados"] == 2

    # o "Mandar para o disparo" da busca também põe na campanha
    monkeypatch.setattr(
        "app.api.routes.leads._linhas_do_pedido", lambda _s, _u, _p: leads[2:]
    )
    r = client.post(
        f"{settings.API_V1_STR}/leads/disparo",
        headers=h,
        json={"cnpjs": [leads[2]["cnpj"]], "campanha_id": c["id"]},
    )
    assert r.status_code == 200 and r.json()["adicionados"] == 1, r.text
    assert list(_fila(agente, c["id"]).values()) == [("pausado", [NUMS[1]])] * 3

    r = client.get(f"{API}/", headers=h)
    assert r.status_code == 200 and r.json()["disponivel"]
    achou = [x for x in r.json()["campanhas"] if x["id"] == c["id"]]
    assert achou and achou[0]["total"] == 3

    r = client.post(f"{API}/{c['id']}/encerrar", headers=h)
    assert r.status_code == 200 and r.json()["pausados"] == 0
    r = client.post(f"{API}/{c['id']}/completar", headers=h, json={"quantidade": 1})
    assert r.status_code == 409
