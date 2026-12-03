"""Cria no n8n o workflow "00 - Aviso de memória do servidor" e mostra a URL para o cron.

O memoria.sh chama essa URL quando a memória do servidor passa de 75%; o workflow manda o aviso
pelo número de avisos da WEAP (sdr_config.instancia_avisos) para o celular do Márcio.
A URL tem um código aleatório: não publique. Uso:
    N8N_URL=https://n8n7.mercadonet.com.br N8N_API_KEY=... python3 criar-workflow.py
"""

import json
import os
import secrets
import urllib.request
import uuid

MARCIO = "5541991348881"
PG = {"postgres": {"id": "ov06Mfk2QKyciOGs", "name": "Postgres Weap SDR"}}
EVO = {"httpHeaderAuth": {"id": "jGDZFufvpwAyTsjz", "name": "Evolution API"}}
NOME = "00 - Aviso de memória do servidor"


def api(metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{os.environ['N8N_URL'].rstrip('/')}/api/v1{caminho}",
        method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={"X-N8N-API-KEY": os.environ["N8N_API_KEY"], "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def no(nome: str, tipo: str, versao: float, params: dict, x: int, cred: dict | None = None) -> dict:
    n = {"parameters": params, "id": str(uuid.uuid4()), "name": nome, "type": tipo,
         "typeVersion": versao, "position": [x, 0]}
    if cred:
        n["credentials"] = cred
    return n


def main() -> None:
    caminho = f"memoria-{secrets.token_hex(12)}"
    texto = ("={{ '⚠️ Memória do servidor ' + ($json.body.servidor || '') + ' em ' + $json.body.uso + '% "
             "(limite ' + $json.body.limite + '%). Hora de levar os números dos clientes do Clientto para "
             "uma Evolution separada. Maiores: ' + ($json.body.maiores || '') }}")
    nos = [
        no("Webhook", "n8n-nodes-base.webhook", 2,
           {"httpMethod": "POST", "path": caminho, "responseMode": "onReceived", "options": {}}, 0),
        no("Monta aviso", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": str(uuid.uuid4()), "name": "texto", "value": texto, "type": "string"}]}, "options": {}}, 220),
        no("Config de avisos", "n8n-nodes-base.postgres", 2.6, {"operation": "executeQuery", "query":
           "SELECT (SELECT valor FROM sdr_config WHERE chave = 'evolution_url') AS evolution_url,\n"
           "       (SELECT valor FROM sdr_config WHERE chave = 'instancia_avisos') AS instancia_avisos;",
           "options": {}}, 440, PG),
        no("Avisa o Márcio", "n8n-nodes-base.httpRequest", 4.2, {
            "method": "POST",
            "url": "={{ String($json.evolution_url || '').replace(/\\/$/, '') }}/message/sendText/{{ $json.instancia_avisos }}",
            "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
            "sendBody": True, "specifyBody": "json",
            "jsonBody": f"={{{{ JSON.stringify({{ number: '{MARCIO}', text: $('Monta aviso').first().json.texto }}) }}}}",
            "options": {}}, 660, EVO),
    ]
    liga = {"Webhook": "Monta aviso", "Monta aviso": "Config de avisos", "Config de avisos": "Avisa o Márcio"}
    w = {"name": NOME, "nodes": nos,
         "connections": {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in liga.items()},
         "settings": {"executionOrder": "v1", "timezone": "America/Sao_Paulo"}}
    novo = api("POST", "/workflows", w)
    api("POST", f"/workflows/{novo['id']}/activate")
    print(f"ok: workflow {novo['id']} ligado. URL para o cron: {os.environ['N8N_URL'].rstrip('/')}/webhook/{caminho}")


if __name__ == "__main__":
    main()
