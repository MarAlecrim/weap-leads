# Weap Leads CRM: instalação em leads.weap.com.br

No fim o **leads.weap.com.br** passa a abrir a tela nova (Python FastAPI + React), com:

- login;
- busca de leads com nota de 0 a 100 e os motivos;
- ficha da empresa com os sócios (o decisor);
- planilha do disparo;
- página dos clientes atuais.

Ela substitui a tela PHP antiga, no mesmo endereço e com o mesmo banco. O código PHP fica no repositório (pasta `leads/app`) só como referência e para desfazer.

Tempo: uns 20 minutos. A montagem das imagens leva de 5 a 10 minutos no servidor.

---

## 1. Mandar os arquivos novos

No **PowerShell do seu computador**, na pasta onde está o repositório `weap-leads` (no branch certo):

```
git pull
```

```
ssh root@2.29.100.74 "mkdir -p /opt/weap-leads/novos"
```

```
scp -r leads/crm leads/banco/05-nota-dos-leads.sql leads/docker-compose.yml leads/Caddyfile leads/.env.exemplo leads/importador/importar.sh root@2.29.100.74:/opt/weap-leads/novos/
```

## 2. No servidor

Entre com `ssh root@2.29.100.74` e rode um bloco por vez.

Primeiro, guarde uma cópia dos arquivos atuais:

```
cd /opt/weap-leads && mkdir -p backup-crm && cp docker-compose.yml Caddyfile importador/importar.sh backup-crm/
```

Depois, coloque os arquivos novos no lugar:

```
cd /opt/weap-leads && cp -r novos/crm . && cp novos/docker-compose.yml novos/Caddyfile novos/.env.exemplo . && cp novos/importar.sh importador/ && cp novos/05-nota-dos-leads.sql banco/
```

Crie a chave do CRM direto no `.env` (ela não aparece na tela):

```
cd /opt/weap-leads && echo "CRM_SECRET_KEY=$(openssl rand -hex 32)" >> .env
```

Abra o `.env`:

```
nano /opt/weap-leads/.env
```

Acrescente no fim o login do administrador, com o seu e-mail e uma senha que **só você sabe**:

```
CRM_ADMIN_EMAIL=seu@email
CRM_ADMIN_SENHA=uma-senha-forte
```

Salve com Ctrl+O, Enter, e saia com Ctrl+X.

Calcule o número de sócios de cada empresa e o perfil dos clientes. Leva de 5 a 15 minutos:

```
cd /opt/weap-leads && docker compose exec -T db psql -U leads -d leads -f - < banco/05-nota-dos-leads.sql
```

Monte e ligue o CRM:

```
cd /opt/weap-leads && docker compose up -d --build --remove-orphans
```

Confira:

```
cd /opt/weap-leads && docker compose ps && docker compose logs --tail 20 api
```

Abra **https://leads.weap.com.br** e entre com o e-mail e a senha do `.env`. O login antigo da tela PHP não vale mais.

## Se der errado

Para voltar para a tela PHP (o banco não é tocado):

```
cd /opt/weap-leads && cp backup-crm/docker-compose.yml backup-crm/Caddyfile . && cp backup-crm/importar.sh importador/ && docker compose up -d --build --remove-orphans
```

Nunca rode `docker compose down -v` nem `docker volume prune`: isso apaga o banco.

## Como a nota é calculada (0 a 100)

| Item | Pontos | Quando ganha |
| --- | --- | --- |
| Região | 25 | Mesma cidade de um cliente atual ou cidade da região de Londrina |
| Dono decide | 20 | De 1 a 3 sócios |
| Celular | 20 | Tem celular (WhatsApp) |
| Ramo | 15 | Mesma divisão de CNAE de um cliente da oferta escolhida |
| Porte | 10 | Mesmo porte dos clientes |
| E-mail | 5 | Tem e-mail |
| Idade | 5 | Dentro da faixa de idade dos clientes |

