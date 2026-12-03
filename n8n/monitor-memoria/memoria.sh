#!/bin/sh
# Aviso de memória do servidor do n8n e da Evolution (zap7). Roda pelo cron a cada 30 minutos.
# Cada número de WhatsApp conectado ocupa memória na Evolution. Passou de 75%, avisa o Márcio
# pelo WhatsApp (no máximo 1 aviso a cada 12 horas), para levar os números dos clientes do
# Clientto para uma Evolution separada antes de o servidor ficar sem memória.
# Uso: memoria.sh URL_DO_WEBHOOK   (a URL fica só no crontab do servidor)
LIMITE=75
URL="$1"
ESTADO=/var/tmp/aviso-memoria
uso=$(awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2} END {printf "%d", (t - a) * 100 / t}' /proc/meminfo)
[ "$uso" -lt "$LIMITE" ] && exit 0
if [ -f "$ESTADO" ] && [ $(( $(date +%s) - $(stat -c %Y "$ESTADO") )) -lt 43200 ]; then
  exit 0
fi
top=$(docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' 2>/dev/null | sort -k2 -h -r | head -3 | tr '\n' ';')
curl -fsS -m 20 -X POST -H 'Content-Type: application/json' \
  -d "{\"uso\": $uso, \"limite\": $LIMITE, \"servidor\": \"$(hostname)\", \"maiores\": \"$top\"}" "$URL" \
  && touch "$ESTADO"
