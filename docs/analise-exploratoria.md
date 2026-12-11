# Análise exploratória

Esta página resume a análise exploratória (tarefa 1 do enunciado): como os alertas se
distribuem no tempo, por host e por tipo, o que muda quando o ataque começa e quais
achados viram hipóteses para as tarefas seguintes. A análise parte dos achados de
qualidade registrados em [Entendimento dos dados](entendimento-dados.md) e usa a base
**como ela chega** (`data/raw/alertas.csv`, 2.655.821 alertas), antes da preparação.

## Mapa dos notebooks

| Notebook | Etapa | Recorte | Saída principal |
|:---|:---|:---|:---|
| `00-dicionario-dados.ipynb` | entendimento | `alertas.csv` e `fases.csv` | `data/processed/dicionario.csv` e `escala.csv` |
| `01-analise-exploratoria.ipynb` | EDA | todos os alertas dos 8 cenários | figuras em `docs/imagens/eda/` e tabelas em `docs/tabelas/eda/` |
| `02-ajustes-dados.ipynb` | preparação | todos os alertas | `data/processed/alertas_tratado.parquet`, que aplica as correções sugeridas aqui |

## Desenho da EDA

O notebook 01 segue um roteiro de oito etapas. Cada etapa **percorre as listas de
variáveis de cada tipo** (temporal, nominal, ordinal, discreta e contínua), lidas do
dicionário de dados; uma variável nova entra em todas as análises só por ter um tipo
declarado.

![Roteiro da análise exploratória](imagens/eda-steps.png)

| Seção | Técnica | O que responde |
|:---|:---|:---|
| Univariada | frequências (nominais e ordinais); mínimo, máximo, dispersão, caixa, histograma, assimetria e curtose (numéricas); linha do tempo (temporais) | como cada variável se distribui? |
| Bivariada | média da numérica por categoria; tabelas de contingência; séries no tempo por categoria; Spearman entre ordinais | quais variáveis andam juntas? |
| Multivariada | análise de correspondência (`prince`) de cada par de nominais e ordinais | que categorias se agrupam? |
| Valores ausentes | contagem de preenchidos por coluna e por IDS | a ausência é aleatória ou estrutural? |
| Discrepantes | regra do IQR (1,5 × intervalo interquartil) | há valor implausível? |
| Correlação | Spearman entre numéricas e ordinais | que variáveis são redundantes? |
| Seleção de características | papel de cada coluna nas tarefas | o que entra, o que sai, o que é alvo? |

A base não traz nenhuma variável discreta ou contínua. Para cobrir os cinco tipos, o
notebook **deriva do tempo**, por alerta, as variáveis abaixo, na unidade recomendada pelo
enunciado (janela de 1 minuto por host):

| Variável | Tipo | O que mede |
|:---|:---|:---|
| `alertas_mesmo_segundo` | discreta | alertas do mesmo host no mesmo segundo |
| `alertas_janela_1min` | discreta | alertas do mesmo host na janela de 1 minuto |
| `tipos_janela_1min` | discreta | tipos de alerta (`codigo`) distintos na janela |
| `intervalo_s` | contínua | segundos desde o alerta anterior do mesmo host |
| `entropia_janela_1min` | contínua | diversidade dos tipos de alerta na janela, em bits |
| `hora_dia` | temporal | hora do dia (UTC) |
| `dia_semana` | temporal | dia da semana (0 = segunda-feira) |

### Escolhas metodológicas

- **Ordinais pela posição na escala.** Nas medidas e nas correlações, `fase`,
  `nivel_wazuh` e `severidade_suricata` viram a posição na escala de
  `data/processed/escala.csv` (0 = menor nível). A escala do Suricata é invertida na
  carga (3, 2, 1), então a posição cresce com a gravidade nas duas severidades.
- **A ordem das fases é uma convenção da *kill chain*.** Ela não é a ordem cronológica dos
  cenários; os testes de tendência com a `fase` são feitos com todas as fases e também só
  com as fases de ataque.
- **Spearman em vez de Pearson.** As numéricas são assimétricas, com cauda longa, e as
  ordinais só têm ordem.
