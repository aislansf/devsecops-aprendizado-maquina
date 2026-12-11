# Entendimento dos dados

Esta página responde a três perguntas sobre o conjunto de dados: **o que existe**, **em que
qualidade** e **o que isso impede ou permite** dentro dos objetivos do projeto. O que foi
feito a respeito de cada achado está em [Preparação dos dados](preparacao.md).

## Dados iniciais

Os dados analisados aqui são os dois arquivos de `data/raw/` gerados por
`src/data/download.py` (ver [Fonte dos dados](fonte-dados.md)): `alertas.csv`, com
2.655.821 alertas e 11 colunas, e `fases.csv`, com 79 janelas de fase e 4 colunas.

A apuração está em dois notebooks:

- `notebooks/00-dicionario-dados.ipynb`: tipo, menor e maior valor, cardinalidade e
  percentual de ausentes de cada coluna (`data/processed/dicionario.csv`) e as escalas das
  colunas ordinais (`data/processed/escala.csv`);
- `notebooks/01-analise-exploratoria.ipynb`, seções "Análises iniciais" e "Valores
  ausentes": volume por cenário, tipos de dados, ausentes e linhas duplicadas. As tabelas
  ficam em `docs/tabelas/eda/`.

Os 8 cenários têm volumes muito diferentes:

| Cenário | Alertas | Início (UTC) | Fim (UTC) | Duração (h) | Hosts | % falso positivo | Divisão |
|:---|---:|:---|:---|---:|---:|---:|:---|
| `wilson` | 634.246 | 03/02/2022 | 08/02/2022 | 143,8 | 11 | 30,6 | teste |
| `wheeler` | 616.161 | 26/01/2022 | 30/01/2022 | 119,9 | 13 | 29,8 | treino |
| `harrison` | 593.948 | 04/02/2022 | 08/02/2022 | 120,0 | 11 | 27,4 | teste |
| `fox` | 473.104 | 15/01/2022 | 19/01/2022 | 119,9 | 13 | 10,9 | treino |
| `santos` | 130.779 | 14/01/2022 | 17/01/2022 | 95,9 | 11 | 90,1 | treino |
| `wardbeck` | 91.257 | 19/01/2022 | 23/01/2022 | 120,0 | 12 | 92,3 | treino |
| `shaw` | 70.782 | 25/01/2022 | 30/01/2022 | 143,5 | 12 | 90,2 | treino |
| `russellmitchell` | 45.544 | 21/01/2022 | 24/01/2022 | 95,7 | 11 | 73,6 | treino |

![Alertas por cenário e percentual de falsos positivos](imagens/eda/inicial-alertas-por-cenario.png)

Quatro cenários (`wilson`, `wheeler`, `harrison`, `fox`) somam 87,3% dos alertas e têm
poucos falsos positivos, porque neles a enumeração de diretórios web gerou centenas de
milhares de alertas. Nos outros quatro, os falsos positivos são de 73,6% a 92,3%. Os dois
cenários de teste estão no primeiro grupo e somam 1.228.194 alertas (46,2% da base).

## Descrição dos dados

### Grão

