-- Campanhas do disparo (WEAP e contas do Clientto). Rodar uma vez no banco weap_sdr, como administrador.
-- Pode rodar de novo; nada é apagado. Os workflows continuam funcionando sem mudança: o lead de
-- campanha entra na fila com os números da campanha em sdr_fila.instancias, como a escolha de números
-- do "Mandar para o disparo". Pausar a campanha troca os leads que esperam de 'novo' para 'pausado'.

CREATE TABLE IF NOT EXISTS sdr_campanhas (
  id            serial PRIMARY KEY,
  conta_id      int NOT NULL DEFAULT 1,             -- conta do CRM (1 = WEAP)
  nome          text NOT NULL,
  filtros       jsonb NOT NULL DEFAULT '{}',        -- filtros da busca do CRM (público e região)
  instancias    text[] NOT NULL DEFAULT '{}',       -- números que disparam a campanha
  oferta        text NOT NULL DEFAULT '',           -- o que oferecer nesta campanha (vazio = roteiro da conta)
  total         int NOT NULL DEFAULT 0,             -- quantos leads a campanha já pôs na fila
  situacao      text NOT NULL DEFAULT 'rascunho'
                CHECK (situacao IN ('rascunho', 'rodando', 'pausada', 'encerrada')),
  criado_por    text,
  criado_em     timestamptz NOT NULL DEFAULT now(),
  atualizado_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sdr_campanhas_conta_idx ON sdr_campanhas (conta_id, id DESC);

ALTER TABLE sdr_fila ADD COLUMN IF NOT EXISTS campanha_id int REFERENCES sdr_campanhas (id);
CREATE INDEX IF NOT EXISTS sdr_fila_campanha_idx ON sdr_fila (campanha_id) WHERE campanha_id IS NOT NULL;

-- Situação nova na fila: 'pausado' (campanha pausada). Os workflows só pegam 'novo'.
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT conname FROM pg_constraint
            WHERE conrelid = 'sdr_fila'::regclass AND contype = 'c'
              AND pg_get_constraintdef(oid) ILIKE '%status%'
  LOOP
    EXECUTE format('ALTER TABLE sdr_fila DROP CONSTRAINT %I', r.conname);
  END LOOP;
END $$;
ALTER TABLE sdr_fila ADD CONSTRAINT sdr_fila_status_check
  CHECK (status IN ('novo', 'pegando', 'enviado', 'pulado', 'erro', 'pausado'));

-- Oferta da campanha do lead (agente 03). Vazio quando o lead não veio de campanha.
CREATE OR REPLACE FUNCTION sdr_oferta_da_campanha(p_chave text) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT coalesce((SELECT c.oferta FROM sdr_fila f JOIN sdr_campanhas c ON c.id = f.campanha_id
                    WHERE f.chave = p_chave ORDER BY f.id DESC LIMIT 1), '')
$$;

-- O CRM cria e muda as campanhas, pausa e retoma os leads delas e tira da fila os que não
-- saíram quando a campanha é encerrada (voltam para a base).
GRANT SELECT, INSERT, UPDATE ON sdr_campanhas TO leads_crm;
GRANT USAGE ON SEQUENCE sdr_campanhas_id_seq TO leads_crm;
GRANT UPDATE (status, instancias) ON sdr_fila TO leads_crm;
GRANT DELETE ON sdr_fila TO leads_crm;

-- Conferir:
-- SELECT id, conta_id, nome, situacao, total, instancias FROM sdr_campanhas ORDER BY id DESC;
-- SELECT campanha_id, status, count(*) FROM sdr_fila WHERE campanha_id IS NOT NULL GROUP BY 1, 2;
