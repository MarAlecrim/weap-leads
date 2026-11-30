# Disparo persuasivo (30/11/2026)

Números: 7407, 7533, 8220, 1094, 4815 e 6060. **Fora:** os do Fabiano (7187, 6258) e o 0859 (oficinas).

O que mudou nos workflows (já aplicado pela API do n8n; backup em `n8n-backups/antes-persuasao-20261130/` nos arquivos do projeto):
- Prompt novo (`prompt-disparo-weap.txt`): 15+ anos, 1.740+ sites, case do segmento, e "em 2027 os valores sobem; fechando até 31/12 vale a condição atual" (some sozinho depois de 31/12).
- Apresentação como Iasmin ("Quem escreve: Iasmin" fixo no nó Message a model).
- O case vem de uma regra fixa por segmento (especialidades + nome): eos, garage03, inspirecare, amadigi, goldenit, pca, trinity, soreluz, simplestv ou geral.
- "Registra lead no banco" manda a imagem `.../midia/<case>-case.jpg` só no 1º contato; "Registra mídia no banco" grava o envio.
- O campo "Case tem imagem" no prompt usa a lista fixa no nó (hoje só garage03). Depois do deploy das imagens, a lista passa a ter todos os cases com arquivo.

## Instalar
1. **Imagens** (servidor do CRM 37.60.227.24): copiar `leads/crm/frontend/public/midia/*-case.jpg` para `/opt/weap-leads/crm/frontend/public/midia/` e rodar `docker compose up -d --build web` em `/opt/weap-leads`. Conferir `https://leads.weap.com.br/midia/pca-case.jpg`.
2. **SQL** no `weap_sdr` (servidor do n8n 62.171.153.0): `01-midias-cases-e-iasmin.sql`.
3. Avisar o Claude para atualizar a lista "Case tem imagem" nos workflows.

Peças: geradas por `peca/render.js` (Playwright) a partir de prints dos sites.
