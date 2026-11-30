WITH l AS (SELECT * FROM sdr_leads WHERE id = $1::bigint)
SELECT
  ($2::bigint = (SELECT max(id) FROM sdr_mensagens WHERE lead_id = l.id AND direcao = 'in')) AS sou_ultimo,
  row_to_json(l) AS lead,
  (SELECT row_to_json(i) FROM sdr_instancias i WHERE i.instancia = l.instancia) AS cfg,
  (SELECT jsonb_object_agg(chave, valor) FROM sdr_config) AS conf,
  (SELECT row_to_json(n) FROM sdr_nichos n WHERE n.nicho = l.nicho) AS nicho,
  (SELECT row_to_json(c) FROM sdr_instancias i JOIN sdr_contas c ON c.conta_id = i.conta_id
    WHERE i.instancia = l.instancia) AS conta,
  (SELECT coalesce(json_agg(h ORDER BY h.id), '[]'::json) FROM (
      SELECT id, autor, texto, to_char(criado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM HH24:MI') AS quando
        FROM sdr_mensagens WHERE lead_id = l.id ORDER BY id DESC LIMIT 30) h) AS historico,
  (SELECT coalesce(json_agg(json_build_object('id', m.id, 'tipo', m.tipo, 'url', m.url, 'legenda', m.legenda, 'descricao', m.descricao) ORDER BY m.id), '[]'::json)
     FROM sdr_midias m WHERE m.ativo AND m.nicho IN (l.nicho, 'geral')) AS midias
FROM l;