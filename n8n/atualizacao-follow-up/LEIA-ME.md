# Follow-up com lembretes

O que muda (plano: `docs/plano.md`, "Follow-up com lembretes"):

- **Agenda** no menu do CRM: Atrasados, Hoje, Próximos 7 dias e Mais tarde, com Abrir conversa, Remarcar e Feito.
- O follow-up é a **Próxima ação** do card (texto + quando). Na ficha aparece o botão **Follow-up feito** (vira nota no card). Na tela de Conversas, o botão **Agendar follow-up** abre o card.
- **Lembrete no WhatsApp** na hora marcada e **resumo às 8h** (dias úteis, fora de feriado) com os do dia e os atrasados. Vai para o **Celular para avisos** do responsável do card (em Configurações, ou o admin preenche em Admin → Usuários). Sem ele, vai para o celular de aviso do número. Sai pelo número de avisos do agente.
- **O agente marca sozinho**: quando o lead diz "me procura mês que vem", "volta em março" etc., ele responde "combinado", grava a data e o CRM cria o follow-up no card (marcado "pedido do lead").

## Arquivos

- `1 - Rodar no banco.sql`: duas colunas novas em `sdr_leads` (`retornar_em`, `retornar_motivo`).
- `2 - aplicar no n8n.py`: muda 3 nodes do agente 03 (Prepara prompt, Valida decisão, Registra resposta). Conferido contra o workflow que está no ar (versão de 03/12/2026). Se o workflow mudou, o script para sem estragar nada.

## Ordem de instalação

1. Banco do agente (servidor do n8n): rodar `1 - Rodar no banco.sql`.
2. n8n: aplicar `2 - aplicar no n8n.py` no agente 03. **Só depois do passo 1.**
3. CRM (servidor do CRM): deploy de api e web. A migração `0010` roda sozinha ao subir a api.
4. Cada pessoa preenche o **Celular para avisos** (Configurações → Meu perfil).

Os passos 1 e 3 são independentes: o CRM funciona sem o passo 1 (só não traz as datas do agente).

## Teste

1. Abra um card, preencha Próxima ação com "Teste follow-up" e Quando daqui a 6 minutos. Salve.
2. Em até 5 minutos depois do horário chega no seu WhatsApp "⏰ Follow-up: ..." com o link do CRM.
3. A Agenda mostra o card em Hoje. Clique em Feito: some da Agenda e vira nota no card.
4. Agente: do seu celular, mande para um número da WEAP "agora não, me chama mês que vem". A IA responde "combinado..." e, em até 5 minutos, o card aparece na Agenda com "pedido do lead" no dia 1º útil do mês que vem, às 9h.

## Desligar os lembretes

No `.env` do CRM: `LEMBRETES_LIGADOS=false` e `docker compose up -d api`. A Agenda continua funcionando.
