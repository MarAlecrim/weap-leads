-- Follow-up com lembretes: o agente grava aqui a data em que o lead pediu para ser procurado.
-- Rodar no banco weap_sdr (servidor do n8n), como administrador. Pode rodar mais de uma vez.
-- O CRM (leads_crm) já lê todas as tabelas (GRANT SELECT ON ALL TABLES).
ALTER TABLE sdr_leads
  ADD COLUMN IF NOT EXISTS retornar_em timestamptz,
  ADD COLUMN IF NOT EXISTS retornar_motivo text;