As cidades atendidas ficam em `CIDADES_ATENDIDAS` (padrão: Londrina, Cambé, Ibiporã, Arapongas, Rolândia, Apucarana).

## Atualização: MEI e capital social (20/11/2026)

O filtro de porte passa a ter MEI, Microempresa, Pequeno porte, Média e Grande, e entra o filtro de capital social (mínimo e máximo). O MEI vem do arquivo Simples.zip da Receita. A Receita junta média e grande em "Demais", então a tela separa pelo capital social: até R$ 10 milhões é média, acima é grande.

No servidor, depois de copiar `crm/`, `banco/06-simples-mei.sql` e `importador/` atualizados:

```
cd /opt/weap-leads && docker compose exec -T db psql -U leads -d leads -f - < banco/06-simples-mei.sql
```

```
cd /opt/weap-leads && docker compose build importador && docker compose run --rm --entrypoint /importador/importar-simples.sh importador
```

```
cd /opt/weap-leads && docker compose up -d --build api web
```

Daqui pra frente a importação mensal já traz o Simples junto.

## Atualização: Funil e perfis de usuário (fase 2a)

Entra a tela **Funil** (kanban) e o perfil de cada usuário (Administrador, Gestor ou Vendedor, com os números de WhatsApp dele). As tabelas novas são criadas sozinhas quando a API sobe.

No servidor, depois de copiar o `crm/` atualizado:

```
cd /opt/weap-leads && docker compose up -d --build api web
```

Depois, em **Admin**, edite cada usuário e escolha o perfil e os números. O vendedor vê só os leads dos números dele e os que forem passados para ele.

## Atualização: ficha do lead no Funil (fase 2b)

Clicar num card abre a ficha: etapa, valor, responsável e próxima ação, os dados da Receita, a conversa do WhatsApp (só leitura, lida do banco do agente quando a ficha abre), o resumo da IA, as notas e o histórico. A tabela de notas é criada sozinha quando a API sobe.

```
cd /opt/weap-leads && docker compose up -d --build api web
```

## Atualização: painel na tela inicial

A primeira tela passa a ser o **Painel**: fila do disparo, contatados, respostas, interessados, propostas, ganhos, clientes atuais, o funil por etapa, o disparo dos últimos 14 dias, os números por WhatsApp e os leads que precisam de atenção. O vendedor vê só os números dele. A consulta da base foi para o menu **Busca de leads** (`/busca`). No Funil, cada coluna abre com 20 cards e um botão **Carregar mais**. Não há migração.

```
cd /opt/weap-leads && docker compose up -d --build api web
```

## Atualização: busca rápida (nota guardada)

A busca não calcula mais a nota de todas as empresas a cada vez. A nota de cada oferta fica guardada na tabela `receita.notas` (cerca de 2 milhões de linhas e 0,5 GB de disco). A própria API cria e refaz essa tabela em segundo plano quando:
- a importação mensal termina;
- os clientes atuais mudam;
- as cidades atendidas mudam.

O cálculo leva alguns minutos. Enquanto ele roda, a busca usa a tabela anterior. Na primeira vez, quando ainda não existe tabela, a busca calcula a nota na hora, como antes. Não há migração.

```
cd /opt/weap-leads && docker compose up -d --build api
```

## Atualização: conexão dos números na Evolution

Em **Admin → Números de WhatsApp** aparece a coluna **Conexão** (Conectado, Conectando, Desconectado ou "não achado"), atualizada a cada 30 segundos. O CRM pergunta a cada servidor da Evolution quais instâncias existem e como estão.

No servidor, abra o `.env`:

```
nano /opt/weap-leads/.env
```

Acrescente uma linha com cada servidor da Evolution e a chave global dele (a mesma `AUTHENTICATION_API_KEY` da Evolution), separados por `;`. A chave fica só neste arquivo:

```
EVOLUTION_APIS=https://zap7.mercadonet.com.br|CHAVE_DA_ZAP7;https://ENDERECO_DA_OUTRA_EVOLUTION|CHAVE_DELA
```

