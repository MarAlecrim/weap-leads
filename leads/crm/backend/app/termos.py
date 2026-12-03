"""Termos de uso e Política de Privacidade do Clientto.

Todo usuário de conta de cliente aceita a versão atual dos termos (que inclui a política) antes de
usar o sistema. Mudou algum dos dois textos, mude VERSAO: todos aceitam de novo no próximo acesso.
Os dois textos também ficam públicos, sem login, em /termos e /privacidade.
"""

VERSAO = "2026-12-01"

# Dados da WEAP que aparecem nos textos
EMPRESA = "Marcio de Oliveira Alecrim"
CNPJ = "68.265.625/0001-47"
FORO = "Curitiba/PR"
EMAIL_PRIVACIDADE = "privacidade@weap.com.br"
ENCARREGADO = "Márcio de Oliveira Alecrim"

_DADOS = {
    "empresa": EMPRESA,
    "cnpj": CNPJ,
    "foro": FORO,
    "email": EMAIL_PRIVACIDADE,
    "encarregado": ENCARREGADO,
    "versao": VERSAO,
}

_TERMOS = """\
# Termos de uso do Clientto

Versão de {versao}. Ao usar o Clientto, você e a empresa da sua conta ("Cliente") concordam com estes termos e com a [Política de Privacidade](/privacidade), que faz parte deles.

## 1. Quem somos e o que é o Clientto

O Clientto é um sistema de {empresa}, CNPJ {cnpj} ("WEAP"), para encontrar empresas na base pública de CNPJs da Receita Federal, organizar os contatos num funil e conversar com eles pelo WhatsApp, com ajuda de um agente de inteligência artificial (IA).

A WEAP não promete resultado de vendas nem garante a entrega de mensagens pelo WhatsApp.

## 2. Uso dos dados (LGPD)

- A base tem os dados que as empresas informam no cadastro do CNPJ e que a Receita Federal publica: razão social, nome fantasia, atividade, endereço, telefone, e-mail e o quadro de sócios. O Clientto não compra nem junta dados de outras fontes.
- Use a base só para contato comercial entre empresas (B2B), com o legítimo interesse de oferecer produtos e serviços que façam sentido para a empresa contatada. Antes de contatar, avalie se a oferta tem relação com a atividade da empresa e guarde esse motivo.
- Microempreendedor individual (MEI) e empresário individual são pessoas físicas. Fale com eles só sobre o negócio deles, nunca sobre assuntos pessoais.
- É proibido usar os dados para revender ou repassar listas, para cobrança, para falar com pessoas físicas sobre assuntos pessoais ou para qualquer finalidade ilegal ou enganosa.
- Nos contatos feitos pelo Clientto, o Cliente é o controlador dos dados e a WEAP é a operadora: a WEAP trata os dados só para prestar o serviço e seguindo as instruções do Cliente.
- Na primeira mensagem, o Cliente se identifica e diz de onde veio o contato (cadastro público do CNPJ). Quem pedir para não receber mensagens entra numa lista única de descadastro e não é contatado de novo por nenhuma conta. Respeite esse pedido também fora do sistema.
- Pedidos de titulares (acesso, correção, exclusão, oposição) que chegarem ao Cliente devem ser respondidos por ele. A WEAP ajuda no que depender do sistema. Pedidos que chegarem à WEAP sobre contatos do Cliente são repassados a ele.
- Planilhas exportadas ficam sob a responsabilidade do Cliente: guarde com segurança, não repasse e apague quando não precisar mais.

## 3. Conversas e inteligência artificial

- As mensagens trocadas pelos números conectados ficam gravadas no Clientto para mostrar a conversa no funil e para o agente de IA responder com contexto. Áudios são transcritos em texto.
- Para responder, o agente envia o histórico da conversa e o roteiro da conta para um provedor de IA, que processa o conteúdo só para gerar a resposta. A lista de suboperadores está na Política de Privacidade.
- O Cliente define o roteiro do agente e responde pelo que o agente diz em nome dele. O agente não deve prometer preços, prazos ou condições que não estejam no roteiro.

## 4. WhatsApp

- O número conectado é do Cliente. O WhatsApp pode restringir ou bloquear números que mandam muitas mensagens para quem não conhece, e esse risco é do Cliente.
- O sistema tem travas (aquecimento do número, limite por dia, só em dias úteis e horário comercial) que não podem ser desligadas pelo Cliente.
- Não use o número principal da sua empresa para prospecção.
- O Clientto conecta o WhatsApp por uma ferramenta de terceiros (Evolution API), não pela API oficial do WhatsApp Business. O uso do WhatsApp continua sujeito às regras do próprio WhatsApp.

## 5. Créditos e pagamento

- O plano tem um número de leads por mês. Exportar a planilha e mandar para o disparo gastam 1 crédito por lead. Ver os leads na tela não gasta.
- Créditos não usados não passam para o mês seguinte.
- Preço, forma de pagamento e reajuste ficam na proposta comercial aceita pelo Cliente.

## 6. Acesso e segurança

- Cada usuário tem login próprio e não pode compartilhar a senha. O Cliente responde pelo que os usuários dele fazem no sistema.
- A WEAP pode suspender a conta, com aviso sempre que possível, em caso de uso contrário a estes termos, de reclamação de pessoas contatadas, de risco à segurança do sistema ou de falta de pagamento.

## 7. Disponibilidade do serviço

O Clientto é oferecido no estado em que se encontra. A WEAP se esforça para manter o sistema no ar e avisa com antecedência as manutenções programadas, mas não garante funcionamento sem interrupções. Falhas do WhatsApp, da Receita Federal, dos provedores de IA ou de internet não são de responsabilidade da WEAP.

## 8. Limitação de responsabilidade

- A WEAP não responde por danos indiretos, lucros cessantes, perda de oportunidades de negócio ou bloqueio de números de WhatsApp.
- A WEAP não responde pelo uso que o Cliente faz dos dados, das planilhas e das mensagens, nem pelo conteúdo enviado em nome do Cliente.
- Em qualquer caso, a responsabilidade total da WEAP fica limitada ao valor pago pelo Cliente nos 12 meses anteriores ao fato.
- O Cliente se compromete a ressarcir a WEAP por multas, condenações e custos causados pelo uso do Clientto em desacordo com estes termos ou com a lei.

## 9. Propriedade intelectual

O sistema, o agente de IA, os roteiros padrão, a marca Clientto e o restante do conteúdo criado pela WEAP são da WEAP. O Cliente recebe o direito de usar o Clientto enquanto a conta estiver ativa, sem poder copiar, revender ou fazer engenharia reversa. Os dados que o Cliente cadastra (roteiro, notas, cards do funil) são do Cliente.

## 10. Auditoria

O Cliente pode pedir à WEAP, por escrito e com antecedência razoável, informações sobre como os dados da conta dele são tratados e protegidos. A WEAP responde por escrito, sem expor dados de outros clientes nem a segurança do sistema.

## 11. Cancelamento

- O Cliente pode cancelar a qualquer momento, conforme a proposta comercial. A WEAP pode encerrar a conta pelos motivos do item 6.
- Depois do cancelamento, o Cliente tem 30 dias para pedir uma cópia dos dados da conta (funil, conversas e notas). Depois disso, os dados da conta são apagados em até 90 dias, menos o que a lei manda guardar e a lista de descadastro, que fica para garantir que quem pediu não seja contatado de novo.

## 12. Mudanças nestes termos

A WEAP pode mudar estes termos e a Política de Privacidade. Mudanças importantes são avisadas no sistema com pelo menos 15 dias de antecedência, e o Cliente aceita a nova versão no próximo acesso. Quem não concordar pode cancelar antes da nova versão valer.

## 13. Lei e foro

Estes termos seguem as leis do Brasil. Fica eleito o foro da comarca de {foro} para resolver qualquer questão sobre eles.

## 14. Contato

Dúvidas sobre estes termos: {email}. Encarregado de dados (DPO) da WEAP: {encarregado}.
"""

