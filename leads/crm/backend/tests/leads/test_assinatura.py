"""Assinatura pelo Asaas: ciclo, créditos avulsos, teste grátis, travas do plano, avisos do Asaas
(pago, atraso, estorno, contestação, repetido), troca de plano e cancelamento.
O Asaas é trocado por um falso: nada sai para a internet."""

import random
from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete, select

from app import asaas, assinatura, creditos, planos
from app.core.config import settings
from app.models import (
    AsaasEvento,
    Cobranca,
    Consumo,
    Conta,
    ContaEvento,
    Credito,
    Liberado,
    User,
)

API = settings.API_V1_STR
TOKEN = "segredo-do-webhook"


# ---------- ciclo ----------
def _c(**kw: Any) -> Conta:
    return Conta(id=999, nome="x", **kw)


def test_ciclo_pelo_dia_do_primeiro_pagamento() -> None:
    c = _c(plano="lista", ciclo_inicio=date(2026, 1, 31))
    em = lambda d: datetime.fromisoformat(d + "T12:00:00-03:00")  # noqa: E731
    assert planos.inicio_do_ciclo(c, em("2026-02-15")) == date(2026, 1, 31)
    # fevereiro não tem dia 31: renova no último dia do mês
    assert planos.inicio_do_ciclo(c, em("2026-02-28")) == date(2026, 2, 28)
    assert planos.inicio_do_ciclo(c, em("2026-03-30")) == date(2026, 2, 28)
    assert planos.inicio_do_ciclo(c, em("2026-03-31")) == date(2026, 3, 31)
    assert planos.fim_do_ciclo(c, em("2026-03-31")) == date(2026, 4, 29)
    # sem pagamento ainda: dia 1
    assert planos.inicio_do_ciclo(_c(), em("2026-05-20")) == date(2026, 5, 1)


def test_precos_e_reembolso_do_anual() -> None:
    assert planos.preco_assinatura("prospeccao", "mensal", 2) == 1_797_00 + 2 * 147_00
    assert planos.preco_assinatura("prospeccao", "anual", 0) == 17_970_00
    c = _c(plano="prospeccao", periodicidade="anual", ciclo_inicio=date(2026, 1, 10))
    # 4º mês começado (10/04 a 09/05): devolve 17.970 − 4 × 1.797 = 10.782
    assert assinatura.reembolso_anual(c, 17_970_00, date(2026, 4, 20)) == 10_782_00
    # no 11º mês já usou mais que o pago: não devolve nada
    assert assinatura.reembolso_anual(c, 17_970_00, date(2026, 11, 15)) == 0


# ---------- Asaas falso ----------
class Falso:
    def __init__(self) -> None:
        self.n = 0
        self.chamadas: list[tuple[str, Any]] = []
        self.pagamentos: dict[str, dict[str, Any]] = {}

    def _id(self, p: str) -> str:
        self.n += 1
        return f"{p}_{random.randint(10**8, 10**9)}_{self.n}"

    def cria_cliente(self, *a: Any) -> str:
        self.chamadas.append(("cliente", a))
        return self._id("cus")

    def cria_assinatura(
        self, cliente: str, valor: int, ciclo: str, *a: Any
    ) -> dict[str, Any]:
        sid = self._id("sub")
        self.chamadas.append(("assinatura", (valor, ciclo)))
        pid = self._id("pay")
        self.pagamentos[sid] = {
            "id": pid,
            "subscription": sid,
            "customer": cliente,
            "value": valor / 100,
            "status": "PENDING",
            "dueDate": planos.hoje().isoformat(),
            "invoiceUrl": f"https://asaas/i/{pid}",
        }
        return {"id": sid}

    def cobrancas_da_assinatura(self, sid: str) -> list[dict[str, Any]]:
        return [self.pagamentos[sid]] if sid in self.pagamentos else []

    def cria_cobranca(
        self,
        cliente: str,
        valor: int,
        desc: str,
        ref: str,
        venc: date,
        *a: Any,
        **k: Any,
    ) -> dict[str, Any]:
        pid = self._id("pay")
        self.chamadas.append(("cobranca", (valor, ref)))
        return {
            "id": pid,
            "customer": cliente,
            "value": valor / 100,
            "status": "PENDING",
            "dueDate": venc.isoformat(),
            "externalReference": ref,
            "invoiceUrl": f"https://asaas/i/{pid}",
        }

    def altera_assinatura(self, sid: str, **campos: Any) -> dict[str, Any]:
        self.chamadas.append(("altera", campos))
        return {}

    def cancela_assinatura(self, sid: str) -> None:
        self.chamadas.append(("cancela", sid))

    def estorna(self, pid: str, valor: int | None = None, motivo: str = "") -> None:
        self.chamadas.append(("estorna", (pid, valor)))

    def configura_nota(self, sid: str) -> None:
        pass


