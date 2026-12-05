# Excluir número de WhatsApp pelo CRM

O botão de lixeira em Admin → Números de WhatsApp (e na aba WhatsApp das contas de clientes) apaga o
número de `sdr_instancias`, da conta e da Evolution. As conversas e os leads ficam.

Antes de usar, rode uma vez no banco **weap_sdr** (servidor do n8n), como administrador:

`1 - Rodar no banco.sql` (só um GRANT DELETE para o usuário leads_crm).

Sem esse SQL, o CRM mostra "falta o SQL de excluir número" e não apaga nada.