- **Contagem por alerta e por janela.** As discretas medidas por alerta dão a cada janela
  um peso igual ao seu volume. Para ver a distribuição das contagens, o notebook também
  conta por janela, incluindo as janelas vazias.
- **Ausência calculada sobre quem tem a informação.** As severidades são descritas só
  sobre os alertas do IDS que as atribui; o vazio não vira categoria.
- **Percentual por linha nas tabelas de contingência.** A contagem bruta é dominada pela
  `enumeracao_diretorios_web`; o percentual compara categorias de tamanhos diferentes.
- **Escala log** nos gráficos de volume, porque os picos do ataque são milhares de vezes
  maiores que o ruído normal.

## Resultados por tipo de dado

### Temporal

Os alertas cobrem de 14/01/2022 a 08/02/2022. Cada cenário tem de 95,7 a 143,8 horas de
gravação, e os cenários não são simultâneos. A linha do tempo de cada cenário mostra o
padrão de toda a base: um ruído de fundo que sobe de dia e cai à noite, cortado por um pico
de centenas de milhares de alertas quando começam as fases de ataque.

![Linha do tempo dos alertas por cenário, com as janelas das fases](imagens/eda/univariada-temporal-linha-do-tempo-cenarios.png)

- **Os falsos positivos seguem um ciclo diário**: 81,9% deles ocorrem entre 6 h e 17 h
  (UTC), e só 9,3% entre 20 h e 4 h.
- **A hora do dia do volume total reflete o ataque, não a rotina**: as horas 7, 11 e 12
  concentram 34,0%, 19,3% e 19,0% de todos os alertas, e de 85,0% a 95,1% dos alertas
  nessas horas são de ataque. O mesmo vale para o dia da semana: terça-feira tem 917.492
  alertas (34,5%), porque nela caiu a enumeração de diretórios de `fox` e `harrison`;
  92,9% dos alertas de terça são de ataque, contra 0% na quarta e na quinta.
- **A ordem das fases não é fixa.** `enumeracao_diretorios_web` vem antes de
  `varredura_wordpress` em 4 dos 8 cenários (`russellmitchell`, `santos`, `wheeler`,
  `wilson`) e depois nos outros 4.
- **A exfiltração por DNS acontece cerca de um dia antes do restante do ataque.** Em 6 dos
  8 cenários, `exfiltracao_dns` e `parada_servico` começam no mesmo instante, de 17,5 a
  62,0 horas antes da `varredura_rede` (24,2 a 28,0 horas em 4 deles). Só em `harrison` e
  `russellmitchell` ela vem depois (2,2 e 10,8 horas depois do início da varredura).
- **As fases têm durações muito diferentes** (mediana em `fases.csv`): 2 s em
  `parada_servico`, cerca de 30 a 40 s em `varredura_servicos`, `escalada_privilegio`,
  `webshell`, `varredura_wordpress` e `shell_reverso`, 8,5 min em
  `enumeracao_diretorios_web`, 37,6 min em `quebra_senha` e 60 min em `exfiltracao_dns`.

![Volume de alertas por hora do dia](imagens/eda/univariada-temporal-hora_dia.png)

### Nominal

| Variável | Categorias | Mais frequente | % da mais frequente | % das 10 mais frequentes |
|:---|---:|:---|---:|---:|
| `cenario` | 8 | `wilson` | 23,88 | 100,00 |
| `ids` | 3 | `Wazuh` | 86,36 | 100,00 |
| `codigo` | 75 | `W-Acc-400` | 59,16 | 98,39 |
| `descricao` | 93 | Servidor web: código de erro 400 | 59,16 | 98,38 |
| `host` | 29 | `intranet_server` | 65,74 | 96,87 |
| `ip` | 87 | `172.26.243.167` | 16,38 | 77,89 |
| `evento` | 11 | `enumeracao_diretorios_web` | 63,59 | 100,00 |

- O **Wazuh** gera 86,36% dos alertas, o **Suricata** 11,55% e o **AMiner** 2,09%.
- Um só tipo de alerta, o erro 400 do servidor web (`W-Acc-400`), é 59,16% da base; os 10
  tipos mais comuns somam 98,39%. É a marca da enumeração de diretórios (dirb), que dispara
  milhares de requisições inválidas por minuto.
