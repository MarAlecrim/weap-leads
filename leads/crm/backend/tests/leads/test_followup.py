"""Follow-up com lembretes: datas do agente, lembrete na hora, resumo das 8h, agenda e "feito"."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, select

from app.core.config import settings
from app.funil import followup
from app.models import Negocio, NegocioNota, ResumoEnviado, celular_whatsapp

BRT = followup.BRT


@pytest.fixture()
def limpo(db: Session) -> Generator[None, None, None]:
    def apagar() -> None:
        db.execute(delete(Negocio).where(col(Negocio.chave).like("5598%")))
        db.execute(delete(ResumoEnviado))
        db.commit()

    apagar()
    yield
    apagar()


@pytest.fixture()
def enviados(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    saiu: list[tuple[str, str, str]] = []

    def envia(inst: str, fone: str, texto: str) -> str:
        saiu.append((inst, fone, texto))
        return "id"

    monkeypatch.setattr(followup.whatsapp, "_envia", envia)
    monkeypatch.setattr(
        followup, "_numeros_agente", lambda: {"Teste-2222": "5541999990000"}
    )
    monkeypatch.setattr(followup, "_instancia_avisos", lambda: None)
    monkeypatch.setattr(followup, "_feriado_hoje", lambda: False)
    return saiu


def _card(db: Session, chave: str, **kw: Any) -> Negocio:
    n = Negocio(
        chave=chave,
        nome="Oficina " + chave[-2:],
        instancia="Teste-2222",
        etapa="respondeu",
        **kw,
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return n


def test_celular_whatsapp() -> None:
    assert celular_whatsapp("(41) 99134-8881") == "5541991348881"
    assert celular_whatsapp("") is None
    with pytest.raises(ValueError):
        celular_whatsapp("123")


def test_ajusta_retorno() -> None:
    # sábado sem hora -> segunda 9h
    d = followup.ajusta_retorno(datetime(2027, 3, 6))
    assert d.astimezone(BRT).isoformat() == "2027-03-08T09:00:00-03:00"
    # com hora, dia útil: fica
    d = followup.ajusta_retorno(datetime(2027, 3, 3, 14, 30, tzinfo=BRT))
    assert d.astimezone(BRT).hour == 14


@pytest.mark.usefixtures("limpo")
def test_retorno_do_agente_vira_follow_up(db: Session) -> None:
    n = _card(db, "5598000000001")
    em = datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)
    linhas = [
        {"chave": n.chave, "retornar_em": em, "retornar_motivo": "pediu em março"}
    ]
    assert followup.aplicar_retornos(db, linhas) == 1
    db.refresh(n)
    assert n.proxima_acao == "Retomar contato: pediu em março"
    assert n.proxima_acao_origem == "agente"
    assert n.proxima_acao_em == em
    # o vendedor remarcou: a mesma data do agente não volta por cima
    n.proxima_acao_em = em + timedelta(days=3)
    db.add(n)
    db.commit()
    assert followup.aplicar_retornos(db, linhas) == 0
    db.refresh(n)
    assert n.proxima_acao_em == em + timedelta(days=3)


@pytest.mark.usefixtures("limpo")
def test_lembrete_na_hora(db: Session, enviados: list[tuple[str, str, str]]) -> None:
    agora = datetime.now(timezone.utc)
    vence = _card(
        db,
        "5598000000002",
        proxima_acao="Ligar para a sócia",
        proxima_acao_em=agora - timedelta(minutes=3),
    )
    _card(
        db,
        "5598000000003",
        proxima_acao="Depois",
        proxima_acao_em=agora + timedelta(hours=2),
    )
    _card(
        db,
        "5598000000004",
        proxima_acao="Velho",
        proxima_acao_em=agora - timedelta(days=5),
    )
    assert followup.lembretes(db, agora) == 1
    assert len(enviados) == 1
    inst, fone, texto = enviados[0]
    assert (inst, fone) == ("Teste-2222", "5541999990000")
    assert "Ligar para a sócia" in texto and f"/conversas?lead={vence.id}" in texto
    # não repete
    assert followup.lembretes(db, agora) == 0


@pytest.mark.usefixtures("limpo")
def test_resumo_das_8h(db: Session, enviados: list[tuple[str, str, str]]) -> None:
    # quarta-feira, 8h05 em Brasília
    agora = datetime(2027, 3, 3, 8, 5, tzinfo=BRT).astimezone(timezone.utc)
    _card(
        db,
        "5598000000005",
        proxima_acao="Mandar proposta",
        proxima_acao_em=agora + timedelta(hours=3),
    )
    _card(
        db,
        "5598000000006",
        proxima_acao="Atrasado",
        proxima_acao_em=agora - timedelta(days=2),
    )
    _card(
        db,
        "5598000000007",
        proxima_acao="Amanhã",
        proxima_acao_em=agora + timedelta(days=1),
    )
    assert followup.resumo_do_dia(db, agora) == 1
    texto = enviados[0][2]
    assert "Mandar proposta" in texto and "Atrasados" in texto and "Amanhã" not in texto
    assert followup.resumo_do_dia(db, agora) == 0  # uma vez por dia
    sabado = datetime(2027, 3, 6, 8, 5, tzinfo=BRT).astimezone(timezone.utc)
    assert followup.resumo_do_dia(db, sabado) == 0


@pytest.mark.usefixtures("limpo")
def test_agenda_e_feito(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    agora = datetime.now(timezone.utc)
    n = _card(
        db,
        "5598000000008",
        proxima_acao="Retomar",
        proxima_acao_em=agora - timedelta(days=1),
    )
    r = client.get(f"{settings.API_V1_STR}/agenda/", headers=superuser_token_headers)
    assert r.status_code == 200, r.text
    grupos = {g["id"]: g for g in r.json()["grupos"]}
    assert [i["id"] for i in grupos["atrasados"]["itens"]] == [n.id]

    prox = (agora + timedelta(days=30)).isoformat()
    r = client.post(
        f"{settings.API_V1_STR}/funil/{n.id}/follow-up/feito",
        headers=superuser_token_headers,
        json={"proxima_acao": "Ver se fechou", "proxima_acao_em": prox},
    )
    assert r.status_code == 200, r.text
    assert r.json()["proxima_acao"] == "Ver se fechou"
    assert r.json()["proxima_acao_origem"] == "manual"
    notas = db.exec(select(NegocioNota).where(NegocioNota.negocio_id == n.id)).all()
    assert notas and notas[0].texto.startswith("Follow-up feito: Retomar")

    # remarcar pela ficha volta a lembrar
    db.expire_all()
    n2 = db.get(Negocio, n.id)
    assert n2 and n2.proxima_acao_avisado_em is None
