-- Lista única de descadastro (Clientto): quem pede para não receber mensagem não é contatado de novo
-- por nenhuma conta. Rodar no banco weap_sdr, como administrador. Pode rodar mais de uma vez.
-- Não muda nenhum workflow do n8n: a fila (sdr_fila) passa a recusar e a soltar esses telefones sozinha.

CREATE TABLE IF NOT EXISTS sdr_descadastro (
  chave      text PRIMARY KEY,                 -- sdr_chave(telefone)
  telefone   text,
  motivo     text,
  origem     text NOT NULL DEFAULT 'manual',   -- agente (lead pediu na conversa) ou manual (pela tela do CRM)
  criado_por text,
  criado_em  timestamptz NOT NULL DEFAULT now()
);

-- quem já pediu para parar nas conversas entra na lista
INSERT INTO sdr_descadastro (chave, telefone, motivo, origem)
SELECT chave, coalesce(whatsapp, telefone), 'pediu para parar na conversa', 'agente'
  FROM sdr_leads WHERE opt_out AND chave IS NOT NULL
ON CONFLICT (chave) DO NOTHING;

-- daqui para frente, quando o agente marca opt_out, o telefone entra na lista
CREATE OR REPLACE FUNCTION sdr_descadastra_lead() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.opt_out AND NEW.chave IS NOT NULL THEN
    INSERT INTO sdr_descadastro (chave, telefone, motivo, origem)
    VALUES (NEW.chave, coalesce(NEW.whatsapp, NEW.telefone), 'pediu para parar na conversa', 'agente')
    ON CONFLICT (chave) DO NOTHING;
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS sdr_leads_descadastro ON sdr_leads;
CREATE TRIGGER sdr_leads_descadastro AFTER INSERT OR UPDATE OF opt_out ON sdr_leads
  FOR EACH ROW EXECUTE FUNCTION sdr_descadastra_lead();

-- a fila não aceita telefone descadastrado (o CRM também já não manda)
CREATE OR REPLACE FUNCTION sdr_fila_sem_descadastro() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM sdr_descadastro d WHERE d.chave = NEW.chave) THEN
    RETURN NULL;
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS sdr_fila_descadastro ON sdr_fila;
CREATE TRIGGER sdr_fila_descadastro BEFORE INSERT ON sdr_fila
  FOR EACH ROW EXECUTE FUNCTION sdr_fila_sem_descadastro();

-- telefone descadastrado que ainda esperava na fila sai dela (vira "pulado")
CREATE OR REPLACE FUNCTION sdr_descadastro_solta_fila() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE sdr_fila SET status = 'pulado', motivo = 'descadastrado'
   WHERE chave = NEW.chave AND status = 'novo';
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS sdr_descadastro_fila ON sdr_descadastro;
CREATE TRIGGER sdr_descadastro_fila AFTER INSERT ON sdr_descadastro
  FOR EACH ROW EXECUTE FUNCTION sdr_descadastro_solta_fila();

UPDATE sdr_fila f SET status = 'pulado', motivo = 'descadastrado'
  FROM sdr_descadastro d WHERE d.chave = f.chave AND f.status = 'novo';

-- o CRM lê, inclui e tira da lista (tirar é só para engano; quem pediu não sai)
GRANT SELECT, INSERT, DELETE ON sdr_descadastro TO leads_crm;
GRANT SELECT ON sdr_descadastro TO leads_leitura;
