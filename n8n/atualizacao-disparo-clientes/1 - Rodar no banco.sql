-- Disparo dos números de clientes do Clientto, com as travas contra bloqueio.
-- Rodar uma vez no banco weap_sdr, como administrador. Pode rodar de novo; nada é apagado.
-- Os números da WEAP (sdr_instancias.conta_id vazio) não mudam: continuam com os workflows de sempre.

-- Teto de contatos por dia depois do aquecimento.
ALTER TABLE sdr_instancias ADD COLUMN IF NOT EXISTS teto_dia int NOT NULL DEFAULT 40;
-- Pausa automática (muitos pedidos para parar). Só a WEAP retoma, pelo CRM.
ALTER TABLE sdr_instancias ADD COLUMN IF NOT EXISTS pausado_em timestamptz;
ALTER TABLE sdr_instancias ADD COLUMN IF NOT EXISTS pausado_motivo text;

-- Início do dia de hoje no horário de Brasília.
CREATE OR REPLACE FUNCTION sdr_hoje_inicio() RETURNS timestamptz
LANGUAGE sql STABLE AS $$
  SELECT date_trunc('day', now() AT TIME ZONE 'America/Sao_Paulo') AT TIME ZONE 'America/Sao_Paulo'
$$;

-- Quantos contatos o número já mandou hoje.
CREATE OR REPLACE FUNCTION sdr_enviados_hoje(p_inst text) RETURNS int
LANGUAGE sql STABLE AS $$
  SELECT count(*)::int FROM sdr_fila
   WHERE instancia = p_inst AND status = 'enviado' AND enviado_em >= sdr_hoje_inicio()
$$;

-- Limite de hoje. Aquecimento: 20 no 1º dia em que o número dispara e +10 a cada dia em que
-- ele já disparou, até o teto. Um número parado não volta direto para o teto.
CREATE OR REPLACE FUNCTION sdr_limite_hoje(p_inst text) RETURNS int
LANGUAGE sql STABLE AS $$
  SELECT least(coalesce(max(i.teto_dia), 40), 20 + 10 * (
           SELECT count(DISTINCT (f.enviado_em AT TIME ZONE 'America/Sao_Paulo')::date)
             FROM sdr_fila f
            WHERE f.instancia = p_inst AND f.status = 'enviado' AND f.enviado_em < sdr_hoje_inicio()))::int
    FROM sdr_instancias i WHERE i.instancia = p_inst
$$;

-- Pausa o número quando muitos leads pedem para parar: 3 ou mais em 24 horas, ou 10% ou mais
-- dos contatos dos últimos 7 dias (com pelo menos 3 pedidos). Devolve o motivo, se pausou.
CREATE OR REPLACE FUNCTION sdr_confere_pausa(p_inst text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  dia int; semana int; enviados int; motivo text;
BEGIN
  SELECT count(*) FILTER (WHERE d.criado_em >= now() - interval '24 hours'),
         count(*)
    INTO dia, semana
    FROM sdr_descadastro d
    JOIN sdr_leads l ON l.chave = d.chave
   WHERE l.instancia = p_inst AND d.criado_em >= now() - interval '7 days';
  SELECT count(*) INTO enviados FROM sdr_fila
   WHERE instancia = p_inst AND status = 'enviado' AND enviado_em >= now() - interval '7 days';
  IF dia >= 3 THEN
    motivo := dia || ' pedidos para parar nas últimas 24 horas';
  ELSIF semana >= 3 AND semana * 10 >= enviados THEN
    motivo := semana || ' pedidos para parar em ' || enviados || ' contatos nos últimos 7 dias';
  END IF;
  IF motivo IS NOT NULL THEN
    UPDATE sdr_instancias SET pausado_em = now(), pausado_motivo = motivo
     WHERE instancia = p_inst AND pausado_em IS NULL;
  END IF;
  RETURN motivo;
END $$;

-- Números de clientes que podem disparar agora: ligados, sem pausa, abaixo do limite
-- de hoje, fora de feriado e com lead esperando numa leva marcada para eles.
-- Antes, confere a pausa de cada número de cliente.
CREATE OR REPLACE FUNCTION sdr_clientes_para_disparar()
RETURNS TABLE (instancia text, conta_id int, responsavel_whatsapp text, enviados_hoje int, limite_hoje int)
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM sdr_confere_pausa(i.instancia)
     FROM sdr_instancias i
    WHERE i.conta_id IS NOT NULL AND i.pausado_em IS NULL;
  RETURN QUERY
  SELECT i.instancia, i.conta_id, i.responsavel_whatsapp, sdr_enviados_hoje(i.instancia), sdr_limite_hoje(i.instancia)
    FROM sdr_instancias i
    JOIN sdr_contas c ON c.conta_id = i.conta_id
   WHERE i.ativo AND i.tipo = 'prospeccao' AND i.pausado_em IS NULL
     AND sdr_feriado_hoje() IS NULL
     AND sdr_enviados_hoje(i.instancia) < sdr_limite_hoje(i.instancia)
     AND EXISTS (SELECT 1 FROM sdr_fila f
                  WHERE i.instancia = ANY(f.instancias)
                    AND (f.status = 'novo'
                         OR (f.status = 'pegando' AND f.pego_em < now() - interval '30 minutes' AND f.tentativas < 2)))
   ORDER BY i.instancia;
END $$;

-- A WEAP retoma pelo CRM o número pausado.
GRANT UPDATE (pausado_em, pausado_motivo, teto_dia) ON sdr_instancias TO leads_crm;
GRANT EXECUTE ON FUNCTION sdr_hoje_inicio(), sdr_enviados_hoje(text), sdr_limite_hoje(text) TO leads_crm;

-- Conferir:
-- SELECT instancia, conta_id, teto_dia, pausado_motivo,
--        sdr_enviados_hoje(instancia), sdr_limite_hoje(instancia)
--   FROM sdr_instancias WHERE conta_id IS NOT NULL;
-- SELECT * FROM sdr_clientes_para_disparar();
