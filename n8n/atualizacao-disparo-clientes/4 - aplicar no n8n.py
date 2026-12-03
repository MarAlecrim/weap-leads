"""Instala no n8n o disparo dos números de clientes do Clientto e ajusta o agente. Pela API do n8n.

Só rode DEPOIS do "1 - Rodar no banco.sql" (os workflows usam sdr_clientes_para_disparar).
Guarda uma cópia de tudo o que muda antes de mudar. Uso:
    N8N_URL=https://n8n7.mercadonet.com.br N8N_API_KEY=... python3 "4 - aplicar no n8n.py" pasta-do-backup [--ligar]

1. Cria "02 - Clientto - Disparo de um número" (sub-workflow) e "02 - Clientto - Disparo dos números
   de clientes" (a cada 15 min, chama o sub-workflow para cada número que pode disparar). Se já
   existirem com esse nome, atualiza. --ligar liga o principal.
2. Agente "03 - Agente Weap WhatsApp": quando perguntam de onde veio o contato, o agente diz
   "cadastro público de CNPJ" para lead da fila do CRM (base da Receita) e para todo lead de cliente.
   Lead de planilha do Google Maps continua com "Google Maps".
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

AGENTE = "3ad8CgVgv4mZOkrJ"
AQUI = Path(__file__).parent
SUB = AQUI / "2 - Clientto - Disparo de um numero.json"
PRINCIPAL = AQUI / "3 - Clientto - Disparo dos numeros de clientes.json"


# a API do n8n recusa outras chaves em settings
SETTINGS = {"executionOrder", "saveDataErrorExecution", "saveDataSuccessExecution", "saveManualExecutions",
            "saveExecutionProgress", "executionTimeout", "errorWorkflow", "timezone", "callerPolicy",
            "callerIds", "timeSavedPerExecution", "availableInMCP"}


def corpo(w: dict) -> dict:
    return {"name": w["name"], "nodes": w["nodes"], "connections": w["connections"],
            "settings": {k: v for k, v in (w.get("settings") or {}).items() if k in SETTINGS}}


def api(metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{os.environ['N8N_URL'].rstrip('/')}/api/v1{caminho}",
        method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={"X-N8N-API-KEY": os.environ["N8N_API_KEY"], "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def por_nome() -> dict[str, dict]:
    out: dict[str, dict] = {}
    cursor = ""
    while True:
        r = api("GET", f"/workflows?limit=250{'&cursor=' + cursor if cursor else ''}")
        out |= {w["name"]: w for w in r["data"]}
        cursor = r.get("nextCursor") or ""
        if not cursor:
            return out


def grava(w: dict, existentes: dict[str, dict], backup: Path) -> str:
    """Cria o workflow, ou atualiza o que já tem esse nome (guardando a cópia antes)."""
    velho = existentes.get(w["name"])
    if not velho:
        return api("POST", "/workflows", corpo(w))["id"]
    atual = api("GET", f"/workflows/{velho['id']}")
    (backup / f"{velho['id']}.json").write_text(json.dumps(atual, ensure_ascii=False, indent=1))
    api("PUT", f"/workflows/{velho['id']}", corpo(w))
    return velho["id"]


def troca(texto: str, velho: str, novo: str) -> str:
    if novo in texto:
        return texto  # já aplicado
    assert texto.count(velho) == 1, f"não achei (ou achei mais de uma vez): {velho[:70]}"
    return texto.replace(velho, novo)


def agente(backup: Path) -> None:
    w = api("GET", f"/workflows/{AGENTE}")
    (backup / f"{AGENTE}.json").write_text(json.dumps(w, ensure_ascii=False, indent=1))
    nos = {n["name"]: n for n in w["nodes"]}
    q = nos["Monta contexto"]["parameters"]
    q["query"] = troca(
        q["query"],
        "  row_to_json(l) AS lead,\n",
        "  row_to_json(l) AS lead,\n"
        "  (SELECT f.origem FROM sdr_fila f WHERE f.chave = l.chave ORDER BY f.id DESC LIMIT 1) AS origem_fila,\n",
    )
    p = nos["Prepara prompt"]["parameters"]
    js = p["jsCode"]
    js = troca(
        js,
        "const conta = ctx.conta && ctx.conta.empresa ? ctx.conta : null;\n",
        "const conta = ctx.conta && ctx.conta.empresa ? ctx.conta : null;\n"
        "// LGPD: lead da base da Receita (fila do CRM) ou de cliente veio do cadastro público de CNPJ.\n"
        "const doCnpj = !!conta || [ctx.origem_fila, lead.origem].includes('receita');\n"
        "const ORIGEM_CNPJ = 'encontrou a empresa no cadastro público de CNPJ';\n",
    )
    for campo in ("achou", "encontrou"):
        js = troca(
            js,
            f"  {campo}: 'encontrou a empresa numa pesquisa de empresas da região',\n",
            f"  {campo}: ORIGEM_CNPJ,\n",
        )
    js = troca(
        js,
        "  achou: 'achou a empresa no Google Maps',\n",
        "  achou: doCnpj ? ORIGEM_CNPJ : 'achou a empresa no Google Maps',\n",
    )
    js = troca(
        js,
        "  encontrou: 'encontrou a empresa no Google Maps',\n",
        "  encontrou: doCnpj ? ORIGEM_CNPJ : 'encontrou a empresa no Google Maps',\n",
    )
    p["jsCode"] = js
    api("PUT", f"/workflows/{AGENTE}", corpo(w))


def main() -> None:
    backup = Path(sys.argv[1])
    backup.mkdir(parents=True, exist_ok=True)
    existentes = por_nome()
    sub = json.loads(SUB.read_text())
    sub_id = grava(sub, existentes, backup)
    principal = json.loads(PRINCIPAL.read_text())
    for n in principal["nodes"]:
        if n["name"] == "Dispara cada número":
            n["parameters"]["workflowId"]["value"] = sub_id
    principal_id = grava(principal, existentes, backup)
    if "--ligar" in sys.argv:
        # o n8n só liga o principal com o sub-workflow publicado (ligado)
        api("POST", f"/workflows/{sub_id}/activate")
        api("POST", f"/workflows/{principal_id}/activate")
    agente(backup)
    print(f"ok: sub-workflow {sub_id}, principal {principal_id}"
          f"{' (ligado)' if '--ligar' in sys.argv else ' (desligado)'}; agente ajustado; backup em {backup}")


if __name__ == "__main__":
    main()
