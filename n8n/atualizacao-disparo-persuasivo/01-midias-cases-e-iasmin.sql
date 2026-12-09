-- Disparo persuasivo (30/11/2026): imagens dos cases por segmento + Iasmin nos números da Weap.
-- Rodar no banco weap_sdr (servidor do n8n). Pode rodar mais de uma vez.
-- O disparo escolhe o case pelo segmento do lead e manda a imagem cuja url termina em /<case>-case.jpg,
-- só no 1º contato. nicho = 'case' e usar_no_disparo = false para os fluxos antigos (Fabiano) não pegarem.

BEGIN;

INSERT INTO sdr_midias (nicho, tipo, url, descricao, legenda, usar_no_disparo)
SELECT 'case', 'image', 'https://leads.weap.com.br/midia/' || v.k || '-case.jpg', v.descricao, v.legenda, false
  FROM (VALUES
    ('inspirecare', 'Imagem do case Inspire Home Care (enfermagem e cuidado domiciliar): site feito pela WEAP.', 'Inspire Home Care: site feito pela WEAP.'),
    ('pca',         'Imagem do case PCA Consultoria (consultoria financeira e seguros): site, Google e atendimento por IA feitos pela WEAP.', 'PCA Consultoria: site feito pela WEAP.'),
    ('eos',         'Imagem do case ÉOS (consultoria para escritórios de advocacia): site com atendimento por IA feito pela WEAP.', 'ÉOS: site feito pela WEAP.'),
    ('goldenit',    'Imagem do case GoldenIT (ERP para indústrias de alimentos): site feito pela WEAP.', 'GoldenIT: site feito pela WEAP.'),
    ('trinity',     'Imagem do case Igreja Trinity (Curitiba): site feito pela WEAP.', 'Igreja Trinity: site feito pela WEAP.'),
    ('soreluz',     'Imagem do case Soreluz (locação de guindastes): site e atendimento com IA feitos pela WEAP.', 'Soreluz: site feito pela WEAP.'),
    ('amadigi',     'Imagem do case Alessandra Amadigi Arquitetura (projetos de alto padrão no PR e SC): site feito pela WEAP.', 'Alessandra Amadigi Arquitetura: site feito pela WEAP.'),
    ('simplestv',   'Imagem do case SimplesTV (sinalização digital): site e redes sociais feitos pela WEAP.', 'SimplesTV: site feito pela WEAP.')
  ) AS v(k, descricao, legenda)
 WHERE NOT EXISTS (SELECT 1 FROM sdr_midias m WHERE m.url = 'https://leads.weap.com.br/midia/' || v.k || '-case.jpg');

-- Iasmin em todos os números da Weap, menos os do Fabiano (7187, 6258) e o 0859 (já é Iasmin).
UPDATE sdr_instancias SET nome_ia = 'Iasmin'
 WHERE instancia IN ('Weap-7407','Weap-7533','Agente-Site-Weap-8220','Weap-Alvaro-6060','Weap-8526-1094','Weap-Agente-Novo-4815');

COMMIT;

-- Conferir:
-- SELECT id, nicho, url FROM sdr_midias WHERE nicho = 'case';
-- SELECT instancia, nome_ia FROM sdr_instancias ORDER BY instancia;
