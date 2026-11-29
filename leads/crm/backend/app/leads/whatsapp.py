"""Conversa pelo CRM: o vendedor responde o lead pelo mesmo número da Evolution e assume ou devolve a
conversa para a IA.

O caminho da mensagem que sai:
1. o CRM manda pela Evolution (/message/sendText/<instância>) e recebe o id da mensagem;
2. grava em sdr_mensagens (autor "humano", com o nome de quem escreveu) e pausa a IA no sdr_leads;
3. a Evolution avisa o n8n (fromMe). O agente espera 5 s, acha o msg_id já gravado e não duplica.

A IA pausada não responde o lead. Devolver para a IA faz o mesmo que o link "Reativar IA" do aviso.
"""

import logging
import re
from typing import Any

import httpx
from sqlalchemy import text

from app.leads import evolution, repo

log = logging.getLogger(__name__)

MAX_TEXTO = 4000


class ErroConversa(RuntimeError):
    """Algo que o vendedor precisa saber (vai para a tela como está)."""

    def __init__(self, msg: str, status: int = 409) -> None:
        super().__init__(msg)
        self.status = status


SEM_SQL = (
    "O CRM ainda não pode gravar no banco do agente. Falta rodar o SQL "
    "n8n/atualizacao-conversa-no-crm/1 - Rodar no banco.sql."
)

# Mesma regra do nó "Pausa IA se foi humano" do agente: só muda o status de quem está em conversa
_PAUSA = """
UPDATE sdr_leads
   SET ia_pausada = true,
       status = CASE WHEN sdr_em_conversa(status) AND status NOT IN ('agendado', 'sem_interesse')
                     THEN 'humano' ELSE status END,
       atualizado_em = now()
 WHERE id = :id
"""
# Mesma regra do nó "Reativa IA" do agente
_REATIVA = """
UPDATE sdr_leads
   SET ia_pausada = false,
       status = CASE WHEN status = 'humano' THEN 'respondeu' ELSE status END,
       atualizado_em = now()
 WHERE id = :id
"""


def _engine() -> Any:
    eng = repo._engine_agente()
    if not eng:
        raise ErroConversa("O CRM não está ligado ao banco do agente.", 503)
    return eng


def _lead(c: Any, chave: str) -> Any:
    lead = c.execute(
        text(
            """SELECT id, instancia, coalesce(whatsapp, telefone) AS fone, opt_out, ia_pausada, status
                 FROM sdr_leads WHERE chave = :c"""
        ),
        {"c": chave},
    ).first()
    if not lead:
        raise ErroConversa(
            "Este lead ainda não recebeu o disparo: não há conversa no WhatsApp."
        )
    return lead


def _pode_gravar(c: Any) -> bool:
    return bool(
        c.execute(
            text(
                """SELECT has_table_privilege('sdr_mensagens', 'INSERT')
                      AND has_column_privilege('sdr_leads', 'ia_pausada', 'UPDATE')
                      AND has_column_privilege('sdr_leads', 'status', 'UPDATE')
                      AND has_column_privilege('sdr_leads', 'atualizado_em', 'UPDATE')
                      AND EXISTS (SELECT 1 FROM information_schema.columns
                                   WHERE table_name = 'sdr_mensagens' AND column_name = 'usuario')"""
            )
        ).scalar()
    )


def numero_whatsapp(fone: str | None) -> str:
    """Só dígitos, com 55 na frente (a Evolution acerta o 9º dígito sozinha)."""
    d = re.sub(r"\D", "", fone or "")
    if len(d) in (10, 11):
        d = "55" + d
    return d


def _servidor(instancia: str) -> tuple[str, str]:
    srv = evolution.servidores()
    if not srv:
        raise ErroConversa(
            "A Evolution não está configurada no CRM (EVOLUTION_APIS).", 503
        )
    if len(srv) == 1:
        return srv[0]
    onde = evolution.servidor_de(instancia)
    if not onde:
        raise ErroConversa(f"Não achei o número {instancia} em nenhuma Evolution.")
    return onde


def _envia(instancia: str, numero: str, texto: str) -> str | None:
    url, chave = _servidor(instancia)
    try:
        r = httpx.post(
            f"{url}/message/sendText/{instancia}",
            headers={"apikey": chave},
            json={"number": numero, "text": texto},
            timeout=25,
        )
    except httpx.HTTPError as e:
        log.warning("Evolution fora do ar ao enviar por %s: %s", instancia, e)
        raise ErroConversa(
            "Não consegui falar com a Evolution. Tente de novo em instantes.", 502
        ) from e
    if r.status_code >= 400:
        log.warning(
            "Evolution recusou envio por %s: %s %s",
            instancia,
            r.status_code,
            r.text[:300],
        )
        raise ErroConversa(
            f"A Evolution não enviou (número {instancia} desconectado ou erro {r.status_code}).",
            502,
        )
    try:
        return ((r.json() or {}).get("key") or {}).get("id")
    except ValueError:
        return None


