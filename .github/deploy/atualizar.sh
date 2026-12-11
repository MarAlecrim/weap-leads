#!/usr/bin/env bash
# Roda NO SERVIDOR, chamado pelo .github/workflows/deploy.yml (via ssh ... bash -s).
# Troca o código do CRM pela versão nova e reconstrói só o api e o web.
# Não mexe no .env nem nos volumes (banco, certificados). Nunca usa down -v nem volume prune.
set -euo pipefail

PASTA="${PASTA:-/opt/weap-leads}"
VERSAO="${VERSAO:-desconhecida}"
PACOTE=/tmp/clientto-deploy.tgz

cd "$PASTA"
[ -f .env ] || { echo "Falta $PASTA/.env; parei sem mexer em nada."; exit 1; }
[ -f "$PACOTE" ] || { echo "Falta $PACOTE; parei sem mexer em nada."; exit 1; }

echo "==> Abrindo a versão $VERSAO"
rm -rf .deploy-novo
mkdir .deploy-novo
tar -xzf "$PACOTE" -C .deploy-novo
NOVO=.deploy-novo/leads

echo "==> Conferindo o docker-compose novo com o .env do servidor"
docker compose --project-directory "$PASTA" -f "$NOVO/docker-compose.yml" --env-file .env config -q

echo "==> Guardando a versão atual em .deploy-anterior (para voltar, se precisar)"
rm -rf .deploy-anterior
mkdir .deploy-anterior
cp -a crm docker-compose.yml Caddyfile .deploy-anterior/
[ -f VERSAO ] && cp VERSAO .deploy-anterior/

echo "==> Trocando os arquivos"
rm -rf crm
mv "$NOVO/crm" crm
cp "$NOVO/docker-compose.yml" docker-compose.yml
CADDY_MUDOU=""
if ! cmp -s "$NOVO/Caddyfile" Caddyfile; then
  # cp escreve por cima do mesmo arquivo, então o caddy enxerga a mudança
  cp "$NOVO/Caddyfile" Caddyfile
  CADDY_MUDOU=1
fi
echo "$VERSAO" > VERSAO

echo "==> Reconstruindo e subindo api e web (as migrações rodam quando o api sobe)"
docker compose up -d --build api web

if [ -n "$CADDY_MUDOU" ]; then
  echo "==> Caddyfile mudou; recarregando o caddy"
  docker compose up -d caddy
  docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile
fi

echo "==> Limpando imagens velhas sem uso (não mexe em volumes)"
docker image prune -f > /dev/null

rm -rf .deploy-novo "$PACOTE"
docker compose ps
echo "==> Pronto: versão $VERSAO instalada"