_PRIVACIDADE = """\
# Política de Privacidade do Clientto

Versão de {versao}. Esta política explica quais dados pessoais o Clientto trata, por quê, com quem compartilha e como exercer seus direitos. O Clientto é um sistema de {empresa}, CNPJ {cnpj} ("WEAP").

## 1. A quem esta política se aplica

- **Usuários do Clientto:** pessoas das empresas clientes que entram no sistema. Para esses dados, a WEAP é a controladora.
- **Pessoas contatadas pelos clientes:** sócios, responsáveis e funcionários das empresas da base, inclusive microempreendedores individuais. Nesses contatos, o cliente que fez o contato é o controlador, e a WEAP é a operadora.

## 2. Que dados tratamos e de onde vêm

- **Da base pública do CNPJ (Receita Federal):** razão social, nome fantasia, atividade, endereço, telefone e e-mail informados pela empresa no cadastro, e nomes dos sócios. Não compramos dados nem juntamos dados de outras fontes.
- **Das conversas pelo WhatsApp:** número, nome do perfil, mensagens, áudios (transcritos em texto) e o que a pessoa contar na conversa.
- **Dos usuários do sistema:** nome, e-mail, senha (guardada cifrada), conta, registros de acesso e de uso (buscas, planilhas exportadas, envios ao disparo, aceites destes termos).

## 3. Para que usamos e com qual base legal

- Prestar o serviço contratado pelo cliente (contrato).
- Prospecção comercial entre empresas feita pelo cliente (legítimo interesse do cliente, com a oferta relacionada à atividade da empresa contatada e descadastro fácil).
- Segurança, prevenção de abuso e prova de aceites e de uso (legítimo interesse da WEAP e cumprimento de obrigação legal).
- Manter a lista de descadastro, para que quem pediu não seja contatado de novo (legítimo interesse do próprio titular).

Não vendemos dados pessoais nem os usamos para anúncios.

## 4. Inteligência artificial

O agente de IA lê o histórico da conversa e o roteiro da conta para sugerir ou enviar respostas. Ele não toma decisões com efeito jurídico sobre a pessoa. Quem preferir falar com uma pessoa pode pedir isso na conversa.

## 5. Com quem compartilhamos (suboperadores)

- **Provedor de IA:** OpenAI, para gerar respostas e transcrever áudios. O conteúdo é enviado pela API, que não usa esses dados para treinar modelos.
- **Servidores:** Contabo (Alemanha/União Europeia), onde ficam o sistema, os bancos de dados e a conexão com o WhatsApp.
- **WhatsApp (Meta):** as mensagens passam pelo WhatsApp, sujeito às regras e à política de privacidade dele.
- **Autoridades:** quando a lei ou uma ordem judicial exigir.

Alguns desses provedores ficam fora do Brasil. A transferência internacional segue a LGPD, com provedores que oferecem garantias de proteção dos dados.

## 6. Por quanto tempo guardamos

- Dados das conversas e do funil: enquanto a conta do cliente estiver ativa. Depois do cancelamento, são apagados em até 90 dias.
- Registros de acesso ao sistema: 6 meses, como pede o Marco Civil da Internet.
- Aceites dos termos e registros de uso dos créditos: 5 anos, para prova.
- Lista de descadastro: enquanto o Clientto existir, só com o telefone e a data, para garantir que a pessoa não seja contatada de novo.

## 7. Segurança

Acesso só com login e senha individuais, senhas cifradas, conexão criptografada (HTTPS), cada cliente vê só os dados da própria conta e backups do banco de dados. Se houver um incidente de segurança que possa causar risco ou dano relevante, avisamos os clientes afetados e a ANPD, como manda a lei.

## 8. Seus direitos

Você pode pedir confirmação de que tratamos seus dados, acesso, correção, anonimização ou exclusão, portabilidade, informação sobre com quem compartilhamos, e se opor ao tratamento. Para não receber mais mensagens, basta responder na conversa pedindo para parar: o número entra na lista de descadastro de todos os clientes.

Se você foi contatado por um cliente do Clientto, o pedido pode ser feito direto a ele. Se preferir, escreva para {email}: repassamos ao cliente e ajudamos no que depender do sistema. Respondemos em até 15 dias. Você também pode reclamar à Autoridade Nacional de Proteção de Dados (ANPD).

## 9. Contato

Encarregado de dados (DPO): {encarregado}, e-mail {email}.
"""

TEXTO = _TERMOS.format(**_DADOS)
PRIVACIDADE = _PRIVACIDADE.format(**_DADOS)
