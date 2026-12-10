# Disparo não envia em feriado

Em feriado, os 5 disparos não mandam nada e não marcam nada na planilha. A linha fica esperando o próximo dia útil. O agente continua respondendo quem chamar.

**Antes:** esta mudança usa o If "É de outro número?" da pasta `atualizacao-disparo-sem-repetir`. Se ele ainda não foi colocado em algum número, coloque primeiro. Sem ele, o lead seria marcado como "pulado" na planilha.

1. Rode `1 - Rodar no banco.sql` uma vez, num node Postgres do n8n (banco weap_sdr). No fim aparecem 34 feriados cadastrados (2026 e 2027).
2. Em cada um dos 5 disparos, no node **Checa lead no banco**, troque o campo "Query" pelo conteúdo de `2 - Checa lead no banco - Query.txt`. O "Query Parameters" continua igual. Salve.

A lista tem feriados nacionais, Carnaval, Corpus Christi, as vésperas de Natal e Ano Novo, e os municipais 8/9 (Curitiba) e 10/12 (Londrina), que só valem para leads da cidade. Para incluir outro dia:

```
INSERT INTO sdr_feriados (data, nome) VALUES ('2027-07-26', 'Motivo');                       -- todos
INSERT INTO sdr_feriados (data, nome, cidade) VALUES ('2027-03-29', 'Aniversário', 'Curitiba'); -- só leads da cidade
```

## Feriado por cidade (10/12/2026)

Feriado municipal só vale para leads daquela cidade: em 10/12 (Londrina) os números de SP continuam disparando, e os leads de Londrina ficam para o dia seguinte. Rode `3 - Feriado por cidade.sql` uma vez no banco weap_sdr. Os nodes "Checa lead no banco" de todos os disparos já foram atualizados pela API do n8n (backup em `backups/n8n-2026-12-10-feriado-cidade/` nos arquivos do projeto) e passam a ler a coluna `cidade` assim que ela existir. Os nacionais (cidade vazia) continuam parando todos os números, o Clientto e os lembretes do CRM.
