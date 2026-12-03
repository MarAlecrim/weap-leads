# Aviso de memória da Evolution (servidor do n8n)

A Evolution (zap7) roda no mesmo servidor do n8n (62.171.153.0, 4 GB). Cada número conectado ocupa memória. Quando a memória passa de **75%**, o Márcio recebe um WhatsApp (no máximo 1 a cada 12 horas) para levar os números dos clientes do Clientto para uma Evolution separada.

## Instalação

1. **n8n** (daqui ou do PC): `N8N_URL=https://n8n7.mercadonet.com.br N8N_API_KEY=... python3 criar-workflow.py`. Cria e liga o workflow `00 - Aviso de memória do servidor` e mostra a URL do webhook. Guarde a URL só no crontab do servidor.
2. **Servidor do n8n** (por SSH): copiar o `memoria.sh` para `/opt/monitor/memoria.sh` e dar permissão:
   ```
   mkdir -p /opt/monitor && chmod +x /opt/monitor/memoria.sh
   ```
3. No mesmo servidor, colocar no cron (a cada 30 minutos), trocando a URL:
   ```
   (crontab -l 2>/dev/null; echo "*/30 * * * * /opt/monitor/memoria.sh https://n8n7.mercadonet.com.br/webhook/memoria-XXXX") | crontab -
   ```

## Teste

Rode uma vez com o limite baixo para ver o aviso chegar:
```
sed 's/^LIMITE=75/LIMITE=1/' /opt/monitor/memoria.sh > /tmp/m.sh && sh /tmp/m.sh https://n8n7.mercadonet.com.br/webhook/memoria-XXXX && rm -f /tmp/m.sh /var/tmp/aviso-memoria
```
