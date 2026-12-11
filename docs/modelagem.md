# Modelagem dos dados

Esta página descreve **o desenho dos experimentos de modelagem**: que pergunta cada modelo
responde, sobre que unidade ele opera, quais variáveis entram, que algoritmos foram comparados,
como foram validados e qual venceu.

Cinco tarefas do enunciado exigem modelo: as quatro de aprendizado supervisionado e não
supervisionado (2 a 5) e a de aprendizado por reforço (6).

## Problema

| Tarefa | Pergunta do SOC | Tipo | Notebook | Código |
|:---|:---|:---|:---|:---|
| 2 · Classificação | esta janela é falso positivo ou de qual fase do ataque? | supervisionada, 11 classes | `04-1-modelagem-classificacao.ipynb` | `src/model/classificacao.py` |
| 3 · Predição | quantos alertas este host vai gerar nos próximos 10 minutos? | regressão (contagem) | `04-2-modelagem-regressao.ipynb` | `src/model/regressao.py`, `src/data/blocos.py` |
| 4 · Agrupamento | sem rótulos, quais janelas têm o mesmo comportamento? | não supervisionada | `04-3-modelagem-clusterizacao.ipynb` | `src/model/agrupamento.py` |
| 5 · Anomalias | o que destoa do normal da rede antes de alguém rotular? | não supervisionada (treina só com o normal) | `04-4-modelagem-deteccao-anomalia.ipynb` | `src/model/anomalia.py` |
| 6 · Reforço | em cada janela, observar, investigar ou isolar o host? | aprendizado por reforço (ambiente construído sobre a base) | `04-5-modelagem-reforco.ipynb` | `src/model/reforco.py` |

O código comum (leitura da base preparada, divisão por cenário, treino em amostra para modelos
caros) está em `src/model/base.py`.

### Vencedores

| Tarefa | Vencedor | Métrica principal no teste | Referência no teste |
|:---|:---|:---|:---|
| 2 · Classificação | floresta aleatória (`RandomForestClassifier`) | F1 macro **0,382** | sempre "falso positivo": 0,068 |
| 3 · Predição | XGBoost com alvo em `log1p` | MAE **42,5** alertas por bloco | ingênuo: 54,8 (ganho de 22,5%) |
| 4 · Agrupamento | K-means com k = 8 nas 84 colunas de comportamento | silhueta **0,696**; ARI com a fase **0,422** | — |
| 5 · Anomalias | autoencoder (64-16-64), limiar no percentil 99 | AP (PR-AUC) **0,861** | AMiner: 0,409; acaso: 0,407 |
| 6 · Reforço | bandit contextual (Q-learning tabular com γ = 0), escolhido pela validação | retorno médio **−24,2** | classificador virado política: +15; regra do nível do Wazuh: −10; nunca agir: −40 |

Na tarefa 6, o agente vencedor da validação **perde para as duas bases de comparação** do
enunciado no teste. A seção da tarefa explica por quê.

## Unidade de análise

Um registro por **janela de 1 minuto de um host** em um cenário
(`data/processed/janelas_1min_host_preparado.parquet`, 80.731 janelas), nas tarefas 2, 4 e 5.
É a unidade recomendada pelo enunciado. Um alerta isolado diz pouco: o mesmo erro 400 do Apache
aparece no uso normal e na varredura `dirb`. O que separa os dois é o contexto do minuto
(quantos alertas, de que tipos, em que ritmo e com que severidade). Trabalhar por alerta faria
as rajadas de milhares de alertas iguais dominarem tudo.

A tarefa 3 usa outra unidade: **um bloco de 10 minutos de um host, em grade completa**
(`data/processed/blocos_10min_host.parquet`, 67.684 blocos com alvo). Para prever o próximo
bloco, os minutos sem alerta também contam ("nenhum alerta" é a resposta mais comum), e as
janelas de 1 minuto só existem quando há alerta.

A construção das duas tabelas está em [Preparação dos dados](preparacao.md).

## Variáveis

| Grupo | Variáveis (janelas de 1 min) | Usada em |
|:---|:---|:---|
| Volume | `n_alertas`, `alertas_wazuh`, `alertas_suricata`, `alertas_aminer` | 2, 4, 5 |
| Composição | 75 colunas `alertas_<codigo>`, `tipos_alerta` | 2, 4, 5 |
| Diversidade e ritmo | `entropia_tipos`, `intervalo_medio_s` | 2, 4, 5 |
| Severidade | `nivel_wazuh_max`, `severidade_suricata_mais_grave` (codificadas: maior = mais grave) | 2, 4, 5 |
| Perfil | `hora_seno`, `hora_cosseno`, 10 colunas `tipo_host_*` | 2, 5 (no agrupamento só descreve os grupos) |
| Rótulos | `fase`, `ataque`, `frac_ataque`, `ataque_evento` | alvo da 2; só avaliação nas 4 e 5 |

São 96 atributos escalonados. O agrupamento usa só as **84 colunas de comportamento**: com o
perfil, os grupos repetiam o tipo de host (ARI de 0,846 com o tipo de host, segundo o notebook
04-3) em vez do que aconteceu no minuto.