Cada linha de `alertas.csv` é **um alerta emitido por um IDS para um host, em um segundo**
(`cenario` + `tempo` + `host` + `codigo`). Não há chave única: o mesmo alerta aparece
repetido muitas vezes no mesmo segundo (ver [Duplicados](#linhas-duplicadas)).

A tabela é **achatada**: embute quatro dimensões (rede, máquina, tipo de alerta e rótulo do
ataque). `fases.csv` é uma tabela de apoio, com uma linha por cenário e fase.

Para as tarefas, a unidade de trabalho recomendada pelo enunciado é a **janela de 1 minuto
por host**. A base tem 80.731 janelas com pelo menos um alerta e 677.380 janelas no total,
contando as vazias entre o primeiro e o último minuto de cada cenário.

### Grupos de colunas

| Dimensão | Colunas | Tipo de dado |
|:---|:---|:---|
| Rede | `cenario` | nominal (8 valores) |
| Tempo | `tempo` | temporal (epoch, resolução de 1 s) |
| Máquina | `host`, `ip` | nominal (29 e 87 valores) |
| Tipo de alerta | `ids`, `codigo`, `descricao` | nominal (3, 75 e 93 valores) |
| Severidade | `nivel_wazuh`, `severidade_suricata` | ordinal (0 a 15 e 1 a 3, em sentidos opostos) |
| Rótulo do ataque | `fase`, `evento` | ordinal (11 classes) e nominal (11 valores) |
| Fases (`fases.csv`) | `cenario`, `fase`, `inicio`, `fim` | nominal, ordinal e temporal |

A base não traz nenhuma coluna **discreta** ou **contínua**. Elas são derivadas do tempo
na análise exploratória e na preparação: contagem de alertas por janela, tipos distintos
na janela, intervalo entre alertas do mesmo host e entropia dos tipos na janela.

A ordem da `fase` segue a cadeia do ataque (*kill chain*), do `falso_positivo` à
`exfiltracao_dns`. É uma **convenção**, não a ordem cronológica: ela varia entre os
cenários (ver [Achados](#achados-que-mudam-a-analise)).

### Cobertura frente às tarefas

O enunciado define as tarefas sobre a mesma base. A situação de cada uma frente aos dados:

| Tarefa | Situação |
|:---|:---|
| 1. Análise exploratória | **atendida**: os cinco tipos de dados existem ou podem ser derivados do `tempo` |
| 2. Classificação (fase ou ataque × falso positivo) | **atendida**, com ressalva: há fases com pouquíssimos alertas (`parada_servico` 21, `shell_reverso` 82, `webshell` 121) e `wheeler` não tem `quebra_senha` |
| 3. Predição (volume e tempo até a próxima fase) | **atendida** para o volume (contagens por janela); **parcial** para o tempo até a próxima fase, que só tem 79 janelas de fase em 8 cenários |
| 4. Agrupamento | **atendida**: basta retirar `fase` e `evento`; os rótulos ficam para medir o ARI depois |
| 5. Detecção de anomalias | **atendida**: as janelas só com falsos positivos servem de "normal"; o AMiner (55.558 alertas) é o baseline |
| 6. Aprendizado por reforço | **parcial**: a base não tem ações nem recompensas; o ambiente é construído pela equipe |

Os critérios de aceite de cada objetivo estão em [Critérios de sucesso](criterios-sucesso.md).

## Qualidade dos dados

### Tipos de dados

Todas as colunas chegam com o tipo certo: `tempo`, `inicio` e `fim` são inteiros (epoch);
`nivel_wazuh` e `severidade_suricata` são lidas como inteiros que aceitam vazio (`Int64`);
as demais são texto. Não há valor fora do domínio: o notebook 00 confere que todo valor das
colunas ordinais está na escala declarada.

### Valores ausentes

![Quantidade de valores preenchidos por variável](imagens/eda/valores-ausentes.png)

| Coluna | Preenchidos | % ausente | Motivo |
|:---|---:|---:|:---|
| `nivel_wazuh` | 2.600.263 | 2,09 | estrutural: o AMiner não atribui nível (os 55.558 vazios são exatamente os alertas do AMiner) |
| `severidade_suricata` | 306.635 | 88,45 | estrutural: só o Suricata atribui severidade |
| `intervalo_s` (derivada) | 2.655.727 | 0,00 | o primeiro alerta de cada host em cada cenário não tem anterior (94 casos) |
| demais colunas | 2.655.821 | 0,00 | — |

A ausência **não é aleatória**: depende só do IDS. Por isso as duas severidades não são
imputadas nem descartadas; a distribuição de cada uma é calculada sobre os alertas do IDS
que a atribui.

### Valores sentinela

| Sentinela | Onde | Significado |
|:---|:---|:---|
| `sem_rotulo` | `evento` | o alerta não foi ligado a nenhuma ação do atacante. São 838.571 alertas (31,6%). Não é ausência de dado: é a categoria legítima de quem não tem evento, e fica como está |
| `falso_positivo` | `fase` | o alerta caiu fora de todas as janelas de fase; é uma das 11 classes do alvo |
| vazio | `nivel_wazuh`, `severidade_suricata` | a severidade não se aplica ao IDS (ver acima) |

### Linhas duplicadas

**2.274.363 linhas (85,6%) são cópias exatas de outra**: mesmo segundo, host, tipo de
alerta e rótulos. Os IDS disparam em rajadas: 92,0% dos intervalos entre alertas
consecutivos do mesmo host são de 0 segundo. As cópias não são erro de carga (cada uma é um
alerta que o SOC recebeu), então não podem ser descartadas sem perder o volume. Agrupadas
com uma coluna de contagem, viram 381.458 linhas (`data/processed/alertas_tratado.parquet`).

### Achados que mudam a análise

1. **A severidade é fixa por tipo de alerta.** `nivel_wazuh` e `severidade_suricata` vêm de
   uma tabela por descrição; não variam de um alerta para outro do mesmo tipo. Elas resumem
   o `codigo`, sem informação nova. Além disso, **todo alerta do Suricata tem
   `nivel_wazuh` = 3**, então o nível do Wazuh não diz nada sobre a gravidade do Suricata.
   → As duas escalas entram separadas e nunca são somadas ou comparadas.
2. **`fase` e `evento` discordam.** 72.212 alertas têm `evento = exfiltracao_dns` e
   `fase = falso_positivo`. Todos são **anteriores** ao início da janela de exfiltração
   registrada em `fases.csv` (mediana de 41,8 horas antes; quase todos em `harrison`, com
   46.482, e `santos`, com 25.709). No sentido oposto, 19.543 alertas dentro de janelas de ataque não têm evento
   (ruído normal que caiu na janela). → A fase desses 72.212 alertas é corrigida para
   `exfiltracao_dns` na preparação.
3. **`codigo` e `descricao` são quase a mesma coisa.** São 75 códigos e 93 descrições: 65
   códigos têm uma única descrição e 10 agrupam de 2 a 6 descrições parecidas. → Usa-se o
   `codigo`; a `descricao` fica só para leitura.
4. **Hosts não se repetem entre cenários.** Só 9 dos 29 hosts (os servidores, como
   `intranet_server`, `webserver`, `mail`, `vpn`) existem nos 8 cenários. Os outros 20 são
   caixas de e-mail de usuários (`<nome>_mail`): 19 aparecem em um só cenário e
   `smith_mail` em 3. → O nome do host não generaliza do treino para o teste; a preparação
   deriva o `tipo_host`.
5. **O IP muda de cenário para cenário.** São 87 IPs para 29 hosts; um mesmo host chega a
   ter 8 IPs, um em cada cenário (dentro de um cenário, cada host tem um único IP). → `ip` fica fora das entradas dos modelos.
6. **Os cenários de teste são do grupo grande.** `wilson` e `harrison` têm 30,6% e 27,4% de
   falsos positivos, perto de `wheeler` e `fox`, e longe dos quatro cenários pequenos do
   treino. → As métricas de teste vão pesar mais a enumeração de diretórios web.

## Dimensões-chave

### Rótulo do ataque: `fase` × `evento`

A base traz dois rótulos, com origem e precisão diferentes. As tarefas supervisionadas
usam a `fase`, e o `evento` serve para conferi-la.

| Rótulo | De onde vem | Cobertura | Uso |
|:---|:---|:---|:---|
| `fase` (`time_label`) | todo alerta que cai dentro da janela de uma fase em `fases.csv` recebe essa fase; fora delas, `falso_positivo` | 100% dos alertas; 66,4% são de ataque (1.764.581) | alvo da classificação (11 classes ou binário) |
| `evento` (`event_label`) | ligação do alerta a uma ação registrada do atacante | 98,9% dos alertas de ataque têm evento; entre os falsos positivos, só os 72.212 de exfiltração | alvo auxiliar: corrige a `fase`, nunca entra como variável de entrada |

| Valor derivado | Descrição | Regra de derivação |
|:---|:---|:---|
| `ataque` | o alerta pertence a alguma fase do ataque | `fase != "falso_positivo"` |
| `fase` corrigida | exfiltração antes da janela registrada | `evento == "exfiltracao_dns"` e `fase == "falso_positivo"` → `exfiltracao_dns` |

### Severidade: duas escalas opostas

| Coluna | IDS | Escala | Valores presentes |
|:---|:---|:---|:---|
| `nivel_wazuh` | Wazuh e Suricata | 0 a 15, **maior = mais grave** | 3, 4, 5, 6, 8, 10 e 11 (o Suricata é sempre 3) |
| `severidade_suricata` | só Suricata | 1 a 3, **1 = mais grave** | 1, 2 e 3 |

O notebook 00 grava as escalas em `data/processed/escala.csv` já no sentido "do menor para
o maior nível de gravidade" (para o Suricata: 3, 2, 1). Assim, nas análises, a posição na
escala cresce com a gravidade nas duas colunas.

## Limitações

- **Severidade sem informação própria.** Como é fixa por tipo de alerta, não distingue dois
  alertas do mesmo tipo. Afeta as tarefas 2 e 6 (a regra "isolar quando a severidade passar
  de um limiar" depende só do tipo do alerta).
- **Campos do JSON não usados.** `rule.firedtimes`, `LogLinesCount`, `rule.groups` e
  `rule.mitre` só existem no `ait_ads.zip` e ficaram de fora. As contagens discretas são
  reconstruídas a partir do CSV.
- **Rótulo aproximado.** A `fase` marca tudo o que caiu na janela da fase, inclusive ruído
  normal. Afeta a avaliação das tarefas 2, 4 e 5.
- **Poucos ataques.** São 8 cenários e uma só execução do ataque em cada um. O teste tem 2
  cenários; uma fase rara (como `parada_servico`) aparece em poucos minutos de teste.
- **Ataque gravado sem defesa.** No reforço (tarefa 6), isolar um host "apaga" os alertas
  seguintes, mas não simula como o atacante reagiria.
- **Rede simulada.** Os falsos positivos vêm de usuários simulados; o padrão diário e a
  proporção de falsos positivos de uma rede real podem ser outros.