Depois de copiar o `crm/` e o `docker-compose.yml` atualizados:

```
cd /opt/weap-leads && docker compose up -d --build api web
```

Sem `EVOLUTION_APIS`, a tela funciona igual e só não mostra a coluna.

## Atualização: busca por CNPJ e por atividade (CNAE)

Na **Busca de leads** aparecem três campos novos:
- **CNPJ**: com pontuação ou sem. Com 14 dígitos traz aquela empresa, com 8 dígitos traz a matriz e as filiais. Quando tem CNPJ, os outros filtros são ignorados.
- **Atividade (CNAE)**: escolha uma ou mais atividades da lista da Receita (digite o código ou parte do nome).
- **Procurar a atividade na**: atividade principal, secundária, ou principal ou secundária.

A planilha e o "Mandar para o disparo" usam os mesmos filtros. Não há migração.

```
cd /opt/weap-leads && docker compose up -d --build api web
```

## Atualização: nichos no Admin

Em **Admin > Nichos da busca** o administrador cria, renomeia e apaga os nichos da Busca de leads e escolhe as atividades (CNAE) de cada um. Grava em `receita.nicho_cnaes`, a mesma tabela de antes. Os nichos do agente (`sdr_nichos`, no banco do disparo) não mudam. Não há migração.

```
cd /opt/weap-leads && docker compose up -d --build api web
```

## Atualização: assinatura e cobrança do Clientto pelo Asaas

O que muda:
- **app.clientto.com.br/cadastro**: qualquer empresa cria a conta e ganha 7 dias de teste grátis (50 leads, funil e campanhas em rascunho, sem conectar número nem disparar). Não pede cartão.
- **Assinatura** (menu do administrador da conta): escolhe o plano (mensal ou anual), números extras e implantação, paga por Pix, boleto ou cartão no Asaas; troca de plano, compra pacote de leads, compra número extra, cancela e vê as faturas.
- **Admin → Cobrança** (só WEAP): receita mensal, contas em teste, em atraso, canceladas, avisos do Asaas com erro e a ficha de cada conta (dar cortesia, estender teste, liberar, trocar plano, reativar, cancelar).
- O sistema libera e trava sozinho: pagou, ativa; 1 a 3 dias de atraso, só avisa; 4 a 10, restringe (não gasta leads nem dispara); 11 a 30, suspende (só a tela de assinatura abre); 31, cancela no Asaas.
- As contas que já existem (WEAP e clientes manuais) ficam como estão, sem plano e sem limite novo. Para colocar um cliente antigo num plano, use Admin → Cobrança → Abrir → Plano.

Migração: `0012_assinatura` (roda sozinha quando o `api` sobe).

### 1. Criar a chave do sandbox do Asaas (Márcio)

1. Crie uma conta em https://sandbox.asaas.com (é separada da conta real).
2. Em **Integrações → Chaves de API**, gere a chave. Não mande no chat nem por WhatsApp: passe para o Gab colocar direto no servidor.

### 2. Mandar os arquivos novos

No **PowerShell do seu computador**, na pasta do repositório `weap-leads`, no branch `clientto-assinatura-asaas`:

```
git pull
```

```
git archive -o assinatura.tar HEAD leads/crm leads/docker-compose.yml
```

```
scp assinatura.tar root@37.60.227.24:/opt/weap-leads/
```

### 3. No servidor

Entre com `ssh root@37.60.227.24` e rode um bloco por vez.

Guarde uma cópia:

```
cd /opt/weap-leads && mkdir -p backup-assinatura && cp -r docker-compose.yml crm backup-assinatura/
```

Copie os arquivos novos:

Abra o pacote e confira o que muda no docker-compose (só devem aparecer linhas `>` com CLIENTTO, ASAAS e TESTE; se aparecer outra coisa, pare e confira):

