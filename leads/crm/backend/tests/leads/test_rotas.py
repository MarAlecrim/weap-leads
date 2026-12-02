"""Rotas da busca. Precisa do banco com o schema receita (banco/01 a 05 do leads/)."""

import csv
import io
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import settings
from app.leads import notas, repo
from app.models import User


@pytest.fixture(scope="module", autouse=True)
def precisa_da_receita(db: Session) -> None:
    ok = db.execute(
        text("SELECT to_regclass('receita.perfil_oferta') IS NOT NULL")
    ).scalar()
    if not ok:
        pytest.skip("banco sem o schema receita")
    # deixa a tabela de notas pronta antes (senão a 1ª busca a refaz em segundo plano)
    assert notas.recalcular()
    notas._estado["checado"] = 0.0


def test_busca_pede_login(client: TestClient) -> None:
    assert client.get(f"{settings.API_V1_STR}/leads/").status_code == 401


def test_busca_ordenada_pela_nota(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.get(f"{settings.API_V1_STR}/leads/", headers=superuser_token_headers)
    assert r.status_code == 200
    notas = [x["nota"] for x in r.json()["data"]]
    assert notas == sorted(notas, reverse=True)
    assert all(0 <= n <= 100 for n in notas)


def test_opcoes(client: TestClient, superuser_token_headers: dict[str, str]) -> None:
    r = client.get(
        f"{settings.API_V1_STR}/leads/opcoes", headers=superuser_token_headers
    )
    assert r.status_code == 200
    assert sum(r.json()["pesos"].values()) == 100


def test_ficha_inexistente(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.get(
        f"{settings.API_V1_STR}/leads/00000000000000", headers=superuser_token_headers
    )
    assert r.status_code == 404


def _busca(client: TestClient, h: dict[str, str], **params: object) -> dict:
    r = client.get(
        f"{settings.API_V1_STR}/leads/",
        headers=h,
        params={"celular": False, **params},
    )
    assert r.status_code == 200
    return r.json()


def test_filtro_de_porte(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    todos = _busca(client, superuser_token_headers)["count"]
    soma = 0
    for faixa, nome in [
        ("mei", "MEI"),
        ("me", "Microempresa"),
        ("epp", "Pequeno porte"),
        ("media", "Média"),
        ("grande", "Grande"),
    ]:
        j = _busca(client, superuser_token_headers, porte=faixa)
        soma += j["count"]
        assert all(x["porte"] == nome for x in j["data"])
    # as cinco faixas cobrem a base sem repetir ninguém (fora quem não tem porte informado)
    assert soma <= todos
    dois = _busca(client, superuser_token_headers, porte=["mei", "grande"])["count"]
    assert (
        dois
        == _busca(client, superuser_token_headers, porte="mei")["count"]
        + _busca(client, superuser_token_headers, porte="grande")["count"]
    )


def test_filtro_de_capital(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    j = _busca(client, superuser_token_headers, capital_min=10000, capital_max=500000)
    assert all(10000 <= x["capital_social"] <= 500000 for x in j["data"])
    nada = _busca(client, superuser_token_headers, capital_min=10, capital_max=1)
    assert nada["count"] == 0


@pytest.mark.parametrize(
    "filtros",
    [
        repo.Filtros(),
        repo.Filtros(celular=False),
        repo.Filtros(celular=False, nota_min=60),
        repo.Filtros(oferta="site", celular=False),
        repo.Filtros(celular=False, porte=["me", "mei"]),
        repo.Filtros(oferta="inexistente", email=True, celular=False),
        repo.Filtros(celular=False, uf="PR"),
    ],
)
def test_nota_guardada_igual_a_calculada(
    db: Session, monkeypatch: pytest.MonkeyPatch, filtros: repo.Filtros
) -> None:
    rapida, total_rapida = repo.buscar(db, filtros)
    assert notas.coluna(db, repo._oferta(filtros)) is not None
    monkeypatch.setattr(notas, "coluna", lambda *_: None)
    lenta, total_lenta = repo.buscar(db, filtros)
    assert total_rapida == total_lenta
    assert [(x["cnpj"], x["nota"], x["motivos"]) for x in rapida] == [
        (x["cnpj"], x["nota"], x["motivos"]) for x in lenta
    ]


def test_notas_refeitas_quando_clientes_mudam(db: Session) -> None:
    marca = notas._marca(db)
    db.execute(text("UPDATE receita.clientes_weap SET ofertas = ofertas || '{teste}'"))
    try:
        assert notas._marca(db) != marca
        assert not notas._em_dia(db)
    finally:
        db.rollback()
    assert notas._em_dia(db)


def test_filtro_de_estado(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    h = superuser_token_headers
    ufs = client.get(f"{settings.API_V1_STR}/leads/opcoes", headers=h).json()["ufs"]
    todos = _busca(client, h)["count"]
    soma = 0
    for u in ufs:
        j = _busca(client, h, uf=u["id"])
        soma += j["count"]
        assert all(x["uf"] == u["id"] for x in j["data"])
    assert soma == todos
    # minúsculo também vale
    if ufs:
        assert (
            _busca(client, h, uf=ufs[0]["id"].lower())["count"]
            == _busca(client, h, uf=ufs[0]["id"])["count"]
        )


def test_cidades_trazem_o_estado(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    j = client.get(
        f"{settings.API_V1_STR}/leads/opcoes", headers=superuser_token_headers
    ).json()
    ids = {u["id"] for u in j["ufs"]}
    assert all(c["uf"] in ids for c in j["cidades"])


def test_busca_por_cnpj(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    h = superuser_token_headers
    um = _busca(client, h)["data"][0]["cnpj"]
    # com pontuação e mesmo com outro filtro marcado, acha aquela empresa
    fmt = f"{um[:2]}.{um[2:5]}.{um[5:8]}/{um[8:12]}-{um[12:]}"
    j = _busca(client, h, cnpj=fmt, celular=True, uf="XX")
    assert [x["cnpj"] for x in j["data"]] == [um]
    # 8 dígitos = matriz e filiais
    basico = _busca(client, h, cnpj=um[:8])["data"]
    assert basico and all(x["cnpj"].startswith(um[:8]) for x in basico)
    assert _busca(client, h, cnpj="99999999999999")["count"] == 0


def test_busca_por_cnae(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    h = superuser_token_headers
    cnaes = client.get(f"{settings.API_V1_STR}/leads/opcoes", headers=h).json()["cnaes"]
    if not cnaes:
        pytest.skip("receita.cnaes vazia")
    c = cnaes[0]["id"]
    assert cnaes[0]["nome"].startswith(f"{c[:4]}-{c[4]}/{c[5:]}")
    princ = _busca(client, h, cnae=f"{c[:4]}-{c[4]}/{c[5:]}")
    assert all(x["cnae"] == c for x in princ["data"])
    sec = _busca(client, h, cnae=c, cnae_em="secundario")["count"]
    ambos = _busca(client, h, cnae=c, cnae_em="ambos")["count"]
    assert ambos >= max(princ["count"], sec)
    # dois códigos somam
    outro = cnaes[1]["id"] if len(cnaes) > 1 else c
    dois = _busca(client, h, cnae=[c, outro])["count"]
    assert dois == princ["count"] + (
        _busca(client, h, cnae=outro)["count"] if outro != c else 0
    )
    assert _busca(client, h, cnae="123")["count"] == 0


def _csv(r: Any) -> list[list[str]]:
    assert r.status_code == 200
    return list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))


def test_planilha_em_lotes_sem_limite(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem limite, a busca inteira sai em lotes, na mesma ordem da tela."""
    monkeypatch.setattr(repo, "LOTE_PLANILHA", 7)
    _, total = repo.buscar(db, repo.Filtros(celular=False))
    lotes = list(
        repo.planilha_em_lotes(
            db, repo.Filtros(celular=False), limite=None, so_celular=False
        )
    )
    linhas = [r for lote in lotes for r in lote]
    assert len(linhas) == total
    assert all(len(lote) <= 7 for lote in lotes)
    notas_ = [r["nota"] for r in linhas]
    assert notas_ == sorted(notas_, reverse=True)
    com_celular = [
        r
        for lote in repo.planilha_em_lotes(db, repo.Filtros(celular=False), limite=None)
        for r in lote
    ]
    _, total_cel = repo.buscar(db, repo.Filtros(celular=True))
    assert len(com_celular) == total_cel
    assert all(r["whatsapp"] for r in com_celular)


def test_planilha_completa_so_com_permissao(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    url = f"{settings.API_V1_STR}/leads/planilha"
    pedido = {"filtros": {"celular": False}, "pular_disparo": False}
    _, total = repo.buscar(db, repo.Filtros(celular=False))
    _, total_cel = repo.buscar(db, repo.Filtros(celular=True))

    # sem a permissão: até 3.000 e só quem tem celular, nas colunas de sempre
    normal = _csv(client.post(url, headers=superuser_token_headers, json=pedido))
    assert normal[0][-1] == "nota"
    assert len(normal) - 1 == min(total_cel, repo.LIMITE_PLANILHA)
    assert all(linha[1] for linha in normal[1:])

    eu = db.exec(select(User).where(User.email == settings.FIRST_SUPERUSER)).one()
    eu.exporta_tudo = True
    db.add(eu)
    db.commit()
    try:
        tudo = _csv(client.post(url, headers=superuser_token_headers, json=pedido))
        assert tudo[0][-6:] == [
            "telefone1",
            "telefone2",
            "razao_social",
            "cidade",
            "uf",
            "porte",
        ]
        assert len(tudo) - 1 == total
        # quem não tem celular vai sem o telefone do disparo, mas com o fixo
        assert sum(1 for linha in tudo[1:] if linha[1]) == total_cel
    finally:
        eu.exporta_tudo = False
        db.add(eu)
        db.commit()
