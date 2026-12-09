# Campanhas

O que muda (plano: `docs/plano.md`, "Campanhas"):

- Menu novo **Campanhas** no CRM (WEAP e Clientto; cada conta só vê as dela). Cada campanha tem nome, público e região (os filtros da busca), os números que disparam, a oferta e a situação (rascunho, rodando, pausada, encerrada), com o resultado: na fila, enviados, responderam, interessados, pediram para parar.
- Na **Busca de leads**, o botão **Criar campanha** usa os filtros da busca: escolha o nome, os números, a oferta e quantos leads colocar agora (até 3.000 por vez, 1 crédito por lead). Depois, **Completar** põe mais leads do mesmo filtro.
- **Pausar** para na hora os leads que esperam (os que já estão saindo terminam). **Encerrar** tira da fila quem ainda não recebeu mensagem: eles voltam para a base. Créditos gastos não voltam.
- O **Mandar para o disparo** ganhou a opção "Numa campanha".
- A **oferta** da campanha vai para a primeira mensagem e para o agente 03. Campanha sem oferta usa o roteiro de sempre.

## Arquivos

- `1 - Rodar no banco.sql`: tabela `sdr_campanhas`, coluna `sdr_fila.campanha_id`, situação `pausado` na fila e as permissões do CRM.
- `2 - aplicar no n8n.py`: a oferta da campanha nos 10 workflows de disparo (9 da WEAP e o do Clientto) e no agente 03. Conferido contra os workflows no ar em 08/12/2026. Se algum mudou, o script para antes de mexer em qualquer um. Guarda cópia de todos antes.

Os workflows de disparo não precisam de outra mudança: o lead da campanha entra na fila com os números dela, como na escolha de números de hoje.

## Ordem de instalação

1. Banco do agente (servidor do n8n, 62.171.153.0): rodar `1 - Rodar no banco.sql`.
2. n8n: rodar `2 - aplicar no n8n.py`. **Só depois do passo 1** (as consultas novas leem `sdr_campanhas`).
3. CRM (servidor do CRM, 37.60.227.24): deploy de api e web. Não tem migração no CRM.

O CRM pode subir antes do passo 1: a tela Campanhas avisa que ainda não foi instalada.

### Passo 1: banco

No PowerShell do seu PC, na pasta do repositório:

```
cd C:\Marcio\Negocios\Clawd\repositorio\weap-leads
```

```
git pull
```

```
scp "n8n/atualizacao-campanhas/1 - Rodar no banco.sql" root@62.171.153.0:/tmp/campanhas.sql
```

No servidor do n8n (`ssh root@62.171.153.0`), backup e SQL:

```
docker exec $(docker ps -q -f name=postgres_postgres) pg_dump -U postgres -Fc weap_sdr > /root/backups/weap_sdr-antes-campanhas.dump
```

```
docker exec -i $(docker ps -q -f name=postgres_postgres) psql -U postgres -d weap_sdr -v ON_ERROR_STOP=1 < /tmp/campanhas.sql
```

Tem que terminar sem `ERROR`.

### Passo 2: n8n

No PowerShell, na pasta do repositório (troque `SUA_CHAVE` pela chave da API do n8n; ela não fica salva):

```
$env:N8N_URL="https://n8n7.mercadonet.com.br"; $env:N8N_API_KEY="SUA_CHAVE"
```

```
python "n8n/atualizacao-campanhas/2 - aplicar no n8n.py" api backup-n8n-campanhas
```

Tem que aparecer `ok:` para os 11 workflows (10 disparos e o agente).

### Passo 3: CRM

Como nos outros deploys (`docker compose up -d --build api web` em `/opt/weap-leads`).

## Teste

1. Na Busca, filtre um nicho e uma cidade, clique em Buscar e depois em **Criar campanha**. Nome "Teste", um número, oferta "Site para oficinas", 1 lead. Em Campanhas ela aparece "Rodando" com 1 na fila.
2. Clique em **Pausar**: o lead passa para "pausados". **Retomar** volta para a fila.
3. Para ver a mensagem com a oferta, ponha o seu celular numa campanha (SQL no weap_sdr, troque o id e o número):
   ```sql
   INSERT INTO sdr_fila (chave, telefone, nome_empresa, cidade, especialidades, origem, criado_por, instancias, campanha_id)
   SELECT sdr_chave('55DDDNUMERO'), '55DDDNUMERO@s.whatsapp.net', 'EMPRESA TESTE LTDA', 'Curitiba',
          'Manutenção de veículos', 'receita', 'teste', instancias, id
     FROM sdr_campanhas WHERE id = 1;
   ```
   No próximo disparo do número, a segunda mensagem fala da oferta. Responda e o agente continua na mesma oferta.
4. Encerre a campanha de teste: quem não recebeu volta para a base.

## Desfazer

- n8n: importar os arquivos da pasta `backup-n8n-campanhas` por cima dos workflows.
- Banco: as colunas e a tabela novas não atrapalham nada; para pausar tudo, encerre as campanhas na tela.
