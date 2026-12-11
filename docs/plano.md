# Plano: leads, score e CRM da Weap

Documento vivo (com comentários): https://claude.ai/artifact/CFAYmeSnwGc2GuLzDSaJd8

## Resumo

O leads.weap.com.br vira o mini CRM da Weap: dá nota aos leads aprendendo com quem já fechou, controla o funil de cada lead e, no fim, junta os 5 números de WhatsApp numa caixa única.

## Machine learning em três degraus

1. **Semelhança com quem fechou (lookalike):** CNPJs dos clientes atuais (painel de hospedagem) cruzados com a Receita; nota por grupo de CNAE, porte, idade, capital, cidade e MEI.
2. **Pesos ajustados pelo funil:** cada resposta, interesse, reunião e fechamento vira exemplo. Primeiro alvo: "vai responder com interesse".
3. **Modelo treinado:** com ~300 respostas e ~30 fechamentos, regressão logística ou gradient boosting em Python, retreinado todo mês. A tela mostra os motivos da nota.

Decisor por regra: 1 sócio = ele; vários = sócio-administrador; senão "confirmar na conversa".

## Stack

CRM novo em Python FastAPI (backend) + React (frontend), a partir do modelo do leads-filter-fullstack, em `leads/crm/`. Ele substitui a tela PHP no mesmo endereço leads.weap.com.br (decisão do Gab, 20/11/2026: uma interface só).

## Fases

0. Fechar o que está no ar (Gab).
1. Ligar weap_sdr pela rede interna, importar Simples/MEI (feito em 20/11: filtro MEI/ME/EPP/média/grande + capital social), cadastrar clientes atuais, nota de semelhança por oferta.
2. Mini CRM (Novo, No disparo, Respondeu, Interessado, Reunião, Proposta, Fechado, Perdido; responsável; notas; próxima ação) e "Mandar para o disparo" (checa WhatsApp na Evolution, fila única com rodízio dos 5 números).
3. Caixa única do WhatsApp: fila "Precisa de você", resumo e intenção por IA, responder pela tela.
4. Modelo de ML.
5. CRM completo (referência: DeskCom).

## Atendimento por estado (26/11/2026)

Cada número de WhatsApp pode ficar com um ou mais estados (`sdr_instancias.ufs`). Número com estados só dispara para leads desses estados; número sem estados dispara para os demais. Estado exclusivo não vaza para outro atendente, nem com o número desligado. O aviso de lead interessado vai para o celular do responsável pelo número.

Primeiro caso: São Paulo com o Cesar, números 41 98526-1094 (conectado) e 41 98513-4815 (a conectar), avisos no celular dele. A busca tem filtro por estado. Importação da Receita: RS antes de SP.

Instalação: `n8n/atualizacao-atendimento-por-estado/LEIA-ME.md`.

### Números escolhidos por lista (26/11/2026)

No "Mandar para o disparo" dá para escolher quais números disparam aquela leva (`sdr_fila.instancias`). Sem escolha, vale a regra de estados. A escolha manda: o número marcado pega o lead mesmo fora dos seus estados. Depois vem a tela de números no Admin (estados, responsável, aviso, ligar/desligar). Instalação: `n8n/atualizacao-numeros-por-lista/LEIA-ME.md`.

### Tela de números (26/11/2026)

Admin → Números de WhatsApp: estados, responsável, celular de aviso e ligado/desligado de cada número, sem mexer no banco. Só administrador. Instalação: `n8n/atualizacao-tela-de-numeros/LEIA-ME.md`.

Desde 05/12/2026 a antiga aba "Conectar WhatsApp" da WEAP fica dentro de Números de WhatsApp (conectar pelo QR code, reconectar, desconectar), e dá para excluir um número: sai de `sdr_instancias`, da conta e da Evolution; o histórico das conversas fica. Cliente exclui os números da conta dele na aba WhatsApp. Instalação: `n8n/atualizacao-excluir-numero/LEIA-ME.md`. Em Conversas, filtro por etapa do funil, que por padrão esconde os perdidos.


### Número por nicho: oficinas (28/11/2026)