@pytest.fixture()
def falso(monkeypatch: pytest.MonkeyPatch) -> Falso:
    f = Falso()
    for nome in (
        "cria_cliente",
        "cria_assinatura",
        "cobrancas_da_assinatura",
        "cria_cobranca",
        "altera_assinatura",
        "cancela_assinatura",
        "estorna",
        "configura_nota",
    ):
        monkeypatch.setattr(asaas, nome, getattr(f, nome))
    monkeypatch.setattr(asaas, "ligado", lambda: False)
    monkeypatch.setattr(settings, "ASAAS_WEBHOOK_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET", "")
    return f


def _cnpj() -> str:
    return f"{random.randint(10**13, 10**14 - 1)}"


@pytest.fixture()
def cliente(
    client: TestClient, db: Session, falso: Falso
) -> Generator[dict[str, Any], None, None]:
    """Conta nova pelo cadastro aberto (teste grátis)."""
    assert falso  # o Asaas falso fica no lugar durante o teste
    email = f"teste{random.randint(1, 10**9)}@exemplo.com.br"
    r = client.post(
        f"{API}/assinatura/teste",
        json={
            "nome": "Ana Teste",
            "empresa": "Empresa Teste Ltda",
            "cnpj": _cnpj(),
            "email": email,
            "celular": f"41 9{random.randint(10**7, 10**8 - 1)}",
            "senha": "senha-forte-1",
            "aceite": True,
        },
    )
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    u = db.exec(select(User).where(User.email == email)).one()
    c = db.get(Conta, u.conta_id)
    assert c
    yield {"conta_id": c.id, "h": h, "email": email}
    for t in (Consumo, Liberado, Credito, Cobranca, ContaEvento):
        db.execute(delete(t).where(col(t.conta_id) == c.id))  # type: ignore[attr-defined]
    db.execute(delete(User).where(col(User.conta_id) == c.id))
    db.execute(delete(Conta).where(col(Conta.id) == c.id))
    db.execute(delete(AsaasEvento))
    db.commit()


def _conta(db: Session, cid: int) -> Conta:
    db.expire_all()
    c = db.get(Conta, cid)
    assert c
    return c


def _aviso(
    client: TestClient, evento: str, pagamento: dict[str, Any], eid: str = ""
) -> Any:
    return client.post(
        f"{API}/assinatura/asaas/webhook",
        headers={"asaas-access-token": TOKEN},
        json={
            "id": eid or f"evt_{random.randint(1, 10**12)}",
            "event": evento,
            "payment": pagamento,
        },
    )


def _paga(falso: Falso, sid: str) -> dict[str, Any]:
    p = falso.pagamentos[sid] | {"status": "RECEIVED"}
    falso.pagamentos[sid] = p
    return p


# ---------- teste grátis ----------
def test_cadastro_abre_teste_com_travas(
    client: TestClient, db: Session, cliente: dict[str, Any]
) -> None:
    c = _conta(db, cliente["conta_id"])
    assert (c.plano, c.situacao) == ("teste", "teste")
    minha = client.get(f"{API}/contas/minha", headers=cliente["h"]).json()
    assert minha["leads_mes"] == 50 and "disparo" not in minha["recursos"]
    assert "funil" in minha["recursos"] and "campanhas" in minha["recursos"]
    # vê o funil, mas não conecta número nem dispara
    assert client.get(f"{API}/funil/opcoes", headers=cliente["h"]).status_code != 402
    r = client.post(
        f"{API}/whatsapp/",
        headers=cliente["h"],
        json={"responsavel": "Ana", "aviso": "41999999999", "aceite": True},
    )
    assert r.status_code == 402 and "Assine" in r.json()["detail"]
    # mesmo CNPJ não ganha outro teste
    r = client.post(
        f"{API}/assinatura/teste",
        json={
            "nome": "Outra",
            "empresa": "Outra",
            "cnpj": c.cnpj,
            "email": "outra@exemplo.com.br",
            "celular": "41988887777",
            "senha": "senha-forte-1",
            "aceite": True,
        },
    )
    assert r.status_code == 409