- Um só host, `intranet_server`, recebe 65,74% dos alertas.
- No `evento`, 31,57% dos alertas são `sem_rotulo`; entre os rotulados, a
  `enumeracao_diretorios_web` domina (63,59% da base).

=== "Tipo de alerta"

    ![Tipos de alerta mais frequentes](imagens/eda/univariada-nominal-codigo.png)

=== "Host"

    ![Hosts mais frequentes](imagens/eda/univariada-nominal-host.png)

### Ordinal

A **`fase`** é a ordinal mais desbalanceada da base:

| Fase | Alertas | % |
|:---|---:|---:|
| `falso_positivo` | 891.240 | 33,56 |
| `varredura_rede` | 1.579 | 0,06 |
| `varredura_servicos` | 2.354 | 0,09 |
| `enumeracao_diretorios_web` | 1.691.090 | 63,67 |
| `varredura_wordpress` | 54.931 | 2,07 |
| `webshell` | 121 | 0,00 |
| `quebra_senha` | 5.402 | 0,20 |
| `shell_reverso` | 82 | 0,00 |
| `escalada_privilegio` | 371 | 0,01 |
| `parada_servico` | 21 | 0,00 |
| `exfiltracao_dns` | 8.630 | 0,32 |

As duas severidades têm **escalas opostas** e cobrem IDS diferentes:

- **`nivel_wazuh`** (0 a 15, maior = mais grave): só aparecem os níveis 3, 4, 5, 6, 8, 10 e
  11. O nível 5 tem 60,62% dos alertas preenchidos, e a mediana é 5. Nenhum alerta passa do
  nível 11.
- **`severidade_suricata`** (1 a 3, 1 = mais grave): 69,78% dos alertas do Suricata têm
  severidade 3, 30,17% têm 2 e só 150 (0,05%) têm 1.

=== "fase"

    ![Distribuição da fase](imagens/eda/univariada-ordinal-fase-frequencia.png)

=== "nivel_wazuh"

    ![Distribuição do nível do Wazuh](imagens/eda/univariada-ordinal-nivel_wazuh-frequencia.png)

=== "severidade_suricata"

    ![Distribuição da severidade do Suricata](imagens/eda/univariada-ordinal-severidade_suricata-frequencia.png)

### Discreta

Medidas **por alerta**, as contagens refletem os picos do ataque: a mediana de
`alertas_janela_1min` é 16.227 e a média 13.313, porque a maioria dos alertas está em
poucas janelas enormes (máximo de 27.238 alertas em um minuto). `alertas_mesmo_segundo`
tem mediana 281 e máximo 887; `tipos_janela_1min` tem mediana 9 e máximo 18.

Contadas **por janela**, incluindo as janelas vazias, as contagens mostram outra coisa:

| Medida | Valor |
|:---|---:|
| Janelas de 1 minuto por host (com e sem alerta) | 677.380 |
| Janelas com pelo menos um alerta | 80.731 |
| Média de alertas por janela | 3,92 |
| Variância | 52.181,6 |
| Razão variância/média | 13.309 |
| Janelas sem alerta (observado) | 88,1% |
| Janelas sem alerta (Poisson com a mesma média) | 2,0% |

Numa Poisson, a variância é igual à média. Aqui ela é 13.309 vezes maior: as contagens são
**superdispersas** e têm **excesso de zeros**. Entre as janelas com alerta, a mediana é 8,
o percentil 99 é 100 e o máximo é 27.238.

![Janelas com 0 a 10 alertas: observado contra Poisson](imagens/eda/univariada-discreta-janelas-x-poisson.png)

### Contínua

| Variável | Média | Mediana | Desvio-padrão | Máximo | Assimetria | Curtose |
|:---|---:|---:|---:|---:|---:|---:|
| `intervalo_s` | 14,68 | 0,00 | 551,27 | 309.330 | 166,63 | 53.280,69 |
| `entropia_janela_1min` | 0,70 | 0,51 | 0,49 | 3,01 | 0,93 | 0,00 |

