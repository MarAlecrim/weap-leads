# Disparo dos números de clientes do Clientto, com as travas contra bloqueio

Os números conectados por clientes do Clientto passam a disparar sozinhos, sem um workflow por número. A leva que o cliente manda pelo "Mandar para o disparo" só sai pelos números da conta dele (isso o CRM já garante), com a primeira mensagem escrita com o roteiro da conta (Admin → Contas / Roteiro do agente).

Os números da WEAP (sem conta em `sdr_instancias.conta_id`) não mudam: continuam com os workflows de sempre.

## Travas (no banco, `1 - Rodar no banco.sql`)

- **Aquecimento:** o número manda no máximo 20 contatos no 1º dia em que dispara e sobe 10 a cada dia em que já disparou, até o teto (`sdr_instancias.teto_dia`, 40 por padrão). Número parado não volta direto para o teto.
- **Ritmo:** 1 lead por número a cada 15 minutos, com uma espera aleatória de 10 a 50 segundos.
- **Horário:** só em dias úteis, das 8h às 17h47, e nunca em feriado (`sdr_feriado_hoje`), como dizem os termos de uso.
- **Pausa automática:** 3 pedidos para parar em 24 horas, ou 10% ou mais dos contatos dos últimos 7 dias (com pelo menos 3 pedidos), pausam o número. O cliente vê "Pausado" na aba WhatsApp; só a WEAP retoma, em Admin → Números (botão "Retomar").
- **Número desconectado:** não dispara. O responsável do número recebe um WhatsApp quando cai e quando volta.
- **Descadastro:** quem pediu para parar não entra na fila de nenhuma conta (já existia).
- **LGPD:** a primeira mensagem se identifica com o nome da empresa do cliente e diz que o contato veio do cadastro público de CNPJ.

## Arquivos

- `1 - Rodar no banco.sql`: colunas `teto_dia`, `pausado_em` e `pausado_motivo` em `sdr_instancias` e as funções `sdr_enviados_hoje`, `sdr_limite_hoje`, `sdr_confere_pausa` e `sdr_clientes_para_disparar`.
- `2 - Clientto - Disparo de um numero.json`: sub-workflow que dispara 1 lead por um número (baseado no disparo de oficinas, o 0859).
- `3 - Clientto - Disparo dos numeros de clientes.json`: a cada 15 minutos, chama o sub-workflow para cada número que pode disparar agora.
- `prompt-disparo-clientes.md`: roteiro da primeira mensagem e do recontato (usa os campos da conta).
- `4 - aplicar no n8n.py`: cria ou atualiza os dois workflows e ajusta o agente `03` (quando perguntam de onde veio o contato, ele diz "cadastro público de CNPJ" para lead da base da Receita e de cliente). Guarda cópia antes de mudar.

As chaves da Evolution não ficam nos arquivos: os workflows usam a credencial "Evolution API" do n8n.

## Ordem de instalação

1. **Banco** (weap_sdr, servidor do n8n): rodar `1 - Rodar no banco.sql` como administrador.
2. **CRM** (servidor do CRM): deploy da versão nova (`docker compose up -d --build api web caddy`). Não tem migração no CRM.
3. **n8n**: `N8N_URL=https://n8n7.mercadonet.com.br N8N_API_KEY=... python3 "4 - aplicar no n8n.py" pasta-do-backup --ligar`.

## Teste

1. Crie uma conta de teste em Admin → Contas, preencha o roteiro e conecte um número de teste em Admin → WhatsApp (logado como administrador da conta).
2. Ponha na fila um lead com o seu celular, marcado para o número de teste (SQL no weap_sdr):
   ```sql
   INSERT INTO sdr_fila (chave, telefone, nome_empresa, cidade, especialidades, origem, criado_por, instancias)
   VALUES (sdr_chave('55DDDNUMERO'), '55DDDNUMERO@s.whatsapp.net', 'EMPRESA TESTE LTDA', 'Curitiba',
           'Comércio varejista', 'receita', 'teste', ARRAY['Clientto-<conta>-<código>']);
   ```
3. Espere o próximo horário (a cada 15 minutos): chegam 2 mensagens com o nome da empresa da conta e "cadastro público de CNPJ". Responda e veja o agente responder como a empresa da conta.
4. `SELECT * FROM sdr_clientes_para_disparar();` mostra os números que podem disparar agora, com quanto já mandaram e o limite de hoje.