```
cd /opt/weap-leads && rm -rf novos-assinatura && mkdir novos-assinatura && tar -xf assinatura.tar -C novos-assinatura
```

```
cd /opt/weap-leads && diff docker-compose.yml novos-assinatura/leads/docker-compose.yml
```

```
cd /opt/weap-leads && cp -r novos-assinatura/leads/crm . && cp novos-assinatura/leads/docker-compose.yml .
```

Invente um token para o webhook (copie o que aparecer, vai usar no passo 4):

```
openssl rand -hex 24
```

Abra o `.env`:

```
nano /opt/weap-leads/.env
```

Acrescente no fim (troque `CHAVE_DO_SANDBOX` pela chave do passo 1 e `TOKEN_INVENTADO` pelo token acima):

```
ASAAS_URL=https://api-sandbox.asaas.com/v3
ASAAS_API_KEY=CHAVE_DO_SANDBOX
ASAAS_WEBHOOK_TOKEN=TOKEN_INVENTADO
TESTE_ABERTO=true
```

Atenção: a chave do Asaas começa com `$`. Se ela tiver `$`, coloque entre aspas simples: `ASAAS_API_KEY='$aact_...'`.

Suba de novo:

```
cd /opt/weap-leads && docker compose up -d --build api web
```

Confira se a migração rodou e se o Asaas respondeu:

```
cd /opt/weap-leads && docker compose logs api --tail 40
```

### 4. Webhook no painel do Asaas

No Asaas (sandbox primeiro), **Integrações → Webhooks → Adicionar**:
- **URL:** `https://app.clientto.com.br/api/v1/assinatura/asaas/webhook`
- **Token de autenticação:** o mesmo `ASAAS_WEBHOOK_TOKEN`
- **Versão da API:** v3; **Tipo de envio:** sequencial; **Fila de sincronização:** ativada
- **Eventos:** todos de **Cobranças**, todos de **Assinaturas** e todos de **Notas fiscais**

### 5. Teste completo no sandbox

1. Abra https://app.clientto.com.br/cadastro em aba anônima e crie uma conta de teste.
2. Em **Assinatura**, escolha o plano Lista mensal e clique em **Assinar e pagar**.
3. No sandbox, pague a fatura (botão "Confirmar recebimento" na cobrança). Em até 1 minuto a conta fica **Ativa**.
4. Compre um pacote de 100 leads, pague no sandbox e veja o saldo subir.
5. Troque para Prospecção (gera a diferença proporcional), pague e veja o disparo liberado.
6. Cancele e veja a data de fim em **Assinatura**.
7. Em **Admin → Cobrança**, confira se nada ficou em "Avisos do Asaas com erro".

### 6. Passar para produção (só depois do teste)

1. Na conta real do Asaas, gere a chave de produção e repita o webhook do passo 4 com um token novo.
2. Troque no `.env`: `ASAAS_URL=https://api.asaas.com/v3`, `ASAAS_API_KEY` e `ASAAS_WEBHOOK_TOKEN`.
3. Se for aceitar cartão e quiser trocar de plano com cartão, peça ao gerente do Asaas para **ligar a tokenização de cartão** (sem ela o Asaas recusa mudar o valor da assinatura no cartão).
4. Nota fiscal: depois que o contador confirmar, preencha `ASAAS_NFSE_SERVICO` (código do serviço da prefeitura) e `ASAAS_NFSE_ISS`, e configure a emissão de notas na conta do Asaas.
5. Suba de novo:

```
cd /opt/weap-leads && docker compose up -d api
```

### Se der errado

Volte os arquivos e suba de novo (as tabelas novas ficam, sem efeito):

```
cd /opt/weap-leads && cp backup-assinatura/docker-compose.yml . && rm -rf crm && cp -r backup-assinatura/crm .
```

```
cd /opt/weap-leads && docker compose up -d --build api web
```

Para fechar o cadastro aberto sem tirar a cobrança, ponha `TESTE_ABERTO=false` no `.env` e rode `docker compose up -d api`.
