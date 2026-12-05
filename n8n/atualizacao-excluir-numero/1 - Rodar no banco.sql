-- Botão "Excluir" na tela Números de WhatsApp do CRM. Rodar uma vez no banco weap_sdr, como
-- administrador, depois do n8n/atualizacao-tela-de-numeros/1 - Rodar no banco.sql. Pode rodar de novo.
-- Deixa o usuário do CRM (leads_crm) apagar um número de sdr_instancias. Os leads, as mensagens e a
-- fila não têm chave estrangeira para sdr_instancias: o histórico das conversas fica.

GRANT DELETE ON sdr_instancias TO leads_crm;
