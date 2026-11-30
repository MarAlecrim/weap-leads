"""Aplica o roteiro por conta no workflow "03 - Agente Weap WhatsApp" pela API do n8n.

Só rode DEPOIS do "1 - Rodar no banco.sql" (a consulta nova lê sdr_contas).
Guarda uma cópia do workflow antes de mudar. Uso:
    N8N_URL=https://n8n7.mercadonet.com.br N8N_API_KEY=... python3 "4 - aplicar no n8n.py" pasta-do-backup
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

WORKFLOW = "3ad8CgVgv4mZOkrJ"
AQUI = Path(__file__).parent
SISTEMA = "={{ $('Prepara prompt').first().json.sistema }}"


def api(metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{os.environ['N8N_URL'].rstrip('/')}/api/v1{caminho}",
        method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={"X-N8N-API-KEY": os.environ["N8N_API_KEY"], "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def main() -> None:
    backup = Path(sys.argv[1])
    backup.mkdir(parents=True, exist_ok=True)
    w = api("GET", f"/workflows/{WORKFLOW}")
    (backup / f"{WORKFLOW}.json").write_text(json.dumps(w, ensure_ascii=False, indent=1))
    nos = {n["name"]: n for n in w["nodes"]}
    nos["Prepara prompt"]["parameters"]["jsCode"] = (AQUI / "2 - Prepara prompt.js").read_text()
    nos["Monta contexto"]["parameters"]["query"] = (AQUI / "3 - Monta contexto.sql").read_text()
    msgs = nos["Agente IA"]["parameters"]["messages"]["values"]
    sistema = [m for m in msgs if m.get("role") == "system"]
    assert len(sistema) == 1, "não achei a mensagem de sistema do Agente IA"
    sistema[0]["content"] = SISTEMA
    corpo = {k: w[k] for k in ("name", "nodes", "connections", "settings")}
    api("PUT", f"/workflows/{WORKFLOW}", corpo)
    print("ok: workflow atualizado; backup em", backup / f"{WORKFLOW}.json")


if __name__ == "__main__":
    main()