def responder(chave: str, texto: str, usuario: str) -> str | None:
    """Manda o texto ao lead pelo número dele e pausa a IA. Devolve o id da mensagem no WhatsApp."""
    texto = texto.strip()
    if not texto:
        raise ErroConversa("Escreva a mensagem.", 422)
    if len(texto) > MAX_TEXTO:
        raise ErroConversa(f"Mensagem longa demais (máximo {MAX_TEXTO} letras).", 422)
    eng = _engine()
    with eng.connect() as c:
        lead = _lead(c, chave)
        if not _pode_gravar(c):
            raise ErroConversa(SEM_SQL)
    if lead.opt_out:
        raise ErroConversa("Este lead pediu para não receber mais mensagens.")
    if not lead.instancia:
        raise ErroConversa("Não sei por qual número este lead foi atendido.")
    numero = numero_whatsapp(lead.fone)
    if len(numero) < 12:
        raise ErroConversa("Telefone do lead inválido.")
    msg_id = _envia(lead.instancia, numero, texto)
    # A mensagem já saiu: daqui para a frente, erro no banco só vai para o log
    try:
        with eng.begin() as c:
            c.execute(
                text(
                    """INSERT INTO sdr_mensagens (lead_id, instancia, direcao, autor, texto, msg_id, usuario)
                       SELECT :id, :inst, 'out', 'humano', :t, :mid, :u
                        WHERE CAST(:mid AS text) IS NULL
                           OR NOT EXISTS (SELECT 1 FROM sdr_mensagens WHERE msg_id = CAST(:mid AS text))"""
                ),
                {
                    "id": lead.id,
                    "inst": lead.instancia,
                    "t": texto,
                    "mid": msg_id,
                    "u": usuario,
                },
            )
            if msg_id:  # se o agente gravou antes, marca quem escreveu
                c.execute(
                    text(
                        "UPDATE sdr_mensagens SET usuario = :u WHERE msg_id = :mid AND usuario IS NULL"
                    ),
                    {"u": usuario, "mid": msg_id},
                )
            c.execute(text(_PAUSA), {"id": lead.id})
    except Exception:
        log.exception("Mensagem enviada, mas não gravei no banco do agente")
    return msg_id


def ligar_ia(chave: str, ligada: bool) -> None:
    """Devolve a conversa para a IA (ligada) ou assume (pausa a IA)."""
    eng = _engine()
    with eng.begin() as c:
        lead = _lead(c, chave)
        if not _pode_gravar(c):
            raise ErroConversa(SEM_SQL)
        c.execute(text(_REATIVA if ligada else _PAUSA), {"id": lead.id})


_LISTA = """
SELECT l.chave, l.ia_pausada OR l.status = 'humano' AS ia_pausada, l.opt_out,
       m.autor, m.texto, m.criado_em,
       m.autor = 'lead' AND (l.ia_pausada OR l.status = 'humano'
                             OR m.criado_em < now() - interval '15 minutes') AS esperando
  FROM sdr_leads l
  JOIN LATERAL (
    SELECT autor, texto, criado_em FROM sdr_mensagens
     WHERE lead_id = l.id ORDER BY id DESC LIMIT 1
  ) m ON true
 WHERE l.ultima_resposta_em IS NOT NULL
   AND (CAST(:todas AS boolean) OR l.chave = ANY(:chaves))
   AND (CAST(:inst AS text) = '' OR l.instancia = :inst)
 ORDER BY m.criado_em DESC
 LIMIT :lim
"""


def conversas(
    chaves: list[str] | None, instancia: str = "", limite: int = 300
) -> list[dict[str, Any]]:
    """Leads que já responderam, da conversa mais recente para a mais antiga, com a última mensagem.
    chaves=None: todos. "esperando" = a última mensagem é do lead e a IA não vai responder
    (pausada, ou não respondeu em 15 min)."""
    eng = _engine()
    with eng.connect() as c:
        return [
            dict(r._mapping)
            for r in c.execute(
                text(_LISTA),
                {
                    "todas": chaves is None,
                    "chaves": chaves or [],
                    "inst": instancia,
                    "lim": limite,
                },
            )
        ]
