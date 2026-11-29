-- Conversa pelo CRM: o vendedor responde o lead pelo CRM e assume ou devolve a conversa para a IA.
-- Rodar uma vez no banco weap_sdr, como administrador. Pode rodar de novo.
-- O usuário do CRM (leads_crm) passa a poder gravar mensagens e pausar/reativar a IA de um lead.
-- Ele continua sem poder apagar nada nem mexer nas outras colunas do sdr_leads.

-- Quem do CRM escreveu a mensagem (vazio nas mensagens da IA, do disparo e do celular)
ALTER TABLE sdr_mensagens ADD COLUMN IF NOT EXISTS usuario text;

GRANT INSERT ON sdr_mensagens TO leads_crm;
GRANT USAGE ON SEQUENCE sdr_mensagens_id_seq TO leads_crm;
GRANT UPDATE (usuario) ON sdr_mensagens TO leads_crm;
GRANT UPDATE (ia_pausada, status, atualizado_em) ON sdr_leads TO leads_crm;
