"""Ensina o agente "03 - Agente Weap WhatsApp" a marcar o follow-up quando o lead pede contato mais tarde.

Muda 3 nodes, sem mexer no resto:
- Prepara prompt: acrescenta ao roteiro a regra do retorno combinado (com a data de hoje) e os campos
  "retornar_em" e "retornar_motivo" na resposta da IA;
- Valida decisão: confere a data (dia útil, 9h se não disse a hora, entre 1 hora e 2 anos à frente);
- Registra resposta: grava a data e o motivo em sdr_leads.

Só rode DEPOIS do "1 - Rodar no banco.sql". Duas formas:
  pela API (guarda o workflow antes de mudar):
    python "2 - aplicar no n8n.py" api pasta-do-backup        (com N8N_URL e N8N_API_KEY no ambiente)
  por arquivo (baixe o workflow no n8n, gere o novo e importe):
    python "2 - aplicar no n8n.py" arquivo workflow-baixado.json workflow-novo.json
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

WORKFLOW = "3ad8CgVgv4mZOkrJ"
MARCA = "RETORNO COMBINADO"

REGRA = r"""
// Follow-up (retorno combinado): data de hoje para a IA calcular "mês que vem", "sexta" etc.
const _hojeRet = DateTime.now().setZone('America/Sao_Paulo').setLocale('pt-BR');
const REGRA_RETORNO = `

# RETORNO COMBINADO (follow-up)

Agora é ${_hojeRet.toFormat("cccc, dd/MM/yyyy HH:mm")} (horário de Brasília).

Se o lead pedir para ser procurado mais tarde ("me chama mês que vem", "volta a falar em março", "agora não, daqui a 3 meses", "me liga sexta à tarde"):
- responda curto e cordial confirmando quando vai procurar (ex.: "Combinado, te procuro em março!"), sem insistir na oferta;
- preencha "retornar_em" com a data no formato AAAA-MM-DD, ou AAAA-MM-DDTHH:MM se ele disse a hora;
- "mês que vem" ou só o nome do mês = dia 1 desse mês; "semana que vem" = segunda-feira da próxima semana; "daqui a N dias/semanas/meses" = conte a partir de hoje; "mais pra frente", "depois" ou "outra hora" sem prazo = daqui a 30 dias;
- preencha "retornar_motivo" com uma frase curta do que foi combinado (ex.: "pediu para falar em março, depois das férias");
- use status "respondeu" (ou "interessado" se mostrou interesse). Pedir para retomar depois não é "sem_interesse".
Nos outros casos, "retornar_em" e "retornar_motivo" são null. Inclua sempre esses dois campos no JSON de saída, junto com os outros.
`;
"""

VALIDA = r"""
// Follow-up: data em que o lead pediu para ser procurado (dia útil; 9h se não disse a hora; de 1 hora a 2 anos à frente)
let retornar_em = '';
let retornar_motivo = '';
if (r.retornar_em && acao !== 'opt_out' && acao !== 'bot') {
  const zRet = 'America/Sao_Paulo';
  let dRet = DateTime.fromISO(String(r.retornar_em), { zone: zRet });
  const agoraRet = DateTime.now().setZone(zRet);
  if (dRet.isValid) {
    if (dRet.hour === 0 && dRet.minute === 0) dRet = dRet.set({ hour: 9 });
    while (dRet.weekday > 5) dRet = dRet.plus({ days: 1 });
    if (dRet > agoraRet.plus({ hours: 1 }) && dRet < agoraRet.plus({ years: 2 })) {
      retornar_em = dRet.toISO({ suppressMilliseconds: true });
      retornar_motivo = String(r.retornar_motivo || '').trim().slice(0, 200);
    }
  }
}

"""

SQL_ANTES = "       link_reuniao = coalesce(nullif($13, ''), link_reuniao),\n"
SQL_NOVO = SQL_ANTES + (
    "       retornar_em = CASE WHEN $14 <> '' THEN $14::timestamptz ELSE retornar_em END,\n"
    "       retornar_motivo = CASE WHEN $14 <> '' THEN nullif($15, '') ELSE retornar_motivo END,\n"
)
PARAM_ANTES = "v.link_reuniao || '' ]"
PARAM_NOVO = "v.link_reuniao || '', v.retornar_em || '', v.retornar_motivo || '' ]"


def troca(texto: str, antes: str, depois: str, onde: str) -> str:
    assert texto.count(antes) == 1, f"não achei o ponto de mudança em {onde}; me mande o workflow atual"
    return texto.replace(antes, depois)


def aplicar(w: dict) -> dict:
    nos = {n["name"]: n for n in w["nodes"]}
    prep = nos["Prepara prompt"]["parameters"]
    if MARCA in prep["jsCode"]:
        print("o agente já tinha o follow-up: nada mudou")
        return w
    prep["jsCode"] = troca(
        prep["jsCode"],
        "return [{ json: { slots, prompt, sistema,",
        REGRA + "return [{ json: { slots, prompt, sistema: sistema + REGRA_RETORNO,",
        "Prepara prompt",
    )
    val = nos["Valida decisão"]["parameters"]
    val["jsCode"] = troca(
        val["jsCode"],
        "return [{ json: {\n  lead_id: lead.id,\n",
        VALIDA + "return [{ json: {\n  lead_id: lead.id,\n  retornar_em,\n  retornar_motivo,\n",
        "Valida decisão",
    )
    reg = nos["Registra resposta"]["parameters"]
    reg["query"] = troca(reg["query"], SQL_ANTES, SQL_NOVO, "Registra resposta (consulta)")
    reg["options"]["queryReplacement"] = troca(
        reg["options"]["queryReplacement"], PARAM_ANTES, PARAM_NOVO, "Registra resposta (parâmetros)"
    )
    return w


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
        w = api("GET", f"/workflows/{WORKFLOW}")
        (backup / f"{WORKFLOW}.json").write_text(json.dumps(w, ensure_ascii=False, indent=1), encoding="utf-8")
        aplicar(w)
        corpo = {k: w[k] for k in ("name", "nodes", "connections", "settings")}
        api("PUT", f"/workflows/{WORKFLOW}", corpo)
        print("ok: agente atualizado; backup em", backup / f"{WORKFLOW}.json")
    elif modo == "arquivo":
        w = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        aplicar(w)
        Path(sys.argv[3]).write_text(json.dumps(w, ensure_ascii=False, indent=1), encoding="utf-8")
        print("ok: importe", sys.argv[3], "no n8n por cima do workflow 03")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
