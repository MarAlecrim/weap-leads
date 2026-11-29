# Conversas: responder o lead pelo CRM

Menu **Conversas**: os leads que responderam no WhatsApp, da conversa mais recente para a mais antiga. A aba **Esperando você** mostra quem escreveu por último e não vai ter resposta da IA (IA pausada, ou a IA não respondeu em 15 minutos). A conversa também aparece no card do funil.

- **Responder:** o vendedor escreve no CRM e a mensagem sai pela Evolution, no mesmo número que falou com o lead. Fica gravado quem escreveu.
- **Assumir conversa:** pausa a IA para aquele lead. Mandar uma mensagem pelo CRM também assume.
- **Devolver para a IA:** faz o mesmo que o link "Reativar IA" do aviso. A IA volta a responder na próxima mensagem do lead.
- As mensagens novas aparecem sozinhas (a tela atualiza a cada 5 segundos).
- Lead que pediu para sair (opt-out) não recebe mensagem pelo CRM.

Quem vê o quê: o administrador vê todas as conversas. O vendedor vê as conversas dos números marcados no usuário dele (Admin → Usuários → Números) e os cards em que ele é o responsável.

O n8n não muda. Quando a Evolution avisa o agente que saiu uma mensagem do número, o agente espera 5 segundos, acha a mensagem que o CRM já gravou e não duplica.

## Ordem de instalação

1. **Banco** (weap_sdr): rodar `1 - Rodar no banco.sql` como administrador. Ele cria a coluna de quem escreveu e dá ao usuário do CRM (`leads_crm`) permissão para gravar mensagens e pausar/reativar a IA. Nada é apagado.
2. **CRM**: deploy da versão nova (`docker compose up -d --build api web`). O `.env` do CRM já precisa ter `EVOLUTION_APIS` (é o mesmo da tela de conexão dos números).

Antes do passo 1 a tela abre e mostra as conversas, mas responder avisa que falta o SQL.