O 41 98861-0859 (Weap-0859) prospecta só oficinas mecânicas, oferecendo site e gestão do Instagram com o case Garage 03 (imagem no 1º contato, vídeo com o agente). Ele só pega as levas em que foi marcado no "Mandar para o disparo"; nunca a fila geral. Instalação: `n8n/atualizacao-disparo-oficinas/LEIA-ME.md`.

### Conversas no CRM (29/11/2026)

Começo da fase 3. Menu Conversas com a aba "Esperando você": o vendedor lê a conversa, responde pelo mesmo número da Evolution e assume ou devolve a conversa para a IA. A mensagem do CRM pausa a IA, como a escrita no celular. Instalação: `n8n/atualizacao-conversa-no-crm/LEIA-ME.md`.

Próximos passos da caixa: link da conversa no aviso de lead interessado, ouvir áudio e ver imagem do lead, transcrição de áudio, resumo da IA ao assumir, respostas prontas e mandar arquivo.

### Números por usuário (09/12/2026)

Gestor com números atribuídos e vendedor só veem e só usam os números de WhatsApp deles, também na API: filtros (Conversas, Funil, Painel, Desempenho), "Mandar para o disparo" (sem escolha, vai pelos números dele, nunca no automático de todos), campanhas (só aparecem as que usam algum número dele; no modal ele só marca os dele, os números de outros que já estavam na campanha continuam). Equipe (issue #61, 2026-12-11): no cadastro do vendedor o admin escolhe o gestor dele. Só o administrador vê tudo; o gestor vê os números e leads dele e dos vendedores que gerencia (gestor sem número nem equipe não vê nada); o vendedor não vê os outros vendedores: nos campos Responsável e Número do funil aparecem só ele e o gestor dele, e ele não pode passar o lead para outro vendedor. "Clientes atuais" é só do administrador.

## Clientto: o CRM vendido como serviço (30/11/2026)

Plano de negócio (preços, concorrentes, LGPD, fases): https://claude.ai/artifact/1GvCjcS3iuVUcSw1fuZYCN

Decisões do Márcio:

- **Nome:** Clientto. Domínio principal clientto.com.br; clientto.app só para proteger o nome. O sistema fica em app.clientto.com.br.
- **Mesmo sistema e mesma base:** roda no servidor do CRM (37.60.227.24), lendo o mesmo schema `receita`. A WEAP vira a primeira conta, e o leads.weap.com.br continua apontando para lá. Os outros estados entram aos poucos, um por vez, olhando o disco.
- **Piloto:** 2 clientes da WEAP, conta criada à mão, cobrança manual por Pix.
- **Bloqueio do WhatsApp:** o risco é do cliente, e o sistema tem travas e avisos para que isso não sobre para a WEAP.

### Fase 1: antes do primeiro cliente entrar

1. **Contas separadas.** Tabela `crm_conta` e `conta_id` em usuário, card do funil, histórico e notas; toda rota filtra pela conta de quem está logado. A chave do card deixa de ser única no sistema e passa a ser única por conta. Tudo o que existe hoje vira a conta 1 (WEAP). Dois níveis de administrador: o da WEAP (vê tudo) e o da conta (só a dele).
2. **Disparo por conta.** `conta_id` em `sdr_instancias` e `sdr_fila` (banco weap_sdr). A leva de um cliente só sai pelos números da conta dele, e a tela de Conversas só mostra conversas desses números. No piloto, cada número novo ganha a sua cópia do workflow de disparo no n8n, como hoje; o workflow único que lê a configuração da conta fica para a fase 2.
3. **Conectar o WhatsApp pela tela** (no Clientto e no leads.weap.com.br). O CRM já usa a chave da Evolution guardada em `EVOLUTION_APIS`. A tela cria a instância no zap7 (nome `clientto-<conta>-<número>`), mostra o QR code, acompanha o estado (conectado, conectando, desconectado), aponta o webhook para o agente (`weap-agente`) e cadastra o número em `sdr_instancias` com a conta. Também permite desconectar. A chave nunca vai para o navegador.
4. **Créditos.** Cada conta tem leads por mês. Exportar a planilha e mandar ao disparo gastam 1 crédito por lead; ver na tela não gasta, e telefone e e-mail aparecem borrados. Tabela de consumo com quem, quando, quantos e quais filtros.
5. **Travas contra bloqueio:**
    - aquecimento: número novo começa com 20 contatos por dia e sobe 10 por dia até o teto do plano;
    - teto de contatos por número por dia e intervalo mínimo entre mensagens;
    - só em dias úteis e horário comercial (regra de feriados que já existe; desde 10/12/2026 feriado municipal, como 8/9 em Curitiba e 10/12 em Londrina, só trava leads daquela cidade);
    - pausa automática do número quando ele cai (monitor de conexão que já existe) ou quando muitos leads pedem para parar;
    - lista única de descadastro (`sdr_descadastro`): quem pede para parar sai para todas as contas, e o "Pega lead da fila" pula esse telefone;
    - na tela de conectar, aviso e aceite: o número é do cliente, o risco de bloqueio é dele, e as recomendações (chip já usado, foto e nome da empresa, não usar o número principal).
6. **Capacidade.** A Evolution (zap7) está no mesmo servidor do n8n (62.171.153.0). Cada número ocupa memória: acompanhar o uso e, ao passar de 75% da memória, levar os números dos clientes para uma Evolution separada.

Feito: contas separadas (item 1) no CRM, com a tela Admin → Contas.

**Roteiro do agente por conta (30/11/2026):** cada conta tem o seu roteiro (o que é a empresa, o que faz, assunto, o que oferecer e regras próprias), editado no Admin. O CRM grava em `sdr_contas` (weap_sdr) e marca a conta dos números em `sdr_instancias.conta_id`; o agente "03" monta o roteiro da conta do número. Número sem conta (WEAP) recebe exatamente o roteiro de antes. Instalação: `n8n/atualizacao-agente-por-conta/LEIA-ME.md`. Falta a primeira mensagem do disparo por conta (workflow do número do cliente).

**Conectar o WhatsApp pela tela (30/11/2026):** aba "WhatsApp" no Admin (WEAP e clientes). O administrador da conta informa o responsável e o celular de aviso, aceita o aviso de risco de bloqueio e lê o QR code. O CRM cria a instância no zap7 com o webhook do agente (nome `Clientto-<conta>-<código>`, ou `Weap-<código>` na WEAP, porque o número só é conhecido depois da leitura), guarda em `crm_whatsapp_pendente` até conectar e então cadastra em `sdr_instancias` (com o número lido) e na conta. Também reconecta e desconecta. O número novo não ganha workflow de disparo nem entra no monitor de conexão sozinho. O piloto da Imóveis House foi cancelado; o disparo por conta fica para depois do sistema completo.

**Créditos, termos e descadastro (30/11/2026):**
- Créditos (item 4): `crm_conta.leads_mes` (0 = sem limite, a WEAP). Planilha e "Mandar para o disparo" gastam 1 por lead e são recusados se passar do saldo do mês (horário de Brasília); cada uso fica em `crm_consumo` com quem, quando, quantos e os filtros. Para contas de clientes telefone e e-mail aparecem borrados na busca e na ficha (o servidor manda valores de mentira, então não dá para tirar o borrado na tela), e a planilha nunca leva quem já está no disparo. Atualizado 03/12/2026: "no disparo" é por empresa (só o disparo dos números da própria conta; a WEAP vê os dela e não os dos clientes; descadastro continua valendo para todos). Lista maior que o saldo abre o aviso "Créditos insuficientes" com o botão de comprar mais, e o saldo fica vermelho com o link de comprar quando sobram 20% ou menos. Até o pagamento existir no sistema, comprar créditos é pelo WhatsApp da WEAP. Também em 03/12 (Márcio): lead pago fica liberado no mês para a conta (`crm_liberado`): baixar de novo, ou baixar e depois mandar ao disparo, não gasta outro crédito, e na tela ele aparece sem borrado. Na busca, trocar de página desmarca os marcados. 04/12 (Márcio): conta de cliente só baixa planilha e manda ao disparo os leads que marcou; "Planilha de todos" e "Todos do filtro" ficam só para a WEAP (o servidor recusa pedido de cliente sem marcados).
- Termos de uso: todo usuário de conta de cliente aceita a versão atual antes de usar o sistema (`crm_aceite`); mudar o texto muda a versão e pede o aceite de novo. O texto é um rascunho e precisa de revisão jurídica antes do primeiro cliente. O aceite do aviso do WhatsApp também fica em `crm_aceite`.
- Descadastro (item 5): `sdr_descadastro` no weap_sdr, alimentado pelo `opt_out` do agente e pela aba Admin → Descadastro; a fila recusa esses telefones. Instalação: `n8n/atualizacao-descadastro/LEIA-ME.md`.

**Termos v2, Política de Privacidade e origem do contato (01/12/2026):** termos versão 2026-12-01 em nome de Marcio de Oliveira Alecrim (CNPJ 68.265.625/0001-47), foro de Curitiba/PR, contato e encarregado (DPO) privacidade@weap.com.br / Márcio. Termos e política ficam públicos em /termos e /privacidade. Regra LGPD aprovada pelo Márcio: a primeira mensagem do disparo (WEAP e clientes) se identifica e diz que o contato veio do cadastro público do CNPJ; o prompt do disparo deixa de proibir essa menção.

**Disparo dos clientes e travas (03/12/2026):** um workflow só (`02 - Clientto - Disparo dos números de clientes`, a cada 15 min) dispara por todos os números de clientes, chamando um sub-workflow por número; não há mais cópia por número. A primeira mensagem usa o roteiro da conta e diz que o contato veio do cadastro público de CNPJ. Travas no banco: aquecimento (20 no 1º dia de disparo, +10 por dia de disparo até o teto de 40), 1 lead por número a cada 15 min, só em dias úteis das 8h às 17h47 e fora de feriado, pausa automática com 3 pedidos para parar em 24 h ou 10% em 7 dias (só a WEAP retoma, em Admin → Números), número desconectado não dispara e o responsável recebe aviso. O agente passa a dizer "cadastro público de CNPJ" quando perguntam de onde veio o contato de um lead da Receita. Aviso de memória do servidor da Evolution acima de 75% para o Márcio (`n8n/monitor-memoria`). O app.clientto.com.br aponta para o mesmo CRM. Instalação: `n8n/atualizacao-disparo-clientes/LEIA-ME.md`.

Fica para depois: workflow único também para os números da WEAP, termos de uso revisados por advogado.

**Planos, cadastro aberto e cobrança pelo Asaas (11/12/2026, aprovado pelo Márcio):** plano completo em https://claude.ai/artifact/B1S6Lwxzuh4CsNQnGJ3WnS. Instalação: `docs/instalacao-crm.md` (Atualização: assinatura e cobrança).
- Planos no código (`app/planos.py`): Lista R$597 (1.000 leads, 1 usuário, sem disparo), Prospecção R$1.797 (3.000, 3 usuários, 1 número, funil, campanhas, disparo, agente), Completo R$4.497 (10.000, 10 usuários, 3 números, tudo). Anual paga 10 e usa 12. Número extra R$147/mês. Implantação R$997 opcional em todos (pré-marcada no Completo), cobrada junto da primeira mensalidade. Pacotes avulsos 100/R$97, 1.000/R$697, 10.000/R$4.970, valem 12 meses e só para conta com plano ativo; gastam depois da cota do ciclo, o mais antigo primeiro. O preço fica gravado na conta (`preco_centavos`), então mudar a tabela não muda quem já assina.
- Ciclo por conta, contado do dia do pagamento, em vez do mês do calendário.
- Teste grátis: 7 dias, 50 leads, sem cartão; vê funil e campanhas, monta campanha em rascunho, mas não conecta número nem dispara. Cadastro em /cadastro com CNPJ, e-mail e celular únicos. `TESTE_ABERTO=false` fecha o cadastro.
- Uma assinatura no Asaas por conta (valor = plano + números extras). Upgrade cobra a diferença proporcional na hora e muda o valor; downgrade vale no próximo ciclo (não no anual). Cancelar mensal: usa até o fim do ciclo. Cancelar anual: devolve pago − meses usados × preço mensal cheio.
- Atraso (sugestão do plano, sem resposta do Márcio ainda): 1 a 3 dias só avisa; 4 a 10 restrita (não gasta leads nem dispara, números pausados); 11 a 30 suspensa (só a tela de assinatura); 31 cancela no Asaas. Contestação de cartão suspende na hora.
- Chave do Asaas só no `.env` do servidor. Webhook em `/api/v1/assinatura/asaas/webhook` com o token `asaas-access-token`; cada aviso fica em `crm_asaas_evento` (não processa duas vezes) e a rodada de 15 em 15 minutos reprocessa erros e concilia com o Asaas (a fila do Asaas pausa e apaga depois de 14 dias).
- Nota fiscal pelo Asaas (por enquanto no MEI do Márcio, aguardando o contador confirmar se pode).
- Conta cancelada: funil, conversas e usuários apagados em 60 dias; faturas e notas 5 anos; logs de acesso 6 meses. Ainda falta o apagamento automático e citar na política de privacidade.
- Fica para depois: confirmar o celular por código no WhatsApp, Turnstile no cadastro, exigir cartão no teste (chave prevista), apagamento automático das contas canceladas.

## Follow-up com lembretes (08/12/2026, aprovado, issue #45)

Objetivo: nenhum combinado com lead é esquecido. Quando o lead diz "me procura mês que vem", "volta a falar em março" ou "me liga sexta", isso vira um follow-up com data, e o vendedor (WEAP ou cliente do Clientto) é lembrado no dia.

**O que é um follow-up.** É a "próxima ação" que o card do funil já tem (texto + data e hora), com três coisas novas: quem é lembrado (o responsável do card; sem responsável, o responsável do número), de onde veio (à mão ou pelo agente) e se já foi avisado. Um follow-up por card: ao concluir, o vendedor marca "feito" (vira nota no card) e pode já marcar o próximo.

**Como entra na agenda.**
1. À mão, na ficha do card (campo que já existe) ou num botão "Agendar follow-up" na tela de Conversas.
2. Pelo agente: quando o lead pede contato mais tarde, o agente "03" grava a data em `sdr_leads` (`retornar_em` + o que foi pedido, em uma frase), responde algo como "combinado, te procuro em março" e para de insistir. A sincronia do CRM cria o follow-up no card. Data vaga: "mês que vem" = primeiro dia útil do mês seguinte às 9h; "mais pra frente"/"depois" sem data = 30 dias; "semana que vem" = segunda às 9h. Sem hora = 9h. Sempre horário de Brasília, em dia útil e fora de feriado.
3. Lead com follow-up marcado não volta para o disparo nem recebe mensagem automática até a data.

**Como lembra.**
- No dia e hora marcados, mensagem no WhatsApp do vendedor, como o aviso de lead interessado de hoje: nome da empresa, o que foi combinado e o link da conversa no CRM. Sai pelo mesmo número do lead. Para isso cada usuário ganha o campo "Celular para avisos"; sem ele, vai para o celular de aviso do número.
- Às 8h de cada dia útil, um resumo para cada vendedor com os follow-ups do dia e os atrasados.
- No CRM: menu novo **Agenda** com Atrasados, Hoje, Próximos 7 dias e Mais tarde, cada linha com empresa, combinado, data, responsável e botões Abrir conversa, Feito e Remarcar. No funil e no Painel o atrasado continua em vermelho, como já é.

**Onde roda.** O CRM guarda tudo (tabela `crm_negocio`, migração alembic) e manda os avisos por um verificador a cada 5 minutos dentro da própria api, usando a Evolution que o CRM já usa nas Conversas. No n8n muda só o agente "03" (prompt + gravar `retornar_em`) e uma coluna nova em `sdr_leads`. Cada conta do Clientto só vê e só é lembrada dos follow-ups dela.

**Instalação (quando o código estiver pronto):** SQL em `weap_sdr` (coluna `retornar_em`), arquivo do agente para colar no n8n e deploy do CRM (api + web), com comandos prontos em `n8n/atualizacao-follow-up/LEIA-ME.md`.

Detalhes da implementação: o lembrete sai pelo número de avisos do agente (`sdr_config.instancia_avisos`), ou pelo número do lead se ele não existir; lembrete que passou mais de 2 dias sem sair (CRM parado) não sai mais, fica só na Agenda; o resumo das 8h sai até o meio-dia se o CRM estava parado às 8h; o que já estava vencido antes da instalação não gera lembrete. O vendedor que remarca uma data trazida do agente não perde a remarcação (a mesma data do agente não volta por cima). Pedir para retomar depois deixa de ser "sem interesse" para o agente.

**Fora desta etapa:** mensagem automática da IA para lead que parou de responder (re-engajamento); vários follow-ups abertos no mesmo card; Google Agenda.

## Campanhas (08/12/2026, aprovado, issue #37)

Objetivo: em vez de mandar leads soltos para o disparo, o vendedor (WEAP ou cliente do Clientto) monta uma **campanha**: para quem, onde, com qual oferta e por quais números. Dá para pausar, retomar e ver o resultado de cada uma. Cada conta só vê e só usa as campanhas e os números dela.

**O que tem numa campanha.**
- Nome (ex.: "Oficinas PR dezembro").
- Público: os filtros da busca que já existem (nicho/CNAE, estado, cidade, porte, nota, só com celular), guardados na campanha.
- Números: um ou mais números de WhatsApp da conta que vão disparar. Só eles disparam os leads da campanha (como a escolha de números do "Mandar para o disparo" de hoje).
- Oferta: um texto curto do que oferecer nesta campanha (ex.: "site + Instagram para oficinas, case Garage 03"). Entra no roteiro da conta, tanto na primeira mensagem quanto no agente que responde. Vazio = roteiro da conta, como hoje.
- Tamanho: quantos leads colocar (até 3.000 por vez), sempre dentro das travas do número: aquecimento, teto diário, horário comercial.
- Situação: rascunho, rodando, pausada, encerrada.

**Como os leads entram.** Ao iniciar, a campanha pega os leads do filtro até o tamanho escolhido, pula quem já está no disparo da conta ou no descadastro e gasta 1 crédito por lead, como o "Mandar para o disparo" (lead já liberado no mês não gasta de novo). Botão "Completar" puxa mais leads do mesmo filtro depois. O "Mandar para o disparo" da busca passa a perguntar "em qual campanha?" (ou cria uma nova com os marcados).

**Como dispara.** `sdr_campanhas` no weap_sdr (conta, nome, números, oferta, limite por dia, situação) e `sdr_fila.campanha_id`. O número só pega lead de campanha rodando em que ele está; pausar a campanha para na hora (os leads que esperam passam para `pausado`). Número em mais de uma campanha pega o lead de nota mais alta entre elas. Leads antigos da fila, sem campanha, seguem a regra de hoje (números escolhidos ou por estado). O lead da campanha entra na fila com os números dela em `sdr_fila.instancias`, então o "Pega lead da fila" dos workflows não muda; só a primeira mensagem e o agente "03" passam a ler a oferta da campanha. Encerrar tira da fila quem não recebeu mensagem (volta para a base; o crédito gasto não volta).

**Resultado.** Menu novo **Campanhas** com a lista e, em cada uma: total, na fila, pausados, enviados, responderam, interessados, pediram para parar e pulados. Na Busca, o botão **Criar campanha** usa os filtros da busca.

**Instalação (quando o código estiver pronto):** SQL no weap_sdr, ajuste da primeira mensagem e do agente "03" no n8n (com backup) e deploy do CRM (api + web), com comandos prontos em `n8n/atualizacao-campanhas/LEIA-ME.md`.

**Fora desta etapa:** campanha contínua que vai puxando leads novos sozinha todo dia (Márcio escolheu leva fixa + Completar); limite próprio de leads por dia; agendar início e fim; teste A/B de mensagens; imagem ou vídeo próprio por campanha (hoje vem do nicho/case); campanha nas Conversas e no card do funil.
