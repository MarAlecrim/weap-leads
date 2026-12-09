"""Leva a oferta da campanha para a primeira mensagem do disparo e para o agente que responde.

Nos workflows de disparo (os 9 da WEAP e o "02 - Clientto - Disparo de um número"):
- "Pega lead da fila" e "Atualiza telefone na fila" devolvem também a oferta da campanha do lead;
- "Message a model" recebe a linha "Oferta desta campanha" e a regra de usar essa oferta.
No agente "03 - Agente Weap WhatsApp":
- "Monta contexto" lê a oferta da campanha do lead;
- "Prepara prompt" acrescenta a seção "OFERTA DESTA CAMPANHA" quando ela existe.
Lead sem campanha: oferta vazia, tudo continua como antes.

Só rode DEPOIS do "1 - Rodar no banco.sql". Pode rodar de novo (o que já mudou fica como está).
  pela API (guarda cada workflow antes de mudar):
    python "2 - aplicar no n8n.py" api pasta-do-backup        (com N8N_URL e N8N_API_KEY no ambiente)
  por arquivo (um workflow baixado do n8n por vez):
    python "2 - aplicar no n8n.py" arquivo workflow-baixado.json workflow-novo.json
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

DISPAROS = {
    "BGVFi7AGqsNVwmJ9": "02 - SDR WEAP - 7407 - Londrina",
    "bIRAW8la6bplNojQ": "02 - SDR WEAP - 7533 - Londrina",
    "kG0kmdbcFprNdidb": "02 - SDR WEAP - 8220 - Londrina",
    "Bu2p7tCMJdGKQWUu": "02 - SDR WEAP - 1094 - SP",
    "77mo9m4ycnLwwStO": "02 - SDR WEAP - 4815 - SP",
    "k5IW9rhrXs2F9mK9": "02 - SDR WEAP - 0859 - Oficinas",
    "iJ3Y2lX4CdSDGxB3": "02 - SDR WEAP - 6060 - Londrina",
    "hi5Z4jFN0Orf4Bc4": "02 - SDR WEAP - 7187 - Londrina",
    "BTcizwz0zB60j3Bb": "02 - SDR WEAP - 6258 - Fabiano",
    "TsDfBLTJzzAEMrPE": "02 - Clientto - Disparo de um número",
}
AGENTE = "3ad8CgVgv4mZOkrJ"
MARCA = "oferta_campanha"

# ---------- disparo ----------
PEGA_ANTES = "f.especialidades, '' AS mensagem, '' AS disparo, f.origem;"
PEGA_NOVO = (
    "f.especialidades, '' AS mensagem, '' AS disparo, f.origem,\n"
    "          coalesce((SELECT c.oferta FROM sdr_campanhas c WHERE c.id = f.campanha_id), '') AS oferta_campanha;"
)
TEL_ANTES = "especialidades, '' AS mensagem, '' AS disparo, origem;"
TEL_NOVO = (
    "especialidades, '' AS mensagem, '' AS disparo, origem,\n"
    "          coalesce((SELECT c.oferta FROM sdr_campanhas c WHERE c.id = sdr_fila.campanha_id), '') AS oferta_campanha;"
)
LINHA_OFERTA = "\nOferta desta campanha: {{ $('Loop Over Items').first().json.oferta_campanha || 'nenhuma' }}"
REGRA_ANTES = "# FORMATO DE SAÍDA"
REGRA_NOVA = """# OFERTA DESTA CAMPANHA

Se "Oferta desta campanha" vier preenchida (diferente de "nenhuma"), a mensagem que apresenta a oferta fala dela, e não de outra: ela vale mais que a oferta padrão. Use só o que está escrito nela, sem inventar preço, prazo ou condição. Se vier "nenhuma", siga o roteiro de sempre.

# FORMATO DE SAÍDA"""

