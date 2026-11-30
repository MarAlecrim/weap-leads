-- Roteiro do agente por conta (Clientto). Rodar uma vez no banco weap_sdr, como administrador.
-- Pode rodar de novo. Nada é apagado e os números da WEAP não mudam (ficam sem conta).

-- O que o agente precisa saber de cada cliente. Quem escreve aqui é o CRM (Admin → Contas).
CREATE TABLE IF NOT EXISTS sdr_contas (
  conta_id      int PRIMARY KEY,
  empresa       text NOT NULL,
  ramo          text NOT NULL DEFAULT '',  -- ex.: "uma loja de pneus e auto center"
  descricao     text NOT NULL DEFAULT '',  -- o que a empresa faz, em 1 a 3 frases
  assunto       text NOT NULL DEFAULT '',  -- ex.: "pneus e manutenção de veículos"
  oferta        text NOT NULL DEFAULT '',  -- o que oferecer ao lead
  regras        text NOT NULL DEFAULT '',  -- regras próprias (valem mais que as do roteiro padrão)
  atualizado_em timestamptz NOT NULL DEFAULT now()
);

-- De qual conta é o número. Vazio (NULL) = número da WEAP, com o roteiro de sempre.
ALTER TABLE sdr_instancias ADD COLUMN IF NOT EXISTS conta_id int;

-- O CRM (usuário leads_crm) grava o roteiro e marca a conta dos números.
GRANT SELECT, INSERT, UPDATE, DELETE ON sdr_contas TO leads_crm;
GRANT UPDATE (conta_id) ON sdr_instancias TO leads_crm;

-- Conferir:
-- SELECT conta_id, empresa, ramo FROM sdr_contas;
-- SELECT instancia, conta_id FROM sdr_instancias ORDER BY conta_id NULLS FIRST, instancia;
