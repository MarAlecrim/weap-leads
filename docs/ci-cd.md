# CI e CD do CRM (leads.weap.com.br e app.clientto.com.br)

## O que acontece sozinho

- **Em todo pull request (CI):** o GitHub roda os testes do backend (com um Postgres descartável), o ruff, o mypy, o biome do frontend e o build do frontend. Se algo quebrar, o PR fica com um X vermelho e não deve ser mergeado.
- **Em todo merge na main que mexe no sistema (CD):** o GitHub roda o CI de novo e, se passar, instala no servidor `37.60.227.24` (pasta `/opt/weap-leads`):
  1. manda `leads/crm`, `leads/docker-compose.yml` e `leads/Caddyfile`;
  2. guarda a versão atual em `/opt/weap-leads/.deploy-anterior`;
  3. troca os arquivos e roda `docker compose up -d --build api web` (as migrações do banco rodam sozinhas quando o `api` sobe);
  4. se o Caddyfile mudou, recarrega o caddy;
  5. confere se `app.clientto.com.br` e `leads.weap.com.br` responderam.
- **Não mexe** no `.env` do servidor (senhas, chave do Asaas), no banco nem nos certificados. Nunca roda `down -v` nem `volume prune`.
- Mudança só em `docs/` ou `n8n/` não instala nada.
- O commit instalado fica gravado em `/opt/weap-leads/VERSAO`.
- Para instalar de novo sem mudar nada: GitHub → **Actions** → **Deploy** → **Run workflow** → **Run workflow**.

## Configurar (uma vez só)

São 3 partes: criar uma chave no servidor, colar duas coisas no GitHub e conferir o servidor antes do primeiro merge.

### Parte 1: criar a chave no servidor

No **PowerShell do seu computador**, entre no servidor:

```
ssh root@37.60.227.24
```

Agora **no servidor**, rode um bloco por vez.

Cria a chave (não pede senha; é de propósito):

```
ssh-keygen -t ed25519 -N "" -C github-deploy -f /root/.ssh/github_deploy
```

Autoriza essa chave a entrar no servidor:

```
cat /root/.ssh/github_deploy.pub >> /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys
```

Mostra a chave **privada** (vai colar no GitHub no passo seguinte; copie tudo, da linha `-----BEGIN` até a linha `-----END`, incluindo as duas):

```
cat /root/.ssh/github_deploy
```

Mostra a "identidade" do servidor (copie a linha inteira, começa com `ssh-ed25519`):

```
cat /etc/ssh/ssh_host_ed25519_key.pub
```

### Parte 2: colar no GitHub

1. Abra https://github.com/MarAlecrim/weap-leads/settings/secrets/actions
2. Clique em **New repository secret**.
   - Name: `DEPLOY_SSH_KEY`
   - Secret: cole a chave privada (o resultado do `cat /root/.ssh/github_deploy`).
   - Clique em **Add secret**.
3. Clique em **New repository secret** de novo.
   - Name: `DEPLOY_HOST_KEY`
   - Secret: cole a linha que começa com `ssh-ed25519` (o resultado do `cat /etc/ssh/ssh_host_ed25519_key.pub`).
   - Clique em **Add secret**.

Não mande essas chaves no chat nem por WhatsApp. Depois de colar no GitHub, pode apagar a cópia privada do servidor se quiser (o GitHub já tem):

```
rm /root/.ssh/github_deploy
```

(A linha em `authorized_keys` continua; é ela que deixa o GitHub entrar.)

### Parte 3: conferir o servidor antes do primeiro merge

O primeiro deploy vai instalar **tudo o que está na main**, inclusive o que ainda não foi instalado à mão (por exemplo, a assinatura pelo Asaas, migração `0012`). E vai trocar o `docker-compose.yml` e o `Caddyfile` do servidor pelos do GitHub.

**No servidor**, veja qual é a diferença entre o `docker-compose.yml` do servidor e o do GitHub:

```
cd /opt/weap-leads && curl -fsS https://raw.githubusercontent.com/MarAlecrim/weap-leads/main/leads/docker-compose.yml | diff docker-compose.yml -
```

E o mesmo para o Caddyfile:

```
cd /opt/weap-leads && curl -fsS https://raw.githubusercontent.com/MarAlecrim/weap-leads/main/leads/Caddyfile | diff Caddyfile -
```

- Se não aparecer nada, ou só aparecerem linhas com `>` (coisas novas do GitHub), está tudo certo.
- Se aparecerem linhas com `<` (algo que só existe no servidor), **pare** e me mande o que apareceu, porque o deploy apagaria essa mudança.

Pronto. A partir daí, é só mergear o PR e o resto é sozinho.

## Como acompanhar

- GitHub → **Actions**: cada deploy aparece como **Deploy**. Verde = instalado e respondendo. Vermelho = clique nele e veja o passo que falhou.
- No servidor, ver qual versão está instalada:

```
cat /opt/weap-leads/VERSAO
```

## Se der errado

**O deploy ficou vermelho em "Conferir os segredos"**: faltou a Parte 2.

**Ficou vermelho em "Enviar os arquivos" com `Permission denied` ou `Host key verification failed`**: a chave ou a identidade do servidor foram coladas erradas. Refaça a Parte 2 (dá para editar o segredo em **Update**). Se aparecer `Connection timed out`, o firewall do servidor está bloqueando o GitHub na porta 22.

**Ficou vermelho em "Conferir se o sistema respondeu"**: os arquivos já foram trocados. No servidor, veja o erro:

```
cd /opt/weap-leads && docker compose logs --tail 100 api
```

Para voltar para a versão anterior na hora (no servidor):

```
cd /opt/weap-leads && rm -rf crm && cp -a .deploy-anterior/crm crm && cp .deploy-anterior/docker-compose.yml . && cp .deploy-anterior/Caddyfile . && docker compose up -d --build api web
```

Atenção: se a versão nova tinha migração de banco, voltar o código não desfaz a migração. Nesse caso me chame antes.

O jeito certo de corrigir de vez é um novo PR com a correção (ou desfazendo o PR que quebrou); quando ele for mergeado, o deploy roda de novo.