# ---------- agente 03 ----------
CTX_ANTES = "  (SELECT f.origem FROM sdr_fila f WHERE f.chave = l.chave ORDER BY f.id DESC LIMIT 1) AS origem_fila,\n"
CTX_NOVO = CTX_ANTES + (
    "  (SELECT coalesce(c.oferta, '') FROM sdr_fila f JOIN sdr_campanhas c ON c.id = f.campanha_id\n"
    "    WHERE f.chave = l.chave ORDER BY f.id DESC LIMIT 1) AS oferta_campanha,\n"
)
PREP_ANTES = "return [{ json: { slots, prompt, sistema: sistema + REGRA_RETORNO,"
PREP_NOVO = r"""// Campanha do lead (CRM > Campanhas): o que oferecer nesta campanha.
const _ofertaCamp = String(ctx.oferta_campanha || '').trim();
const OFERTA_CAMPANHA = _ofertaCamp ? `

# OFERTA DESTA CAMPANHA (oferta_campanha)

Este lead veio de uma campanha que oferece: ${_ofertaCamp}
Quando falar do que oferecer, fale desta oferta: ela vale mais que as outras frentes acima. Use só o que está escrito nela, sem inventar preço, prazo ou condição. Se o lead quiser outra coisa que também fazemos, pode atender normalmente.
` : '';
return [{ json: { slots, prompt, sistema: sistema + REGRA_RETORNO + OFERTA_CAMPANHA,"""


def troca(texto: str, antes: str, depois: str, onde: str) -> str:
    assert texto.count(antes) == 1, f"não achei o ponto de mudança em {onde}; me mande o workflow atual"
    return texto.replace(antes, depois)


def aplicar_disparo(w: dict) -> bool:
    nos = {n["name"]: n for n in w["nodes"]}
    pega = nos["Pega lead da fila"]["parameters"]
    if MARCA in pega["query"]:
        return False
    pega["query"] = troca(pega["query"], PEGA_ANTES, PEGA_NOVO, "Pega lead da fila")
    tel = nos["Atualiza telefone na fila"]["parameters"]
    tel["query"] = troca(tel["query"], TEL_ANTES, TEL_NOVO, "Atualiza telefone na fila")
    msgs = nos["Message a model"]["parameters"]["messages"]["values"]
    sistema = [m for m in msgs if m.get("role") == "system"]
    usuario = [m for m in msgs if m.get("role") != "system"]
    assert len(sistema) == 1 and len(usuario) == 1, "Message a model diferente do esperado"
    sistema[0]["content"] = troca(sistema[0]["content"], REGRA_ANTES, REGRA_NOVA, "Message a model (sistema)")
    usuario[0]["content"] = usuario[0]["content"].rstrip("\n") + LINHA_OFERTA + "\n"
    return True


def aplicar_agente(w: dict) -> bool:
    nos = {n["name"]: n for n in w["nodes"]}
    ctx = nos["Monta contexto"]["parameters"]
    if MARCA in ctx["query"]:
        return False
    ctx["query"] = troca(ctx["query"], CTX_ANTES, CTX_NOVO, "Monta contexto")
    prep = nos["Prepara prompt"]["parameters"]
    prep["jsCode"] = troca(prep["jsCode"], PREP_ANTES, PREP_NOVO, "Prepara prompt")
    return True


def aplicar(w: dict) -> bool:
    nomes = {n["name"] for n in w["nodes"]}
    if "Monta contexto" in nomes:
        return aplicar_agente(w)
    return aplicar_disparo(w)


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
    modo = sys.argv[1] if len(sys.argv) > 1 else ""
    if modo == "api":
        backup = Path(sys.argv[2])
        backup.mkdir(parents=True, exist_ok=True)
        # confere todos antes de mudar qualquer um
        todos = {}
        for wid in [*DISPAROS, AGENTE]:
            w = api("GET", f"/workflows/{wid}")
            (backup / f"{wid}.json").write_text(json.dumps(w, ensure_ascii=False, indent=1), encoding="utf-8")
            novo = json.loads(json.dumps(w))
            todos[wid] = (novo, aplicar(novo))
        for wid, (w, mudou) in todos.items():
            if not mudou:
                print("já estava:", w["name"])
                continue
            corpo = {k: w[k] for k in ("name", "nodes", "connections", "settings")}
            api("PUT", f"/workflows/{wid}", corpo)
            print("ok:", w["name"])
        print("backup em", backup)
    elif modo == "arquivo":
        w = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        if not aplicar(w):
            print("este workflow já tinha a oferta da campanha: nada mudou")
        Path(sys.argv[3]).write_text(json.dumps(w, ensure_ascii=False, indent=1), encoding="utf-8")
        print("ok: importe", sys.argv[3], "no n8n por cima do workflow")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