- **`intervalo_s`**: 92,0% dos intervalos entre alertas do mesmo host são de 0 segundo (os
  alertas chegam em rajadas). O resto é uma cauda longa, até 309.330 s (cerca de 86 horas
  sem alerta em um host). Por isso a distribuição só é legível em escala log.
- **`entropia_janela_1min`**: separa o tipo de atividade. As janelas da enumeração de
  diretórios são homogêneas (mediana de 0,51 bit, quase só `W-Acc-400`), as de falso
  positivo ficam em 1,41 bit, e as fases curtas e variadas ficam acima:
  `varredura_servicos` 1,69 e `escalada_privilegio` 2,26 bits.

=== "Intervalo entre alertas"

    ![Histograma do intervalo entre alertas](imagens/eda/univariada-continua-intervalo_s-histograma.png)

=== "Entropia por fase"

    ![Distribuição da entropia da janela por fase (caixa)](imagens/eda/bivariada-fase-x-entropia_janela_1min.png)

## Bivariada e multivariada

### IDS e cenário contra a fase

O IDS de origem já separa bem ataque e falso positivo:

| IDS | % falso positivo | Fase de ataque mais comum |
|:---|---:|:---|
| Wazuh | 25,38 | `enumeracao_diretorios_web` (72,90%) |
| Suricata | 98,04 | `exfiltracao_dns` (0,75%) |
| AMiner | 15,30 | `varredura_wordpress` (49,48%) e `enumeracao_diretorios_web` (33,00%) |

O Suricata responde por 33,7% dos falsos positivos e só 0,3% dos alertas de ataque. O
AMiner, que já detecta por anomalia, tem 84,7% dos seus alertas em fases de ataque.

![Contingência IDS × fase](imagens/eda/bivariada-ids-x-fase.png)

Por cenário, a proporção de falsos positivos vai de 10,9% (`fox`) a 92,3% (`wardbeck`).
A diferença vem do tamanho da enumeração de diretórios em cada rede (de 3,46% dos alertas
em `santos` a 86,78% em `fox`).

![Contingência cenário × fase](imagens/eda/bivariada-cenario-x-fase.png)

### Severidade contra a fase

A severidade **separa ataque de falso positivo, mas não ordena as fases**:

| Par | Recorte | n | Spearman |
|:---|:---|---:|---:|
| `nivel_wazuh` × `fase` | todas as fases | 2.600.263 | 0,326 |
| `nivel_wazuh` × `fase` | só fases de ataque | 1.717.524 | −0,083 |
| `severidade_suricata` × `fase` | todas as fases | 306.635 | −0,032 |
| `severidade_suricata` × `fase` | só fases de ataque | 6.018 | −0,327 |

- Os níveis 5 e 10 do Wazuh são quase só enumeração de diretórios (98,22% e 91,30%); os
  níveis 3, 6 e 11 são quase só falso positivo (97,77%, 97,17% e 98,74%). O nível mais alto
  da base (11) é ruído normal.
- A mediana do `nivel_wazuh` é 3 em `escalada_privilegio`, `shell_reverso`, `webshell` e
  `exfiltracao_dns`, as fases mais perigosas, e 5 na enumeração e nas varreduras.
- No Suricata, os 150 alertas de severidade 1 (a mais grave) são 92,0% da
  `varredura_servicos` (138 alertas de "Possível User-Agent do Nmap observado"); os outros 12 são
  falsos positivos de STUN.

![Contingência nível do Wazuh × fase](imagens/eda/bivariada-nivel_wazuh-x-fase.png)

### Correlação

![Correlação de Spearman entre as variáveis numéricas](imagens/eda/correlacao.png)

| Par | Spearman |
|:---|---:|
| `alertas_mesmo_segundo` × `alertas_janela_1min` | 0,877 |
| `tipos_janela_1min` × `fase` | 0,844 |
| `alertas_mesmo_segundo` × `fase` | 0,796 |
| `alertas_mesmo_segundo` × `tipos_janela_1min` | 0,751 |
| `alertas_janela_1min` × `fase` | 0,751 |
| `entropia_janela_1min` × `severidade_suricata` | −0,708 |