Na tarefa 3, as 18 colunas de entrada são o histórico do host até o fim do bloco: `n_alertas`,
`minutos_com_alerta`, `alertas_ultimo_minuto`, contagens por IDS, `tipos_alerta`, as
defasagens `n_alertas_lag1` a `lag5`, `soma_ultima_hora`, `media_ultima_hora`,
`blocos_desde_alerta`, `nivel_wazuh_max`, `hora` e `tipo_host`. O alvo é `alvo_n_alertas`, os
alertas do bloco seguinte. Fase e ataque nunca são atributos: em produção, ninguém sabe a fase
na hora de prever.

Em nenhuma tarefa o `host` entra como atributo: 20 dos 29 hosts existem em um cenário só. O
que generaliza entre cenários é o `tipo_host`.

### Pré-processamento

As janelas chegam escalonadas do notebook 03 (`models/preprocessador_janelas.joblib`, ajustado
só no treino): `log1p` + `MinMaxScaler` nas contagens, mediana do treino nos 26 vazios do
intervalo, severidades pela posição na escala, hora em seno e cosseno e `tipo_host` em
*one-hot*. O detalhe e o motivo de cada passo estão em
[Preparação dos dados](preparacao.md#transformacoes-para-a-modelagem).

Na tarefa 3, o pré-processamento faz parte do pipeline do modelo: `log1p` + `StandardScaler`
nas contagens, `StandardScaler` no `nivel_wazuh_max`, seno e cosseno da hora e *one-hot* do
`tipo_host`. O alvo também é aprendido em `log1p` (`TransformedTargetRegressor`) e devolvido
com `expm1`.

Nenhuma tarefa corta valores extremos. O desbalanceamento da classificação é tratado com peso
por classe (`class_weight`), não com reamostragem.

## Desenho do experimento

Todas as tarefas usam a mesma divisão (`data/processed/split_cenarios.json`): **6 cenários de
treino** (`santos`, `fox`, `wardbeck`, `russellmitchell`, `shaw`, `wheeler`) e **2 de teste**
(`wilson`, `harrison`, os de gravação mais recente). O teste só é usado uma vez, com o
vencedor já escolhido.

```mermaid
flowchart LR
    A["6 cenários de treino"] --> B["seleção: deixe um cenário de fora<br/>(LeaveOneGroupOut, 6 rodadas)"]
    B --> C["busca em grade<br/>(GridSearchCV)"]
    C --> D["vencedor retreinado<br/>nos 6 cenários"]
    D --> E["2 cenários de teste<br/>(vistos uma vez)"]
    E --> F["models/*.joblib<br/>models/metricas_*.json"]
```

A validação **deixa um cenário inteiro de fora** em cada rodada (`LeaveOneGroupOut` com o
cenário como grupo). Assim, a nota mede o erro num ataque que o modelo nunca viu. O notebook
04-1 mostra o tamanho do engano da divisão aleatória: a mesma árvore de decisão tem F1 macro de
0,341 ± 0,051 com `StratifiedKFold` embaralhado e de 0,236 ± 0,069 deixando um cenário de fora.

| Tarefa | Validação | Critério de escolha |
|:---|:---|:---|
| 2 | `GridSearchCV` com `LeaveOneGroupOut` (6 rodadas) | maior F1 macro médio |
| 3 | aninhada: `cross_validate` com `LeaveOneGroupOut` por fora e, dentro de cada rodada, `GridSearchCV` com `LeaveOneGroupOut` nos 5 cenários restantes | menor MAE médio |
| 4 | k pela silhueta nas 47.646 janelas de treino; algoritmos comparados numa amostra estratificada do treino com `GridSearchCV` dentro de `cross_validate` em subamostras de 80% | vitórias nas medidas de forma, com limites de ruído e de tamanho do maior grupo |
| 5 | `GridSearchCV(refit=False)` com `NormaisPorCenario`: treina só com as janelas normais de 5 cenários e avalia o 6º inteiro | maior Average Precision média (ROC-AUC desempata) |

Na tarefa 2, as mesmas 6 rodadas escolhem os hiperparâmetros e dão a nota, então a nota de
validação sai um pouco otimista; o teste confirma. Na tarefa 3, a validação é aninhada: a nota
de fora nunca viu a escolha dos hiperparâmetros.

## Métricas

| Métrica | Tarefa | Leitura |
|:---|:---|:---|
| F1 macro | 2 | maior é melhor; média simples do F1 das 11 classes, então uma fase com 8 janelas pesa o mesmo que o falso positivo |
| Recall por fase | 2 | maior é melhor; das janelas da fase, quantas o modelo achou |
| Acurácia balanceada | 2 | maior é melhor; média simples do recall das classes |
| MAE | 3 | menor é melhor; quantos alertas o modelo erra, em média, por bloco |
| RMSE | 3 | menor é melhor; pune muito os erros grandes (as rajadas) |
| Ganho sobre o ingênuo | 3 | maior é melhor; 1 − MAE do modelo / MAE do ingênuo (que repete o bloco atual) |
| Silhueta | 4 | maior é melhor (−1 a 1); quão separados estão os grupos |
| ARI e AMI com a fase | 4 | maior é melhor (0 = acaso, 1 = idêntico); só para avaliar, nunca para escolher |
| Average Precision (PR-AUC) | 5 | maior é melhor; valoriza o topo da fila de revisão; o acaso vale a fração de ataques |
| ROC-AUC | 5 | maior é melhor; 0,5 = acaso |

!!! warning "Ressalva de métrica"
    Acurácia e F1 ponderado enganam aqui. No teste, 59,3% das janelas são falso positivo: um
    "modelo" que só responde `falso_positivo` tem acurácia de 0,593, mas F1 macro de 0,068 e
    acurácia balanceada de 0,091 (notebook 04-1). O vencedor da classificação tem acurácia de
    0,938 e F1 ponderado de 0,942 porque acerta as duas classes grandes; o F1 macro (0,382)
    conta a história real.

    Na tarefa 5, o "acaso" da Average Precision muda de cenário para cenário (de 0,9% de
    ataque no `wheeler` a 55,9% no `santos`), por isso os detectores são comparados no mesmo
    cenário. Na tarefa 4, ARI contra a `fase` tem teto bem abaixo de 1, porque a fase é
    aproximada: marca tudo o que caiu na janela de tempo, inclusive o ruído normal.

## Tarefa 2 · Classificação da fase

**Alvo:** `fase` (11 classes). **Entradas:** os 96 atributos. **Treino:** 47.646 janelas;
**teste:** 33.085.

### Algoritmos comparados

A execução gravada em `models/metricas_classificacao.json` comparou seis classificadores. Os
que aceitam peso por classe usaram `class_weight="balanced"` (ou `balanced_subsample` na
floresta), para as fases raras não sumirem atrás do falso positivo.

| Modelo | F1 macro na validação (média ± desvio) |
|:---|:-:|
| **floresta aleatória** | **0,344 ± 0,083** |
| MLP | 0,320 ± 0,091 |
| Naive Bayes (`ComplementNB`) | 0,301 ± 0,077 |
| árvore de decisão | 0,298 ± 0,112 |
| *boosting* (HistGB) | 0,242 ± 0,073 |
| regressão logística | 0,112 ± 0,043 |

![Comparação dos classificadores por cenário de validação](imagens/modelagem/classificacao/comparacao_modelos.png)

!!! note "Notebook ampliado depois da execução gravada"
    A versão atual do notebook 04-1 traz uma grade com 15 classificadores (inclui Perceptron,
    LDA, QDA, KNN, SVM, Extra Trees, AdaBoost, XGBoost, LightGBM e CatBoost) e está com
    `RAPIDO = True`. Os números desta página, a figura acima e o modelo em `models/` são da
    execução completa anterior, com os seis modelos da tabela.

### Vencedor

`RandomForestClassifier` com 150 árvores, `class_weight="balanced_subsample"`,
`min_samples_leaf=5` e `max_features="sqrt"` (grade: `min_samples_leaf` em {1, 5} e
`max_features` em {`sqrt`, 0,3}), retreinado nos 6 cenários de treino.

| Métrica no teste | Valor |
|:---|:-:|
| F1 macro | 0,382 |
| acurácia balanceada | 0,379 |
| F1 ponderado | 0,942 |
| acurácia (só para comparar) | 0,938 |
| F1 macro no `harrison` | 0,391 |
| F1 macro no `wilson` | 0,298 |

O F1 macro do teste (0,382) cai dentro da faixa da validação (0,344 ± 0,083).

| Fase | Janelas no teste | Recall |
|:---|--:|--:|
| `falso_positivo` | 19.621 | 0,964 |
| `varredura_rede` | 41 | 0,000 |
| `varredura_servicos` | 55 | 0,218 |
| `enumeracao_diretorios_web` | 186 | 0,258 |
| `varredura_wordpress` | 11 | 0,273 |
| `webshell` | 5 | 0,200 |
| `quebra_senha` | 239 | 0,025 |
| `shell_reverso` | 5 | 0,000 |
| `escalada_privilegio` | 10 | 0,300 |
| `parada_servico` | 2 | 1,000 |
| `exfiltracao_dns` | 12.910 | 0,935 |

Nas fases com 2 a 11 janelas, um único acerto muda o recall em dezenas de pontos: essas notas
são instáveis.

![Matriz de confusão no teste](imagens/modelagem/classificacao/matriz_confusao.png)

**A pergunta binária.** Com o mesmo modelo, 1 − P(`falso_positivo`) ordena as janelas numa fila
de revisão. No teste, a classe ataque tem precisão de 0,945, recall de 0,917 e F1 de 0,931, e a
fila inteira tem AP de 0,968, contra 0,407 do acaso. O difícil não é separar ataque de ruído, e
sim dizer **qual** fase.

![Curva precisão-recall da pergunta binária](imagens/modelagem/classificacao/curva_pr_binaria.png)

### Interpretação

A importância por permutação no teste (queda no F1 macro ao embaralhar cada atributo) põe no
topo `alertas_aminer`, `tipo_host_internal_share`, `alertas_s_dns_qry3` (a consulta DNS da
exfiltração) e `alertas_a_aud_com4`. Parte do que o modelo aprende é **onde** cada fase costuma
acontecer (o tipo de host), o que só vale enquanto o ataque seguir o mesmo roteiro nas redes
novas.

![Importância por permutação na classificação](imagens/modelagem/classificacao/importancia_permutacao.png)

Parte do erro é do rótulo. O notebook 04-1 registra que, na execução anterior, a floresta
acertava a fase em 95,5% das janelas de ataque com evento rotulado e em só 1,1% das sem
evento. Estas são, na maioria, ruído normal que caiu dentro do intervalo de tempo de uma fase.

## Tarefa 3 · Predição de alertas nos próximos 10 minutos

**Alvo:** `alvo_n_alertas` (alertas do bloco seguinte do mesmo host). **Entradas:** as 18
colunas de histórico. **Treino:** 50.282 blocos; **teste:** 17.402.

O alvo tem mediana 0, terceiro quartil 1, média 39,2 e máximo de 248.634 alertas num bloco:
cinco ordens de grandeza entre o bloco típico e o maior. Por isso quase todos os modelos
aprendem o alvo em `log1p`, e as rajadas não são cortadas.

### Algoritmos comparados

Dezenove abordagens: dois *baselines* (média do treino e **ingênuo**, que repete o bloco
atual, o baseline pedido pelo enunciado) e dezessete regressores. Lineares (regressão linear,
polinomial de grau 2 + Ridge, Ridge, Lasso, Elastic Net, bayesiana, quantílica), Poisson, SVR,
KNN, árvore de decisão, floresta aleatória, HistGB, XGBoost, LightGBM, MLP e processo
gaussiano. SVR, processo gaussiano e regressão quantílica treinam numa amostra do treino
(`TreinoEmAmostra`), porque o custo deles cresce com o quadrado ou o cubo do número de blocos.

![Comparação dos regressores por cenário deixado de fora](imagens/modelagem/regressao/comparacao_modelos.png)

O XGBoost (log) fica em primeiro pelo MAE médio e ganha do ingênuo em 5 dos 6 cenários de
validação; perde no `santos` (ganho de −0,21).

### Vencedor

`XGBRegressor` com 300 árvores, `learning_rate=0,05` e `max_depth=8` (grade: `learning_rate` em
{0,05, 0,2} e `max_depth` em {4, 8}), dentro de um `TransformedTargetRegressor` com `log1p` /
`expm1`. Na avaliação, as previsões negativas são cortadas em zero.

| Métrica | Validação (média dos 6 cenários) | Teste: XGBoost | Teste: ingênuo |
|:---|:-:|:-:|:-:|
| MAE | 20,72 | 42,49 | 54,80 |
| RMSE | 887,77 | 2.178,99 | 2.609,56 |
| R² | 0,103 | 0,444 | 0,203 |
| ganho de MAE sobre o ingênuo | 0,180 | 0,225 | 0 |
| ganho de RMSE sobre o ingênuo | — | 0,165 | 0 |

O modelo erra 22,5% menos alertas por bloco que o ingênuo no teste. O RMSE continua alto porque
é decidido por poucas rajadas de centenas de milhares de alertas, que nenhum dos dois prevê.

![Previsto × real e resíduos no teste](imagens/modelagem/regressao/teste_previsto_real_residuos.png)

![Série de teste: real, previsto e ingênuo](imagens/modelagem/regressao/serie_teste.png)

### Interpretação

Pela importância por permutação no teste, o modelo é um "ingênuo melhorado": as colunas que
mais pioram o MAE quando embaralhadas são do passado recente (`alertas_ultimo_minuto`,
`n_alertas`, `soma_ultima_hora`, `alertas_wazuh`, `minutos_com_alerta`), seguidas das
defasagens 1 e 2. A reta em uma variável do notebook 04-2 já mostra a ideia: em `log1p`, a
inclinação aprendida é 0,752, menor que 1. Rajadas acabam, e o ingênuo, que repete tudo, erra
justamente aí.

![Importância por permutação na regressão](imagens/modelagem/regressao/importancia_permutacao.png)

## Tarefa 4 · Agrupamento das janelas

**Entradas:** as 84 colunas de comportamento (volume, composição, diversidade, ritmo e
severidade). **Sem alvo:** os rótulos e o perfil (tipo de host e hora) ficam de fora e só voltam
para descrever e avaliar os grupos.

### Quantos grupos

K-means com `n_init=10`, k de 2 a 12, nas 47.646 janelas de treino:

| k | Silhueta | Davies-Bouldin | Calinski-Harabasz | Menor grupo (%) |
|:-:|:-:|:-:|:-:|:-:|
| 2 | 0,565 | 0,792 | 51.172,7 | 38,30 |
| 4 | 0,551 | 1,113 | 33.880,1 | 10,26 |
| 6 | 0,587 | 1,008 | 28.265,0 | 4,59 |
| 7 | 0,460 | 0,995 | 26.138,4 | 4,59 |
| **8** | **0,598** | 0,920 | 24.268,2 | 0,09 |
| 9 | 0,481 | 0,992 | 23.474,2 | 1,76 |
| 12 | 0,503 | 0,892 | 22.089,8 | 0,09 |

A silhueta tem o pico em **k = 8**. O Davies-Bouldin e o Calinski-Harabasz preferem k = 2
(rotina de e-mail contra todo o resto), divisão grossa demais para o SOC. O menor grupo com
k = 8 (0,09%, 43 janelas) não é sobra: é a rajada de enumeração de diretórios web.

![Medidas para escolher k](imagens/modelagem/agrupamento/quantos_grupos.png)

### Algoritmos comparados

Numa amostra estratificada por cenário e fase do treino, cada algoritmo teve os parâmetros
escolhidos pela silhueta (`GridSearchCV`) e a estabilidade medida em subamostras de 80%
(`cross_validate`). A execução gravada em `models/metricas_agrupamento.json` tem seis
algoritmos:

| Algoritmo | Silhueta | Davies-Bouldin | Grupos | Ruído | Menor grupo | ARI com a fase | Segundos |
|:---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| **K-means** | 0,587 ± 0,009 | 1,023 | 6,8 | 0% | 2,52% | 0,217 | 3,5 |
| Hierárquico | 0,722 ± 0,005 | 0,502 | 2,0 | 0% | 0,13% | 0,014 | 32,6 |
| DBSCAN | 0,708 ± 0,006 | 0,479 | 9,3 | 13,25% | 0,88% | 0,206 | 5,8 |
| HDBSCAN | 0,645 ± 0,004 | 0,502 | 13,0 | 21,96% | 2,61% | 0,072 | 14,8 |
| Mistura gaussiana | 0,593 ± 0,013 | 1,644 | 10,8 | 0% | 0,27% | 0,206 | 47,6 |
| BIRCH | 0,722 ± 0,005 | 0,502 | 2,0 | 0% | 0,13% | 0,014 | 16,2 |

A regra de escolha conta vitórias nas medidas de forma com dois limites de negócio: **no
máximo 5% de ruído** (o SOC quer um grupo para cada minuto) e **o maior grupo com no máximo
90% das janelas**. Hierárquico e BIRCH têm a maior silhueta, mas acham só 2 grupos, com o menor
em 0,13% das janelas e ARI de 0,014. DBSCAN e HDBSCAN deixam 13% e 22% das janelas como ruído.
O vencedor registrado é o **K-means**, que também tem `predict` barato, centróides fáceis de
descrever e escala para a base inteira.

!!! note "Notebook ampliado depois da execução gravada"
    A versão atual do notebook 04-3 compara 12 algoritmos (acrescenta K-Medoids, Fuzzy
    C-Means, SOM, OPTICS, Mean Shift e Spectral) e está com `RAPIDO = True`. A tabela acima é a
    da execução completa gravada em `models/`.

### Vencedor

`KMeans(n_clusters=8, n_init=10)` num `Pipeline` que seleciona as 84 colunas de comportamento,
ajustado nas janelas de treino e aplicado, sem reajuste, às de teste.

| Conjunto | Janelas | Silhueta | ARI com a fase | AMI com a fase | ARI com ataque × normal |
|:---|--:|:-:|:-:|:-:|:-:|
| Treino | 47.646 | 0,598 | 0,212 | 0,247 | 0,210 |
| Teste | 33.085 | 0,696 | 0,422 | 0,469 | 0,414 |

Os grupos ficam até mais nítidos nos cenários novos. O ARI sobe no teste porque o `harrison` tem
cerca de dois terços das janelas na exfiltração por DNS, a fase que o agrupamento isola melhor.
Em valor absoluto, ARI de 0,2 a 0,4 é moderado: várias fases produzem, janela a janela, os
mesmos alertas que a rotina.

![Grupos × fases no treino e no teste](imagens/modelagem/agrupamento/grupos_x_fases.png)

### Interpretação

Cada grupo recebe um nome por uma regra fixa (`nomear_grupos`): os tipos de alerta presentes em
pelo menos metade das janelas do grupo (no máximo dois, ignorando o `W-All-Evt`, que só repete o
Suricata) e o volume mediano por minuto. Os nomes vêm de `models/metricas_agrupamento.json` e
vão também dentro do `models/agrupamento_janelas.joblib`; a leitura e o % de ataque, da tabela
do notebook 04-3.

| Grupo | Nome | O que é | % de ataque (treino · teste) |
|:-:|:---|:---|:-:|
| 0 | `W-Sys-Dov` · 6 alertas/min | rotina de login no e-mail (Dovecot); a quebra de senha se esconde aqui | 1,8 · 4,0 |
| 1 | `S-Dns-Qry3` · 8 alertas/min | consultas DNS ao domínio `.biz`: assinatura da exfiltração | 69,9 · 99,6 |
| 2 | `S-Tls-Hnd + S-Tls-Rec` · 48 alertas/min | rajadas de TLS inválido | 7,0 · 10,6 |
| 3 | `S-Tls-Rec + S-Tls-Hnd` · 8 alertas/min | o mesmo TLS inválido, em ritmo de fundo | 4,3 · 7,0 |
| 4 | `W-Sys-Cav` · 6 alertas/min | atualização do antivírus ClamAV | 1,7 · 2,2 |
| 5 | `W-Sys-Cav e outros` · 1 alerta/min | minutos com um alerta solto | 2,4 · 2,5 |
| 6 | `A-Acc-Chr2 + A-Acc-Val2` · 21.527 alertas/min | rajada de requisições web: enumeração em curso | 100 · 100 |
| 7 | `W-All-Mul1 + S-Dns-Qry3` · 8 alertas/min | as mesmas consultas DNS do grupo 1, repetidas | 71,0 · 95,7 |

![Mapas PCA e UMAP pintados pelo grupo e pela fase](imagens/modelagem/agrupamento/mapas_pca_umap.png)

## Tarefa 5 · Detecção de anomalias

**Entradas:** os 96 atributos. **Treino:** só as 40.240 janelas **normais** (`ataque = 0`) dos 6
cenários de treino; o rótulo de ataque nunca entra no `fit`. **Avaliação:** todas as janelas,
normais e de ataque. **Baseline:** o AMiner, o IDS da base que já é baseado em anomalia (score =
alertas do AMiner na janela), e o volume total de alertas.

### Algoritmos comparados

Sete detectores, com contaminação esperada de 1%: Isolation Forest, LOF, One-Class SVM
(`Nystroem` + `SGDOneClassSVM`), Elliptic Envelope (sobre 20 componentes da PCA), autoencoder,
Z-Score e IQR (Tukey). Médias nas 6 dobras de `NormaisPorCenario`:

| Detector | AP (PR-AUC) | ROC-AUC | F1 | Precisão | Revocação | Marcadas |
|:---|:-:|:-:|:-:|:-:|:-:|:-:|
| **Autoencoder** | **0,286** | 0,642 | 0,235 | 0,293 | 0,239 | 6,8% |
| Z-Score | 0,285 | 0,655 | 0,195 | 0,173 | 0,467 | 32,2% |
| IQR (Tukey) | 0,278 | 0,648 | 0,186 | 0,152 | 0,615 | 46,1% |
| One-Class SVM | 0,261 | 0,618 | 0,078 | 0,054 | 0,204 | 6,8% |
| Isolation Forest | 0,226 | 0,637 | 0,095 | 0,226 | 0,098 | 1,5% |
| LOF | 0,192 | 0,619 | 0,125 | 0,246 | 0,101 | 3,2% |
| AMiner (baseline) | 0,190 | 0,567 | 0,092 | 0,093 | 0,189 | 5,8% |
| volume (baseline) | 0,184 | 0,538 | 0,072 | 0,217 | 0,062 | 1,1% |
| Elliptic Envelope | 0,166 | 0,629 | 0,013 | 0,023 | 0,010 | 0,8% |

O autoencoder vence pela AP média, praticamente empatado com Z-Score e IQR (o notebook chama de
empate técnico, porque a diferença é muito menor que o desvio entre cenários). Entre os três, é
o que marca menos janelas e tem a melhor precisão e o melhor F1.

![Comparação dos detectores](imagens/modelagem/anomalias/comparacao_detectores.png)

![Average Precision por cenário deixado de fora](imagens/modelagem/anomalias/ap_por_cenario.png)

### Vencedor

`AutoencoderDetector` (`src/model/anomalia.py`): um `MLPRegressor` com camadas ocultas
(64, 16, 64), `alpha=0,01`, ativação ReLU, até 60 épocas com parada antecipada, treinado para
reconstruir a própria janela. O score de anomalia é o erro quadrático médio da reconstrução.
Grade: camadas em {(32, 8, 32), (64, 16, 64)} e `alpha` em {0,0001, 0,01}.

O **limiar** é o percentil 99 do score nas janelas normais do treino (0,003456): o detector
aceita disparar em 1% dos minutos normais que já viu.

| Métrica no teste (2 cenários) | Autoencoder | AMiner |
|:---|:-:|:-:|
| AP (PR-AUC) | 0,861 | 0,409 |
| ROC-AUC | 0,907 | 0,487 |
| precisão (limiar do percentil 99) | 0,978 | — |
| revocação | 0,476 | — |
| F1 | 0,641 | — |
| alarmes falsos por dia | 13,0 | — |
| % das janelas normais em alarme | 0,73% | — |
| fases do ataque com pelo menos um alarme | 20 de 20 | 20 de 20 |

O acaso da AP no teste é 0,407 (a fração de janelas de ataque). O limiar generaliza: o detector
marca 0,73% das normais do teste, perto do 1% aceito no treino. O resultado do teste é puxado
pela exfiltração por DNS, que ocupa dois terços do `harrison`; o notebook 04-4 também mede a AP
sem essa fase.

![Curva precisão-revocação no teste](imagens/modelagem/anomalias/curva_pr_teste.png)

![Score de anomalia ao longo do tempo nos cenários de teste](imagens/modelagem/anomalias/score_no_tempo.png)

### Interpretação

O detector acha o que é **raro**, não necessariamente o que é ataque. Segundo o notebook 04-4,
os alarmes falsos caem mais nos tipos de host pouco vistos no treino (`inet_firewall`, `vpn`,
`inet_dns`, `cloud_share`) e em tipos de alerta raros no normal, e um ataque que se parece com o
tráfego de sempre do host passa despercebido.

![Mapa da PCA com o score de anomalia](imagens/modelagem/anomalias/mapa_pca_score.png)

## Tarefa 6 · Aprendizado por reforço

**Pergunta:** em cada janela, o SOC deve observar, investigar ou isolar o host, para conter o
ataque sem parar a empresa à toa? Uma decisão que muda o que vem depois (isolar um host apaga as
fases seguintes do ataque nele) é um problema de **aprendizado por reforço**: um agente escolhe
ações, recebe recompensas e aprende a política que maximiza a soma delas.

### O ambiente

A base não traz ações nem recompensas. O ambiente (`AmbienteSOC`, em `src/model/reforco.py`)
segue a seção 4 do enunciado:

| Elemento | Definição |
|:---|:---|
| Episódio | um cenário inteiro em ordem cronológica; cada passo é uma janela (host, minuto) com alertas. 6 episódios de treino, 2 de teste |
| Estado | faixa da P(ataque) do classificador da tarefa 2 (5), faixa do nível máximo do Wazuh (3), grupo do host (4) e resultado da última investigação do host (3): 180 estados. A fase real fica oculta |
| Ações | observar; investigar (−1; revela se a janela era ataque, e o resultado vale por 30 minutos); isolar o host |
| Recompensa | +10 ao isolar numa janela de ataque antes da escalada de privilégio; −1 por investigação; −5 ao isolar numa janela normal; −20 se a escalada ou a exfiltração se completar |
| Transição | avança para a próxima janela; as janelas de um host isolado deixam de aparecer |

Escolhas que o enunciado deixa em aberto:

- **ataque** é o rótulo preciso `ataque_evento`, e não a `fase`: a `fase` marca o ruído de hosts
  que o atacante nunca tocou, e daria +10 por isolar um servidor de e-mail inocente;
- **a P(ataque) dos cenários de treino vem "fora da amostra"**: cada cenário recebe a de um
  classificador retreinado sem ele. O modelo gravado já viu o treino, e as notas dele ali são
  confiantes demais para um agente que vai operar numa rede nova;
- **uma fase crítica se completa** se alguma janela de evento dela no seu último minuto aparece;
  "antes da escalada" é antes da primeira janela de evento da escalada no cenário;
- **investigar de novo** o mesmo host enquanto vale a investigação anterior não é uma ação
  disponível; sem essa regra, a política pode investigar o mesmo host a cada minuto.

### Agente e bases de comparação

O agente é o **Q-learning tabular**: uma tabela Q(estado, ação) atualizada a cada passo com
r + γ · max Q(s′, ·). Três detalhes do treino (`treinar_q`):

- **o valor é por host**: o estado seguinte de uma janela é a próxima janela do mesmo host, já
  que os hosts não se influenciam no ambiente;
- **a exploração não isola de verdade**: isolar ao acaso no início tiraria o host do episódio
  antes do ataque. Como isolar encerra o host, a recompensa dessa ação é conhecida em toda janela
  e o Q de isolar é atualizado ali, sem executar a ação. O comportamento só observa ou investiga,
  e o Q-learning, *off-policy*, aprende o valor da política gulosa;
- **a taxa de aprendizado** cai com o número de visitas do par (estado, ação): α = 1 / n^0,6.

Com γ = 0, o Q-learning só olha a recompensa imediata e vira o **bandit contextual**, a base que
o enunciado sugere. SARSA, DQN e PPO ficaram de fora: o SARSA teria de executar os isolamentos
exploratórios, e uma rede neural não ajuda com 180 estados.

As bases de comparação têm o limiar escolhido pelo retorno médio nos 6 cenários de treino:

- **regras fixas**: isolar quando o nível do Wazuh chega a 10 (retorno médio de −23,3 no treino);
- **classificador da tarefa 2 virado política**: isolar quando a P(ataque) chega a 0,9 (−6,7 no
  treino), acima do 0,76 da política de alarme do notebook 05;
- **nunca agir** (piso, −40) e **oráculo**, que conhece os rótulos e isola cada host na sua
  primeira janela de evento (teto).

![Retorno médio no treino conforme o limiar das regras de base](imagens/modelagem/reforco/limiares_bases.png)

### Validação

O γ é escolhido com "deixe um cenário de fora" nos 6 cenários de treino (20 épocas):

| γ | 0 | 0,5 | 0,9 | 0,99 | 1 |
|:---|---:|---:|---:|---:|---:|
| retorno médio no cenário de fora | **−15,3** | −36,7 | −52,8 | −25,2 | −25,2 |

![Retorno de cada cenário deixado de fora, por γ](imagens/modelagem/reforco/validacao_gamma.png)

Vence γ = 0, o bandit. Com γ > 0, o agente aprende a **investigar** hosts do perímetro: no treino,
o firewall com P(ataque) alta é quase sempre a exfiltração do `santos`, com milhares de janelas
de evento, e investigar antes de isolar compensava ali. Nos outros cenários as mesmas faixas são
rotina: com o `fox` de fora e γ = 0,5, o agente investiga 114 vezes (−114 dos −129).

### Resultado no teste

Média de 5 sementes de treino para os agentes; somas nos dois cenários de teste:

| Política | Retorno médio | Isolamentos desnecessários | Horas de host isolado | Fases contidas antes da escalada | Escaladas completas (de 2) | Exfiltrações completas (de 2) | Investigações |
|:---|---:|---:|---:|---:|---:|---:|---:|
| nunca agir | −40,0 | 0 | 0 | 0 | 2 | 2 | 0 |
| regra: nível do Wazuh ≥ 10 | −10,0 | 10 | 1.501,2 | 13 | 0 | 0 | 0 |
| classificador: P(ataque) ≥ 0,76 | −5,0 | 14 | 1.939,2 | 12 | 0 | 0 | 0 |
| classificador: P(ataque) ≥ 0,9 | **+15,0** | 4 | 601,6 | 10 | 0 | 1 | 0 |
| bandit contextual (γ = 0) | −24,2 | 4,8 | 770,5 | 12,2 | 0,8 | 1,6 | 0,4 |
| Q-learning (γ = 0,99) | −59,9 | 1,4 | 353,5 | 10,4 | 0,6 | 1,6 | 94,8 |
| oráculo (conhece os rótulos) | +75,0 | 0 | 748,3 | 12 | 0 | 0 | 0 |

Isolamento desnecessário é o feito numa janela normal (o que custa −5); horas de host isolado
somam, nos hosts isolados, o tempo do isolamento até o fim do episódio.

![Retorno nos cenários de teste, por política](imagens/modelagem/reforco/retorno_teste.png)

### Interpretação

- **o classificador virado política é a melhor opção** entre as que não conhecem os rótulos: +40
  no `harrison` e −10 no `wilson`, contendo a escalada nos dois;
- **as regras que contêm tudo param a empresa**: a do nível do Wazuh isola 6 hosts do `wilson`
  em janelas normais quatro dias antes do ataque, e soma 1.501 horas de host isolado;
- **os agentes aprendidos isolam pouco**. O bandit avalia cada janela pela recompensa média do
  estado; numa faixa de P(ataque) em que a maior parte das janelas é rotina, isolar parece
  prejuízo, e o −20 que o isolamento evitaria não entra na conta. A escalada se completa no
  `harrison` em 4 das 5 sementes. O agente com γ = 0,99 enxerga o −20, mas o estado não diz se a
  escalada já passou, e o −20 se dilui entre milhares de janelas parecidas;
- **a política aprendida reflete o treino**: o bandit nunca isola o perímetro, e nos hosts de
  compartilhamento isola até com P(ataque) baixa, porque as janelas de exfiltração do
  `internal_share` do `santos` dominam esses estados.

![Ação do bandit em cada estado sem investigação recente](imagens/modelagem/reforco/politica_aprendida.png)

![Linha do tempo dos isolamentos no wilson, por política](imagens/modelagem/reforco/linha_do_tempo_wilson.png)

**Limitações do ambiente**, que o enunciado pede para discutir: o ataque foi gravado sem defesa,
então isolar apaga as janelas seguintes, mas não simula a reação do atacante; o custo de parar
um host é fixo (−5), e não cresce com as horas fora do ar, o que favorece isolar cedo e muito
(o oráculo isola 15 hosts nos dois cenários, todos os que a varredura tocou); os valores das
recompensas são uma proposta do enunciado; e o estado não diz em que ponto do ataque a rede
está.

## Saídas

| Arquivo | Conteúdo |
|:---|:---|
| `data/processed/janelas_1min_host_preparado.parquet` | base das tarefas 2, 4 e 5: chaves, `conjunto`, 96 atributos e rótulos |
| `data/processed/blocos_10min_host.parquet` | base da tarefa 3: blocos de 10 minutos por host, com histórico e alvo |
| `models/preprocessador_janelas.joblib` | `ColumnTransformer` ajustado no treino; vai dentro dos arquivos dos modelos das tarefas 2, 4 e 5 |
| `models/classificacao_fase.joblib` | `Pipeline` autossuficiente (`montar_artefato`): da janela crua (formato de `janelas_1min_host.parquet`) às probabilidades das 11 fases. Passos: `entrada` (escalas ordinais), `preprocessador` (o do notebook 03), `colunas` (os 96 atributos) e `modelo` (o vencedor, com `predict_proba` garantido) |
| `models/regressao_alertas_10min.joblib` | `Pipeline` com o pré-processamento dos blocos e a `GridSearchCV` ajustada, cujo melhor estimador é o XGBoost em `log1p` |
| `models/agrupamento_janelas.joblib` | `Pipeline` autossuficiente (`montar_artefato`): da janela crua ao grupo. Passos: `entrada`, `preprocessador`, `colunas` (as 84 de comportamento) e `modelo` (o `KMeans` com 8 centróides e o nome de cada grupo, `GruposNomeados`) |
| `models/anomalia_janelas.joblib` | `Pipeline` autossuficiente (`montar_artefato`): da janela crua ao score e ao alarme. Passos: `entrada`, `preprocessador`, `colunas` (os 96 atributos) e `detector` (o autoencoder ajustado com o limiar do percentil 99, `DetectorComLimiar`) |
| `models/metricas_classificacao.json` | validação por cenário dos 6 modelos, métricas de teste, recall por fase e pergunta binária |
| `models/metricas_regressao.json` | atributos, cenários, validação média e teste do vencedor e do ingênuo |
| `models/metricas_agrupamento.json` | escolha de k, comparação dos algoritmos, avaliação no treino e no teste e nomes dos grupos |
| `models/metricas_anomalia.json` | validação dos 9 detectores e baselines, limiar e métricas de teste |
| `models/politica_reforco.joblib` | dicionário com a tabela `Q` (180 estados × 3 ações) do agente escolhido, o `gamma`, as faixas que formam o estado e as recompensas |
| `models/metricas_reforco.json` | limiares das bases, validação do γ e métricas de teste de todas as políticas, no total e por cenário |
| `docs/imagens/modelagem/classificacao/*.png` | distribuição das fases, vazamento da divisão aleatória, comparação, matriz de confusão, curva precisão-recall e importância |
| `docs/imagens/modelagem/regressao/*.png` | alvo e outliers, descida do gradiente, comparação, previsto × real, série de teste e importância |
| `docs/imagens/modelagem/agrupamento/*.png` | K-means à mão, escolha de k, grupos × fases e mapas PCA/UMAP |
| `docs/imagens/modelagem/anomalias/*.png` | Isolation Forest à mão, volume × composição, comparação, AP por cenário, curva PR, score no tempo e mapa da PCA |
| `docs/imagens/modelagem/reforco/*.png` | limiares das bases, validação do γ, retorno no teste, política aprendida e linha do tempo no `wilson` |

Os modelos de classificação, agrupamento e anomalia recebem a janela **crua**, no formato de
`janelas_1min_host.parquet`: cada arquivo leva dentro a codificação das severidades, o
pré-processador do notebook 03 e a lista de atributos (`pipeline_de_janela`, em
`src/model/base.py`), e não depende de nenhum outro. Para a base já preparada, basta o fim do
pipeline (`artefato[-2:]`). O modelo de regressão também traz o próprio pré-processamento e
recebe as 18 colunas do bloco em unidades de negócio. A avaliação comparada dos resultados
está em [Avaliação dos resultados](avaliacao.md).