def test_teste_vence_e_so_abre_assinatura(
    client: TestClient, db: Session, cliente: dict[str, Any]
) -> None:
    c = _conta(db, cliente["conta_id"])
    c.teste_ate = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.add(c)
    db.commit()
    assinatura.rodada(db)
    assert _conta(db, c.id or 0).situacao == "teste_encerrado"
    assert client.get(f"{API}/funil/opcoes", headers=cliente["h"]).status_code == 402
    assert client.get(f"{API}/assinatura/", headers=cliente["h"]).status_code == 200
    assert client.get(f"{API}/contas/minha", headers=cliente["h"]).status_code == 200


# ---------- assinar e pagar ----------
def _assina(client: TestClient, cliente: dict[str, Any], **kw: Any) -> Any:
    pedido = {"plano": "prospeccao", "periodicidade": "mensal"} | kw
    return client.post(f"{API}/assinatura/assinar", headers=cliente["h"], json=pedido)


def test_assina_paga_e_libera(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    r = _assina(client, cliente, implantacao=True)
    assert r.status_code == 200, r.text
    assert r.json()["link"].startswith("https://asaas/i/")
    c = _conta(db, cliente["conta_id"])
    # continua no teste até pagar; o plano escolhido fica pendente
    assert (c.plano, c.situacao, c.plano_pendente) == ("teste", "teste", "prospeccao")
    assert c.preco_centavos == 1_797_00
    assert ("cobranca", (997_00, f"conta:{c.id}:implantacao")) in falso.chamadas
    p = _paga(falso, c.asaas_assinatura)
    eid = f"evt_{random.randint(1, 10**12)}"
    assert _aviso(client, "PAYMENT_RECEIVED", p, eid).status_code == 200
    c = _conta(db, c.id or 0)
    assert (c.plano, c.situacao, c.ciclo_inicio) == (
        "prospeccao",
        "ativa",
        planos.hoje(),
    )
    minha = client.get(f"{API}/contas/minha", headers=cliente["h"]).json()
    assert minha["leads_mes"] == 3_000 and "disparo" in minha["recursos"]
    # o mesmo aviso de novo é ignorado
    assert _aviso(client, "PAYMENT_RECEIVED", p, eid).json()["novo"] is False
    # token errado
    r = client.post(
        f"{API}/assinatura/asaas/webhook",
        headers={"asaas-access-token": "errado"},
        json={"id": "x", "event": "PAYMENT_RECEIVED", "payment": p},
    )
    assert r.status_code == 401


def _ativa(
    client: TestClient,
    db: Session,
    cliente: dict[str, Any],
    falso: Falso,
    plano: str = "prospeccao",
) -> Conta:
    assert _assina(client, cliente, plano=plano).status_code == 200
    c = _conta(db, cliente["conta_id"])
    _aviso(client, "PAYMENT_CONFIRMED", _paga(falso, c.asaas_assinatura))
    c = _conta(db, cliente["conta_id"])
    assert c.situacao == "ativa"
    return c


def test_atraso_restringe_suspende_e_cancela(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    c = _ativa(client, db, cliente, falso)
    venc = planos.hoje()
    p = {
        "id": f"pay_atraso_{c.id}",
        "subscription": c.asaas_assinatura,
        "value": 1797.0,
        "status": "OVERDUE",
        "dueDate": venc.isoformat(),
    }
    _aviso(client, "PAYMENT_OVERDUE", p)
    assert _conta(db, c.id or 0).situacao == "atrasada"
    # dia 4: restrita (não exporta), dia 11: suspensa, dia 31: cancelada
    for dias, esperado in ((4, "restrita"), (11, "suspensa")):
        c = _conta(db, c.id or 0)
        c.atraso_desde = venc - timedelta(days=dias)
        db.add(c)
        db.commit()
        assinatura.rodada(db)
        assert _conta(db, c.id or 0).situacao == esperado
    with pytest.raises(Exception) as e:
        creditos.confere(db, c.id or 0, 1)
    assert "atraso" in str(getattr(e.value, "detail", ""))
    assert client.get(f"{API}/funil/opcoes", headers=cliente["h"]).status_code == 402
    # pagou: volta tudo
    _aviso(client, "PAYMENT_RECEIVED", p | {"status": "RECEIVED"})
    c = _conta(db, c.id or 0)
    assert (c.situacao, c.atraso_desde) == ("ativa", None)
    # sem pagar por 31 dias: cancelada e assinatura apagada no Asaas
    c.situacao, c.atraso_desde = "suspensa", venc - timedelta(days=31)
    sid = c.asaas_assinatura
    db.add(c)
    db.commit()
    assinatura.rodada(db)
    c = _conta(db, c.id or 0)
    assert c.situacao == "cancelada" and ("cancela", sid) in falso.chamadas


def test_estorno_e_contestacao_suspendem(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    c = _ativa(client, db, cliente, falso)
    p = falso.pagamentos[c.asaas_assinatura]
    _aviso(client, "PAYMENT_CHARGEBACK_REQUESTED", p)
    assert _conta(db, c.id or 0).situacao == "suspensa"
    _aviso(client, "PAYMENT_CONFIRMED", p)  # disputa ganha
    assert _conta(db, c.id or 0).situacao == "ativa"
    _aviso(client, "PAYMENT_REFUNDED", p | {"status": "REFUNDED"})
    assert _conta(db, c.id or 0).situacao == "suspensa"


# ---------- avulsos, upgrade, downgrade, número extra ----------
def test_pacote_avulso_e_ordem_de_gasto(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    c = _ativa(client, db, cliente, falso, "lista")
    r = client.post(
        f"{API}/assinatura/pacote", headers=cliente["h"], json={"quantidade": 100}
    )
    assert r.status_code == 200
    cob = db.exec(
        select(Cobranca).where(Cobranca.conta_id == c.id, Cobranca.tipo == "avulso")
    ).one()
    _aviso(
        client,
        "PAYMENT_RECEIVED",
        {
            "id": cob.id,
            "value": 97.0,
            "status": "RECEIVED",
            "externalReference": f"conta:{c.id}:avulso:100",
        },
    )
    assert creditos.saldo_avulso(db, c.id or 0) == 100
    assert creditos.saldo(db, c.id or 0) == 1_100
    # gasta a cota primeiro, depois o avulso
    u = db.exec(select(User).where(User.conta_id == c.id)).one()
    creditos.gasta(db, u, "planilha", 1_000, {})
    assert creditos.saldo_avulso(db, c.id or 0) == 100
    creditos.gasta(db, u, "planilha", 30, {})
    assert creditos.saldo_avulso(db, c.id or 0) == 70
    assert creditos.saldo(db, c.id or 0) == 70
    # pacote só para quem tem plano: valores errados recusados
    r = client.post(
        f"{API}/assinatura/pacote", headers=cliente["h"], json={"quantidade": 7}
    )
    assert r.status_code == 422


def test_upgrade_cobra_diferenca_e_downgrade_agenda(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    c = _ativa(client, db, cliente, falso, "lista")
    r = client.post(
        f"{API}/assinatura/plano", headers=cliente["h"], json={"plano": "completo"}
    )
    assert r.status_code == 200, r.text
    dif = r.json()["valor_centavos"]
    # primeiro dia do ciclo: diferença quase cheia (4.497 − 597 = 3.900)
    assert 3_700_00 <= dif <= 3_900_00
    assert _conta(db, c.id or 0).plano == "lista"  # só libera ao pagar
    cob = db.exec(
        select(Cobranca).where(Cobranca.conta_id == c.id, Cobranca.tipo == "upgrade")
    ).one()
    _aviso(
        client,
        "PAYMENT_CONFIRMED",
        {
            "id": cob.id,
            "value": dif / 100,
            "status": "CONFIRMED",
            "externalReference": f"conta:{c.id}:upgrade:completo",
        },
    )
    c = _conta(db, c.id or 0)
    assert (c.plano, c.preco_centavos) == ("completo", 4_497_00)
    # downgrade: vale no próximo ciclo
    r = client.post(
        f"{API}/assinatura/plano", headers=cliente["h"], json={"plano": "prospeccao"}
    )
    assert r.status_code == 200 and r.json()["vale_em"]
    c = _conta(db, c.id or 0)
    assert (c.plano, c.plano_proximo) == ("completo", "prospeccao")
    c.plano_proximo_em = planos.hoje()
    db.add(c)
    db.commit()
    assinatura.rodada(db)
    assert _conta(db, c.id or 0).plano == "prospeccao"


def test_limite_de_usuarios(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    _ativa(client, db, cliente, falso, "lista")  # Lista: 1 usuário
    r = client.post(
        f"{API}/users/",
        headers=cliente["h"],
        json={
            "email": f"v{random.randint(1, 10**9)}@ex.com.br",
            "password": "senha-forte-2",
        },
    )
    assert r.status_code == 402 and "1 usuário" in r.json()["detail"]


def test_cancelamento_mensal_vale_ate_o_fim_do_ciclo(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    c = _ativa(client, db, cliente, falso)
    r = client.post(
        f"{API}/assinatura/cancelar", headers=cliente["h"], json={"motivo": "caro"}
    )
    assert r.status_code == 200
    assert r.json()["funciona_ate"] == planos.fim_do_ciclo(c).isoformat()
    c = _conta(db, c.id or 0)
    assert c.situacao == "ativa" and c.cancelar_em
    c.cancelar_em = planos.hoje()
    db.add(c)
    db.commit()
    assinatura.rodada(db)
    assert _conta(db, c.id or 0).situacao == "cancelada"
    # reassinar reativa a mesma conta
    assert _assina(client, cliente).status_code == 200
    c = _conta(db, c.id or 0)
    assert c.situacao == "aguardando"
    _aviso(client, "PAYMENT_RECEIVED", _paga(falso, c.asaas_assinatura))
    assert _conta(db, c.id or 0).situacao == "ativa"


def test_cancelamento_anual_devolve_o_nao_usado(
    client: TestClient, db: Session, cliente: dict[str, Any], falso: Falso
) -> None:
    assert _assina(client, cliente, periodicidade="anual").status_code == 200
    c = _conta(db, cliente["conta_id"])
    assert c.preco_centavos == 17_970_00
    _aviso(client, "PAYMENT_RECEIVED", _paga(falso, c.asaas_assinatura))
    r = client.post(f"{API}/assinatura/cancelar", headers=cliente["h"], json={})
    assert r.status_code == 200
    # no 1º mês: 17.970 − 1.797 = 16.173
    assert r.json()["reembolso_centavos"] == 16_173_00
    assert any(k == "estorna" and v[1] == 16_173_00 for k, v in falso.chamadas)


def test_painel_da_weap(
    client: TestClient,
    db: Session,
    cliente: dict[str, Any],
    falso: Falso,
    superuser_token_headers: dict[str, str],
) -> None:
    _ativa(client, db, cliente, falso)
    r = client.get(f"{API}/assinatura/admin", headers=superuser_token_headers)
    assert r.status_code == 200
    assert r.json()["mrr_centavos"] >= 1_797_00
    r = client.post(
        f"{API}/assinatura/admin/{cliente['conta_id']}",
        headers=superuser_token_headers,
        json={"acao": "cortesia", "valor": 200},
    )
    assert r.status_code == 200
    assert creditos.saldo_avulso(db, cliente["conta_id"]) == 200
    assert (
        client.get(f"{API}/assinatura/admin", headers=cliente["h"]).status_code == 403
    )


def test_cria_sem_callback_quando_asaas_nao_tem_dominio(monkeypatch) -> None:
    from app import asaas

    chamadas: list[dict] = []

    def chama(metodo, caminho, **kw):
        chamadas.append(kw["json"])
        if "callback" in kw["json"]:
            raise asaas.AsaasErro(
                "Asaas recusou (400): Não há nenhum domínio configurado em sua conta."
            )
        return {"id": "sub_1"}

    monkeypatch.setattr(asaas, "_chama", chama)
    r = asaas._cria_com_volta("/subscriptions", {"value": 1}, "https://app/x")
    assert r["id"] == "sub_1"
    assert len(chamadas) == 2 and "callback" not in chamadas[1]