- `alertas_mesmo_segundo` e `alertas_janela_1min` medem quase a mesma coisa (0,877): basta
  uma das duas.
- A posição da `fase` sobe com o volume e a variedade da janela, mas isso reflete sobretudo
  a separação entre `falso_positivo` (posição 0) e a enumeração de diretórios (posição 3),
  que reúne a maior parte dos alertas.
- `entropia_janela_1min` quase não se correlaciona com as contagens (de −0,215 a −0,002):
  traz informação própria.

### Análise de correspondência

A análise de correspondência foi feita para os 42 pares de nominais e ordinais. Em 29
deles, as duas primeiras dimensões explicam mais de 80% da inércia; 14 desses são
triviais: pares com `ids` ou `severidade_suricata`, que têm só 3 níveis e, por isso, no
máximo 2 dimensões (a inércia em 2 dimensões é sempre 100%). Fora os
triviais, o mais forte é `cenario` × `nivel_wazuh` (99,95%).

No par `codigo` × `fase` (81,89% da inércia), cada tipo de alerta foi ligado à fase mais
próxima no plano. Só 2 dos 75 tipos ficam no grupo do falso positivo (`W-Sys-Dov` e
`S-Flw-Apt`), e os demais se dividem entre as 10 fases de ataque. O agrupamento é uma
aproximação pela distância no plano, não uma regra; mas mostra que **o tipo de alerta
carrega a fase**.

![Tipos de alerta agrupados por fase na análise de correspondência](imagens/eda/multivariada-ca-codigo-x-fase.png)

### Valores discrepantes

| Variável | Atípico acima de | Maior valor | Atípicos | % |
|:---|---:|---:|---:|---:|
| `intervalo_s` | 0 | 309.330 | 211.425 | 7,96 |
| `entropia_janela_1min` | 1,76 | 3,01 | 59.331 | 2,23 |
| `tipos_janela_1min` | 16,5 | 18 | 5.179 | 0,20 |

Nenhum valor é implausível. No `intervalo_s`, o primeiro e o terceiro quartis são 0, então
a regra do IQR marca como atípico qualquer intervalo maior que zero; os "atípicos" são as
pausas reais entre rajadas. Os valores extremos são legítimos e ficam na base.

### Seleção de características

| Variável | Papel | Motivo |
|:---|:---|:---|
| `cenario` | divisão | define treino (6) e teste (2); nunca embaralhar alertas do mesmo cenário |
| `tempo` | derivar | base das janelas, dos intervalos e da hora do dia |
| `ids`, `codigo` | entrada | perfis bem diferentes entre ataque e falso positivo |
| `nivel_wazuh`, `severidade_suricata` | entrada | separadas, com a ausência estrutural mantida |
| `host` | derivar | trocar pelo `tipo_host`, que existe em todos os cenários |
| `descricao`, `ip` | excluir | redundante com `codigo`; muda de cenário para cenário |
| `fase` | alvo | 11 classes ou binário ataque × falso positivo |
| `evento` | alvo auxiliar | corrige a `fase`; nunca entra como variável de entrada |
| `alertas_janela_1min`, `tipos_janela_1min`, `entropia_janela_1min`, `intervalo_s`, `hora_dia` | entrada | volume, variedade, ritmo e ciclo diário da janela |
| `alertas_mesmo_segundo` | avaliar | correlação de 0,877 com `alertas_janela_1min` |
| `dia_semana` | avaliar | cada cenário cobre de 4 a 6 dias: pouco para aprender um padrão semanal |

A tabela completa está em `docs/tabelas/eda/selecao-caracteristicas.csv`.

## Achados e hipóteses para as tarefas

