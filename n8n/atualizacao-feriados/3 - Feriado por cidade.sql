-- Feriado municipal só vale para leads daquela cidade (10/12/2026, Márcio).
-- Antes: 8/9 (Curitiba) e 10/12 (Londrina) paravam todos os números, inclusive SP.
-- Rodar uma vez no banco weap_sdr (node Postgres do n8n). Pode rodar de novo sem problema.
-- Os disparos já leem a coluna "cidade" assim que ela existir (não precisa mexer no n8n).

ALTER TABLE sdr_feriados ADD COLUMN IF NOT EXISTS cidade text;  -- NULL = vale para todo lugar

UPDATE sdr_feriados SET cidade = 'Curitiba' WHERE to_char(data, 'MM-DD') = '09-08' AND nome LIKE '%Curitiba%';
UPDATE sdr_feriados SET cidade = 'Londrina' WHERE to_char(data, 'MM-DD') = '12-10' AND nome LIKE '%Londrina%';

-- Sem cidade: só feriado que vale para todos (usado pelo Clientto e pelo CRM).
CREATE OR REPLACE FUNCTION sdr_feriado_hoje() RETURNS text LANGUAGE sql STABLE AS $$
  SELECT nome FROM sdr_feriados
   WHERE data = (now() AT TIME ZONE 'America/Sao_Paulo')::date AND cidade IS NULL
   LIMIT 1
$$;

-- Com cidade: feriado de todos ou o da cidade do lead.
CREATE OR REPLACE FUNCTION sdr_feriado_hoje(p_cidade text) RETURNS text LANGUAGE sql STABLE AS $$
  SELECT nome FROM sdr_feriados
   WHERE data = (now() AT TIME ZONE 'America/Sao_Paulo')::date
     AND (cidade IS NULL OR lower(cidade) = lower(btrim(p_cidade)))
   ORDER BY cidade NULLS FIRST
   LIMIT 1
$$;

-- Conferir: hoje (10/12) a 1ª coluna sai vazia, a 2ª "Aniversário de Londrina".
SELECT sdr_feriado_hoje() AS todos, sdr_feriado_hoje('LONDRINA') AS londrina, sdr_feriado_hoje('São Paulo') AS sp;
