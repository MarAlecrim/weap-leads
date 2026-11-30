# Lista única de descadastro (Clientto)

Quem pede para não receber mensagem não é contatado de novo por **nenhuma conta**.

## O que faz

- Tabela `sdr_descadastro` no weap_sdr. Quem já tinha `opt_out` em `sdr_leads` entra na lista.
- Quando o agente marca `opt_out` num lead, o telefone entra sozinho (gatilho em `sdr_leads`).
- A fila (`sdr_fila`) recusa telefone descadastrado e solta quem estava esperando (vira `pulado`, motivo `descadastrado`). Por isso **nenhum workflow do n8n muda**.
- O CRM mostra a lista em Admin → Descadastro (só a WEAP), deixa incluir um telefone à mão (pedido por e-mail, telefone) e tirar só o que foi incluído por engano. Na busca, o telefone descadastrado aparece como "já no disparo" e não vai para planilha nem fila.

## Instalação

1. Rodar `1 - Rodar no banco.sql` no banco **weap_sdr**, como administrador. Pode rodar mais de uma vez.
2. Deploy do CRM (a aba Descadastro avisa se faltar o passo 1).