| # | Achado | Hipótese ou decisão | Tarefa |
|:-:|:---|:---|:---|
| 1 | `enumeracao_diretorios_web` tem 63,7% dos alertas; `parada_servico` tem 21, `shell_reverso` 82 e `webshell` 121 | acurácia não serve: usar F1 macro e recall por fase; considerar pesos de classe ou agrupar as fases raras | 2 |
| 2 | 66,4% dos alertas são de ataque, mas só 2,2% das janelas com alerta (1.777 de 80.731) têm algum alerta de ataque | a unidade (alerta ou janela) inverte o desbalanceamento; na janela, ataque é o evento raro | 2, 5 |
| 3 | o Suricata é 33,7% dos falsos positivos e 0,3% dos alertas de ataque; o AMiner tem 84,7% de alertas de ataque | contagens por IDS e por tipo na janela devem separar bem ataque de falso positivo | 2, 5 |
| 4 | `nivel_wazuh` e `severidade_suricata` têm escalas opostas; o Suricata tem sempre `nivel_wazuh` = 3; Spearman fase × nível = 0,33 (todas) e −0,08 (só ataque) | nunca somar as escalas; usar "maior nível do Wazuh" e "severidade mais grave do Suricata" como entradas separadas; um limiar de severidade sozinho não acompanha o avanço do ataque | 2, 6 |
| 5 | contagens por janela superdispersas (variância/média = 13.309) e com 88,1% de janelas vazias, contra 2,0% numa Poisson | para prever volume, usar binomial negativa ou modelos com excesso de zeros; comparar com o baseline "repetir a última janela" | 3 |
| 6 | a exfiltração por DNS começa de 17,5 a 62,0 h antes da varredura em 6 cenários; dirb e wpscan trocam de ordem; durações vão de 2 s a 60 min | "tempo até a próxima fase" não pode supor uma sequência fixa; tratar a exfiltração como um episódio separado | 3, 6 |
| 7 | falsos positivos seguem um ciclo diário (81,9% entre 6 h e 17 h UTC) | `hora_dia` (em forma cíclica) ajuda a prever o volume normal e a definir o "normal" da rede | 3, 5 |
| 8 | a entropia separa os tipos de atividade (0,51 bit na enumeração, 1,41 no falso positivo, 2,26 na escalada) e quase não se correlaciona com as contagens | entropia e número de tipos na janela são boas variáveis para agrupar e para detectar o que destoa | 4, 5 |
| 9 | volumes por janela vão de 1 a 27.238 alertas, com assimetria forte | aplicar log às contagens antes de agrupar ou de medir distâncias, senão a enumeração domina tudo | 4, 5 |
| 10 | 85,6% das linhas são cópias exatas e 92,0% dos intervalos são 0 | agregar com uma coluna de contagem (feito no notebook 02) | todas |
| 11 | 72.212 alertas de `exfiltracao_dns` estão rotulados como `falso_positivo` | corrigir a `fase` com o `evento` (feito no notebook 02) | 2, 5 |
| 12 | 20 dos 29 hosts não aparecem em todos os cenários | usar o tipo do host, não o nome | 2, 4, 5 |

## Reprodução

```bash
# gera a base, se ainda não existir
uv run python -m src.data.download

# abre o JupyterLab; execute 00-dicionario-dados e depois 01-analise-exploratoria
uv run invoke lab
```

Os notebooks são versionados **sem saídas** (o `nbstripout` as remove no pre-commit). Por
isso todo resultado relevante é gravado em disco: as figuras em `docs/imagens/eda/` e as
tabelas em `docs/tabelas/eda/`. As duas pastas não são versionadas; para recriá-las,
execute o notebook 01 inteiro. A opção `MOSTRAR_FIGURAS = False` no início do notebook
grava as mais de 200 figuras sem exibi-las.

## Dados por trás de cada gráfico

Cada figura é gravada junto com a tabela que a originou, pela função `salvar(fig, nome,
tabela)` do notebook 01: a figura vai para `docs/imagens/eda/<nome>.png` e a tabela para
`docs/tabelas/eda/<nome>.csv`, com o mesmo nome. Tabelas sem figura (resumos, medidas,
insights) são gravadas por `gravar_csv(tabela, nome)`. Assim, nenhuma figura existe sem a
tabela que a produziu.

Os CSV seguem o padrão brasileiro: separador `;`, vírgula decimal e codificação UTF-8. Os
eixos das figuras também usam ponto no milhar e vírgula no decimal.
