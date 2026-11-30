# Roteiro do agente por conta (Clientto)

O agente que responde os leads (`03 - Agente Weap WhatsApp`) passa a falar como a **empresa dona do número**. Número de cliente do Clientto usa o roteiro que está no CRM (Admin → Contas, ou Admin → Roteiro do agente para o administrador do cliente). Número da WEAP continua com o roteiro de sempre: o texto que vai para a IA é **idêntico** ao de hoje (conferido com o mesmo lead nas duas versões).

## O que o cliente preenche

| Campo | Exemplo | Onde o agente usa |
| --- | --- | --- |
| O que é a empresa | uma loja de pneus e auto center | "A Bom Pneu é ...", e quando perguntam quem é |
| O que a empresa faz | Vende pneus e faz alinhamento para frotas. | Apresentação da empresa |
| Assunto da conversa | pneus e manutenção de veículos | Fora disso, passa para o responsável |
| O que oferecer ao lead | pneus para frotas, alinhamento | "Frentes que mais fazem sentido" |
| Regras da empresa | Pode dizer que o alinhamento custa a partir de R$ 80. | Seção própria, que vale mais que o roteiro padrão |

O resto do roteiro é o mesmo da WEAP: objetivo (levar quem tem interesse ao responsável), agenda, opt-out, robôs e respostas automáticas, estilo e formato da resposta. Sem regra própria, o agente não fala preço.

## Arquivos

- `1 - Rodar no banco.sql`: tabela `sdr_contas`, coluna `sdr_instancias.conta_id` e permissões para o CRM (`leads_crm`).
- `2 - Prepara prompt.js`: código novo do node **Prepara prompt** (monta o roteiro da conta, ou o da WEAP).
- `3 - Monta contexto.sql`: consulta nova do node **Monta contexto** (traz a conta do número).
- `4 - aplicar no n8n.py`: aplica 2 e 3 pela API e troca a mensagem de sistema do **Agente IA** por `{{ $('Prepara prompt').first().json.sistema }}`. Guarda o workflow antes de mudar.

## Ordem de instalação

1. **Banco** (weap_sdr, servidor do n8n): rodar `1 - Rodar no banco.sql` como administrador.
2. **CRM** (servidor do CRM): deploy da versão nova (`docker compose up -d --build api web`). A migração `0005` roda sozinha.
3. **n8n**: rodar `4 - aplicar no n8n.py` (ou colar os arquivos 2 e 3 nos nodes e trocar a mensagem de sistema do Agente IA). **Só depois do passo 1**, senão o Monta contexto falha.
4. **CRM, Admin → Contas**: abrir a conta do cliente, conferir os números e preencher o roteiro. Ao salvar, o CRM grava em `sdr_contas` e marca a conta dos números em `sdr_instancias`. Se aparecer "falta o SQL", volte ao passo 1.

## Teste

Mande do seu celular "quem é?" para o número do cliente. A resposta tem que dizer o nome da empresa do cliente, não WEAP. Mande também para um número da WEAP: tem que continuar igual.

## Ainda não muda

- A **primeira mensagem do disparo** é do workflow de disparo de cada número. O número do cliente precisa de um workflow próprio, com a mensagem da empresa dele e só pegando as levas em que foi marcado.
- O aviso de lead interessado continua saindo pelo número de avisos da WEAP (`sdr_config.instancia_avisos`) para o celular do responsável do número.
