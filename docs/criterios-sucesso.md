# Critérios de sucesso

O sucesso do projeto é medido pelos objetivos de negócio do
[Entendimento de negócio](entendimento-negocio.md), um por tarefa do enunciado. Cada objetivo
está no formato de história de usuário (**Como** / **Quero** / **Para** / **Objetivo**), com
critérios de aceite verificáveis e o resultado alcançado nos **2 cenários de teste** (`wilson`
e `harrison`), que nenhum modelo viu no treino.

**De onde vêm as metas.** O enunciado define, para cada tarefa, *como* avaliar, mas não
define metas numéricas. O projeto não inventou metas onde o enunciado não as deu:

- na **classificação**, as metas numéricas são a proposta da equipe registrada no notebook
  `05-avaliacao.ipynb` (seção 2), escrita antes de olhar o teste. Elas foram confrontadas com
  referências públicas (ver [Validação das metas](#validacao-das-metas)), mas ainda não com um
  SOC real;
- na **predição** e na **detecção de anomalias**, o critério é o baseline que o próprio
  enunciado define: o modelo precisa ser melhor que o ingênuo (repetir o bloco atual) e que o
  AMiner, respectivamente;
- no **agrupamento**, o enunciado não dá meta nem baseline numérico: a silhueta e o ARI são
  medidos e interpretados (ARI 0 é o acaso, ARI 1 é igual às fases).

Os números vêm de `models/metricas_classificacao.json`, `metricas_regressao.json`,
`metricas_agrupamento.json` e `metricas_anomalia.json`. O tempo até o primeiro alarme e os
alarmes falsos por dia do classificador foram calculados com os modelos gravados em `models/`
e a função `tempo_ate_primeiro_alarme` de `src/model/anomalia.py`, a mesma dos notebooks.

## Visão geral

| # | Objetivo de negócio | Solicitante (papel) | Entrega principal | Situação |
|:-:|:---|:---|:---|:---|
| 0 | Resultados que valham para redes novas | coordenação do SOC | divisão por cenário em todas as tarefas | atendido |
| 1 | Entender o fluxo de alertas | equipe do projeto e do SOC | notebook 01 e [Análise exploratória](analise-exploratoria.md) | atendido |
| 2 | Saber em que fase do ataque a rede está | analista do SOC | floresta aleatória (`models/classificacao_fase.joblib`) | parcial |
| 3 | Prever o volume de alertas | coordenação do SOC | XGBoost (`models/regressao_alertas_10min.joblib`) | parcial |
| 4 | Juntar alertas do mesmo incidente | analista do SOC | K-means (`models/agrupamento_janelas.joblib`) | parcial |
| 5 | Ser avisado do que destoa do normal | analista do SOC | autoencoder (`models/anomalia_janelas.joblib`) | atendido |
| 6 | Saber quando isolar um servidor | coordenação do SOC | ambiente do SOC e agente de Q-learning (`models/politica_reforco.joblib`) | parcial |

---

## 0. Critérios que valem para todas as tarefas

???+ success "Resultados que valham para redes novas"
    **Como** coordenação do SOC<br>
    **Quero** que os números de cada modelo sejam medidos em redes que ele nunca viu<br>
    **Para** confiar que o desempenho se repete numa rede nova<br>
    **Objetivo** evitar resultados inflados por vazamento entre cenários

    **Critérios de aceite:**

    - [x] Treino em 6 cenários e teste em 2, sem alerta de um cenário nos dois lados, em
      todas as tarefas. **Resultado:** treino em `santos`, `fox`, `wardbeck`,
      `russellmitchell`, `shaw` e `wheeler` (47.646 janelas); teste em `wilson` e `harrison`
      (33.085 janelas). A escolha de modelos usou validação "deixe um cenário de fora" só no
      treino.
    - [x] Nenhuma tarefa com classes desbalanceadas avaliada pela acurácia. **Resultado:** a
      classificação usa F1 macro e recall por fase; a acurácia (0,938) aparece só para
      comparação.

    **Entrega:** `data/processed/split_cenarios.json` e a função `ler_split` em
    `src/model/base.py`, usada por todos os notebooks de modelagem.

## 1. Entender o fluxo de alertas

???+ success "Análise exploratória (tarefa 1)"
    **Como** equipe do projeto e do SOC<br>
    **Quero** ver como os alertas se distribuem no tempo, por host, por tipo e por fase<br>
    **Para** decidir o que modelar e com que unidade<br>
    **Objetivo** achados que virem hipóteses para as tarefas 2 a 6

    **Critérios de aceite:**

    - [x] Os cinco tipos de dados do enunciado (temporal, nominal, ordinal, discreta e
      contínua derivada) analisados com figuras geradas por código. **Resultado:** análises
      univariada, bivariada, multivariada, de ausentes e de correlação, com as figuras em
      `docs/imagens/eda/`.
    - [x] Achados que viram decisões das tarefas seguintes. **Resultado:** a dominância da
      enumeração de diretórios (63,67% dos alertas) levou ao F1 macro; a contagem de alertas
      por janela, com excesso de zeros e longe de uma Poisson, levou ao alvo em log na
      predição; as linhas idênticas no mesmo segundo viraram a contagem `n_alertas`
      (notebook 02); a seleção de características do notebook 01 definiu o papel de cada
      coluna nas tarefas seguintes.

    **Entrega:** `notebooks/01-analise-exploratoria.ipynb` e a página
    [Análise exploratória](analise-exploratoria.md).

## 2. Saber em que fase do ataque a rede está

???+ success "Classificação da fase (tarefa 2)"
    **Como** analista do SOC<br>
    **Quero** saber, para cada janela de 1 minuto de cada host, se ela é falso positivo ou de
    qual fase do ataque<br>
    **Para** priorizar a fila de alertas e saber que etapa do ataque estou vendo<br>
    **Objetivo** classificador que reconheça as fases em redes novas

    **Critérios de aceite** (metas propostas no notebook 05, seção 2):

    - [x] F1 macro no teste ≥ 0,35. **Resultado:** 0,382.
    - [ ] Recall ≥ 0,30 em pelo menos 6 das 10 fases do ataque. **Resultado:** 3 de 10
      (`parada_servico` 1,000, `exfiltracao_dns` 0,935, `escalada_privilegio` 0,300).
    - [ ] Recall da classe ataque ≥ 0,90 com o limiar da política. **Resultado:** 0,845 com
      P(ataque) ≥ 0,76, com precisão de 0,970 (0,867 no `harrison` e 0,109 no `wilson`).
    - [x] No máximo 50 alarmes falsos por rede por dia. **Resultado:** 32,3 com o limiar da
      política. Em incidentes, são 9,6 por rede por dia, cerca de 1,5 analista (ver
      [Validação das metas](#validacao-das-metas)).
    - [x] Pelo menos 80% das fases dos cenários de teste com um alarme dentro do intervalo da
      fase. **Resultado:** 20 de 20 fases (100%), com atraso mediano de 0 minuto.
    - [x] F1 macro de cada cenário de teste acima de média − 2 desvios da validação
      (0,344 − 2 × 0,083 = 0,178). **Resultado:** `harrison` 0,391 e `wilson` 0,298.

    **Entrega:** `notebooks/04-1-modelagem-classificacao.ipynb`, o modelo em
    `models/classificacao_fase.joblib` e as métricas em `models/metricas_classificacao.json`.

    !!! note "Limiar da política de alarme"
        Os critérios 3 a 5 usam o limiar de P(ataque) gravado em
        `models/politica_alarme.json` pelo notebook 05: o menor limiar que cabe em 50 alarmes
        falsos por rede por dia nas previsões fora da amostra do treino, **0,76**. Com o corte
        padrão (a classe mais provável), o recall seria 0,917, mas com 65,0 alarmes falsos por
        rede por dia, acima da capacidade. Detalhes em [Avaliação](avaliacao.md#a-politica-de-alarme).

    Recall por fase no teste:

    | Fase | Recall | Fase | Recall |
    |:---|:-:|:---|:-:|
    | `falso_positivo` | 0,964 | `webshell` | 0,200 |
    | `exfiltracao_dns` | 0,935 | `varredura_servicos` | 0,218 |
    | `parada_servico` | 1,000 | `quebra_senha` | 0,025 |
    | `escalada_privilegio` | 0,300 | `varredura_rede` | 0,000 |
    | `varredura_wordpress` | 0,273 | `shell_reverso` | 0,000 |
    | `enumeracao_diretorios_web` | 0,258 | | |

    ![Matriz de confusão da floresta aleatória no teste](imagens/modelagem/classificacao/matriz_confusao.png)

    **Leitura.** Como fila de priorização (ataque × falso positivo), o modelo cabe na
    capacidade do SOC e avisa as 20 fases, mas o recall de ataque depende da exfiltração por
    DNS do `harrison`: no `wilson`, com o limiar da política, ele avisa só 0,109 das janelas
    de ataque. Para **nomear** a fase sozinho,
    ele não serve ainda: as varreduras, a quebra de senha e o shell reverso quase nunca são
    reconhecidos janela a janela.

## 3. Prever o volume de alertas

???+ success "Predição de alertas nos próximos 10 minutos (tarefa 3)"
    **Como** coordenação do SOC<br>
    **Quero** saber quantos alertas cada host vai gerar nos próximos 10 minutos<br>
    **Para** antecipar picos e dimensionar a triagem<br>
    **Objetivo** previsão melhor que repetir o volume atual

    **Critérios de aceite** (baseline do enunciado: o ingênuo, que repete o bloco atual):

    - [x] MAE no teste menor que o do ingênuo. **Resultado:** 42,49 contra 54,80, erro 22,5%
      menor.
    - [x] RMSE no teste menor que o do ingênuo. **Resultado:** 2.178,99 contra 2.609,56, erro
      16,5% menor. O R² também sobe, de 0,203 para 0,444.
    - [ ] Prever quanto tempo falta para a próxima fase do ataque (segunda pergunta da
      tarefa 3). **Resultado:** não realizado.

    **Entrega:** `notebooks/04-2-modelagem-regressao.ipynb`, o modelo em
    `models/regressao_alertas_10min.joblib` e as métricas em `models/metricas_regressao.json`.

    ![Previsto × real e resíduos no teste](imagens/modelagem/regressao/teste_previsto_real_residuos.png)

    **Leitura.** O ganho sobre o ingênuo se mantém do treino (validação: 18,0% de MAE a menos)
    para o teste (22,5%). O RMSE alto vem das rajadas de milhares de alertas por bloco, em que
    os dois tendem a errar.

## 4. Juntar alertas do mesmo incidente

???+ success "Agrupamento das janelas (tarefa 4)"
    **Como** analista do SOC<br>
    **Quero** que janelas com o mesmo comportamento caiam no mesmo grupo, sem usar rótulos<br>
    **Para** tratar um incidente de cada vez, e não alerta por alerta<br>
    **Objetivo** grupos coesos que tenham relação com as etapas do ataque

    **Critérios de aceite** (o enunciado não define meta numérica):

    - [x] Silhueta medida nos cenários de teste. **Resultado:** 0,696 (0,598 no treino); os
      grupos continuam separados em redes novas.
    - [x] ARI medido a posteriori contra as fases. **Resultado:** 0,422 contra a `fase` e
      0,414 contra ataque × normal (no treino, 0,212 e 0,210). Acima do acaso (0), mas longe
      de reproduzir as fases (1).
    - [ ] Comparação com a ferramenta aecid-alert-aggregation, sugerida pelo enunciado.
      **Resultado:** não realizada; fica como próximo passo no notebook 04-3.

    **Entrega:** `notebooks/04-3-modelagem-clusterizacao.ipynb`, o modelo em
    `models/agrupamento_janelas.joblib` e as métricas em `models/metricas_agrupamento.json`.

    ![Grupos × fases do ataque](imagens/modelagem/agrupamento/grupos_x_fases.png)

    **Leitura.** O K-means com k = 8 separa bem o comportamento (consultas DNS suspeitas do
    Suricata, rajadas TLS, eventos de sistema do Wazuh, rajadas do AMiner), mas fases que se parecem com a rotina, como a quebra de senha,
    caem nos grupos normais. O hierárquico e o BIRCH tiveram silhueta maior na amostra de
    comparação (0,722 contra 0,587), mas com só 2 grupos e ARI de 0,014, sem uso para o SOC.

## 5. Ser avisado do que destoa do normal

???+ success "Detecção de anomalias (tarefa 5)"
    **Como** analista do SOC<br>
    **Quero** um aviso quando uma janela foge do normal da rede, sem depender de rótulo<br>
    **Para** pegar ataques, inclusive de tipos novos, antes de alguém rotular<br>
    **Objetivo** detector melhor que o AMiner, o IDS da base que já é baseado em anomalia

    **Critérios de aceite** (baseline do enunciado: o AMiner):

    - [x] PR-AUC (*average precision*) no teste maior que a do AMiner. **Resultado:** 0,861
      contra 0,409. A do AMiner fica no nível do acaso (0,407, a fração de janelas de ataque
      no teste); a ROC-AUC é 0,907 contra 0,487.
    - [x] Tempo até o primeiro alarme em cada fase não pior que o do AMiner. **Resultado:** os
      dois avisam as 20 fases; o autoencoder avisa 18 no primeiro minuto (AMiner: 15), com
      atraso médio de 0,15 minuto (AMiner: 0,8). Em 3 fases ele avisa antes, em 17 empata e
      em nenhuma avisa depois. O maior atraso foi de 2 minutos (AMiner: 11).

    **Entrega:** `notebooks/04-4-modelagem-deteccao-anomalia.ipynb`, o detector e o limiar
    em `models/anomalia_janelas.joblib` e as métricas em `models/metricas_anomalia.json`.

    ![Curva precisão-revocação no teste](imagens/modelagem/anomalias/curva_pr_teste.png)

    **Leitura.** Com o limiar no percentil 99 do normal do treino, 97,8% dos alarmes são
    ataque, e o SOC recebe 13,0 alarmes falsos por rede por dia (0,73% das janelas normais).
    O preço é a revocação de 0,476 por janela: o detector acha o que é raro, e ataques
    parecidos com o tráfego de sempre do host passam despercebidos janela a janela, embora
    cada fase receba pelo menos um aviso.

## 6. Saber quando isolar um servidor

???+ warning "Aprendizado por reforço (tarefa 6)"
    **Como** coordenação do SOC<br>
    **Quero** uma política que diga, em cada janela, se devo observar, investigar ou isolar o
    servidor<br>
    **Para** conter o ataque sem parar a empresa à toa<br>
    **Objetivo** agente que contenha as fases antes da escalada de privilégio

    **Critérios de aceite** (medidas do enunciado; bases de comparação: regras fixas e o
    classificador da tarefa 2 virado política):

    - [ ] Retorno médio do agente nos 2 cenários de teste acima das bases de comparação.
      **Resultado:** −24,2 do bandit contextual, o agente escolhido pela validação (média de 5
      treinos), contra −10 da regra do nível do Wazuh e +15 do classificador com limiar de
      0,9. O Q-learning com γ = 0,99 fica em −59,9.
    - [ ] Fases contidas antes da escalada de privilégio, sem deixar a escalada se completar.
      **Resultado:** 12,2 fases contidas (oráculo: 12), mas a escalada se completa no
      `harrison` em 4 dos 5 treinos; as duas bases a contêm nos dois cenários.
    - [x] Isolamentos desnecessários (em janelas normais) abaixo dos das regras fixas.
      **Resultado:** 4,8 contra 10 da regra do nível do Wazuh; o classificador com 0,9 faz 4.

    **Entrega:** `notebooks/04-5-modelagem-reforco.ipynb`, o ambiente e o agente em
    `src/model/reforco.py`, a tabela Q em `models/politica_reforco.joblib` e as métricas em
    `models/metricas_reforco.json`.

    ![Retorno nos cenários de teste, por política](imagens/modelagem/reforco/retorno_teste.png)

    **Leitura.** O agente aprendido isola pouco: ele avalia cada janela pela recompensa média
    do estado, e o −20 que o isolamento evitaria se dilui entre milhares de janelas de rotina
    com as mesmas faixas de P(ataque) e de nível do Wazuh. Para o SOC, a melhor política
    encontrada é o classificador da tarefa 2 com limiar de 0,9.

---

## Validação das metas

As metas da classificação e a capacidade de **50 alarmes falsos por rede por dia** são uma
proposta da equipe, e o projeto não tem um SOC para confirmá-las. A validação feita aqui usa o
que está disponível: **referências públicas** sobre o trabalho de analistas de SOC e a **fila
medida em incidentes e horas de analista** (notebook `05-avaliacao.ipynb`, seção 5, com as
funções de `src/model/avaliacao.py`).

!!! warning "Situação: validada com referências públicas, falta o SOC"
    As referências confirmam a **ordem de grandeza** da capacidade, mas não substituem a
    resposta de um SOC: quantos analistas ele põe em cada rede e quantos ataques aceita
    perder. O roteiro de perguntas está no fim desta seção.

### Referências

| Fonte | Tipo | O que diz |
|:---|:---|:---|
| [Alahmadi, Axon e Martinovic (2022)](https://www.usenix.org/conference/usenixsecurity22/presentation/alahmadi), *99% False Positives: A Qualitative Study of SOC Analysts' Perspectives on Security Alarms*, USENIX Security, p. 2783-2800 | estudo acadêmico: questionário com 20 profissionais e entrevistas com 21, de 7 SOCs | 45% dos analistas recebem menos de 5 mil alertas por dia; um participante relata 1 ameaça real a cada 100 alertas investigados; os participantes acham esmagador o volume de alertas dos IDS |
| [Yang *et al.* (2024)](https://www.usenix.org/conference/usenixsecurity24/presentation/yang-limin), *True Attacks, Attack Attempts, or Benign Triggers? An Empirical Measurement of Network Alerts in a Security Operations Center*, USENIX Security, p. 1525-1542 | medição de 115 milhões de alertas de rede de um SOC real, de 2018 a 2022 | 24 mil a 134 mil alertas por dia; 0,01% ligados a ataques reais e 49% a gatilhos benignos; depois do bloqueio automático, cerca de 13,8 mil alertas por dia ainda pedem um analista |
| [Prophet Security (2026)](https://www.prophetsecurity.ai/newsroom/prophet-security-research-one-third-of-security-alerts-go-uninvestigated), *State of AI in Security Operations 2026* | pesquisa de mercado patrocinada por um fornecedor, com 250 profissionais de TI e segurança | uma investigação leva cerca de **75 minutos** em média; 74% das organizações recebem mais de 50 alertas por dia; 28% dos alertas ficam sem investigação |

Pesquisas de mercado mais citadas sobre o tempo de triagem (CriticalStart, 2019) não puderam
ser conferidas na fonte e ficaram de fora. O tempo de 75 minutos é uma média de mercado: serve
para converter incidentes em horas de analista, não como número do SOC.

### A capacidade medida em incidentes

A conta da política de alarme é por **janela**. Um analista, porém, abre um **incidente**:
janelas em alarme seguidas do mesmo host, com no máximo 30 minutos entre uma e a outra, são o
mesmo caso. E as janelas de ataque também custam tempo, porque o analista só sabe que eram
ataque depois de olhar. Para cada capacidade, o limiar é escolhido no treino (fora da amostra),
como na política, e aplicado ao teste:

| Capacidade (janelas falsas por rede por dia) | Limiar | Recall (ataque) | Janelas em alarme por rede por dia | Incidentes por rede por dia | Incidentes falsos | Horas de investigação por rede por dia | Analistas por rede (turno de 8 h) | Fases avisadas (de 20) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 0,89 | 0,720 | 882,4 | 1,5 | 0,5 | 1,9 | 0,2 | 17 |
| 25 | 0,82 | 0,786 | 974,0 | 5,1 | 3,6 | 6,4 | 0,8 | 19 |
| **50** | **0,76** | **0,845** | **1.067,6** | **9,6** | **7,7** | **11,9** | **1,5** | **20** |
| 100 | 0,64 | 0,904 | 1.186,1 | 16,1 | 13,7 | 20,1 | 2,5 | 20 |
| 200 | 0,54 | 0,922 | 1.306,6 | 22,0 | 19,5 | 27,5 | 3,4 | 20 |
| 400 | 0,44 | 0,955 | 1.556,9 | 35,2 | 31,8 | 44,0 | 5,5 | 20 |

![A fila em janelas e em incidentes, e o recall contra as horas de analista](imagens/avaliacao/capacidade_incidentes.png)

O que a tabela mostra:

- **em janelas, a fila passa de mil por rede por dia** em qualquer capacidade. O grosso são as
  janelas de ataque da exfiltração, horas seguidas no mesmo host. Em incidentes, a capacidade
  de 50 vira **9,6 casos por rede por dia**;
- **a precisão por janela engana**: ela é de 0,970, mas 7,7 dos 9,6 incidentes do dia são
  falsos. O analista abre sobretudo casos sem ataque, como descrevem os dois estudos
  acadêmicos;
- **em horas**, a capacidade de 50 custa 11,9 horas de investigação por rede por dia:
  **1,5 analista** só para a fila de uma rede. Com 1 analista por rede, a capacidade que cabe
  fica entre 25 e 50;
- **a meta de recall de 0,90 aparece com a capacidade de 100** (limiar de 0,64, recall de
  0,904), ao custo de 2,5 analistas por rede. O critério 3 não falhou só por causa do modelo:
  com uma equipe maior, ele passa.

### Veredito por meta

| # | Meta (proposta no notebook 05) | Veredito | Por quê |
|:-:|:---|:---|:---|
| 1 | F1 macro no teste ≥ 0,35 | mantida, sem validação externa | meta técnica; as referências não tratam de reconhecer a fase |
| 2 | recall ≥ 0,30 em 6 das 10 fases | mantida, sem validação externa | idem |
| 3 | recall da classe ataque ≥ 0,90 | mantida; depende da capacidade | as referências não dão um número; com a capacidade de 100 a meta é atingida, com 2,5 analistas por rede |
| 4 | no máximo 50 alarmes falsos por rede por dia | **plausível, unidade revista** | 74% das organizações recebem mais de 50 alertas por dia e os SOCs medidos recebem dezenas de milhares: 50 não é exagero. Mas contar só as janelas falsas esconde o custo das verdadeiras: a meta deveria ser em **incidentes por rede por dia** (9,6 com o limiar atual) ou em analistas por rede (1,5) |
| 5 | 80% das fases com aviso | mantida | com a capacidade de 25 já são 19 de 20 fases; a meta é folgada |
| 6 | F1 de cada cenário de teste ≥ média − 2 desvios | mantida, sem validação externa | meta técnica de generalização |

A `CAPACIDADE` do notebook 05 segue em 50, e a decisão segue **iterar**: mudar o número sem a
resposta do SOC seria escolher a meta para caber no resultado.

### Roteiro para o SOC

Perguntas para fechar a validação, na ordem em que mudam a política:

1. Quantos analistas, em que turnos, cuidariam da fila de cada rede?
2. Quanto tempo leva, em média, triar um incidente desta fila (uma sequência de alarmes do
   mesmo host)? E fechar um falso?
3. Alarmes seguidos do mesmo host com até 30 minutos de intervalo podem ser tratados como um
   caso só?
4. Quantos incidentes falsos por dia a equipe aceita antes de passar a ignorar a fila?
5. Que fração dos ataques o SOC aceita perder, se cada fase do ataque ainda gerar pelo menos um
   aviso?
6. As metas de reconhecimento de fase (critérios 1 e 2) importam, ou basta a fila
   ataque × falso positivo?

Com as respostas 1, 2 e 4, a capacidade vira um número de incidentes por dia, e a tabela acima
dá o limiar correspondente; com a 5, a meta de recall.

## Consolidado dos critérios de aceite

| Objetivo | Critérios de aceite | Concluídos | Observação |
|:---|:-:|:-:|:---|
| 0. Resultados que valham para redes novas | 2 | 2 | — |
| 1. Entender o fluxo de alertas | 2 | 2 | — |
| 2. Saber em que fase do ataque a rede está | 6 | 4 | recall por fase abaixo da meta; recall de ataque de 0,845 com o limiar da política, abaixo de 0,90 |
| 3. Prever o volume de alertas | 3 | 2 | tempo até a próxima fase não feito |
| 4. Juntar alertas do mesmo incidente | 3 | 2 | sem comparação com o aecid-alert-aggregation |
| 5. Ser avisado do que destoa do normal | 2 | 2 | — |
| 6. Saber quando isolar um servidor | 3 | 1 | o agente aprendido fica abaixo das bases de comparação e não contém a escalada no `harrison` |
| **Total** | **21** | **15** | |

## Pendências

Critérios em aberto e o que falta para fechá-los.

| # | Pendência | Destrava |
|:-:|:---|:---|
| 1 | Confirmar com um SOC as metas da classificação e a capacidade, em incidentes ou analistas por rede ([roteiro](#roteiro-para-o-soc)); as referências públicas já confirmam a ordem de grandeza | metas do objetivo 2 deixam de ser só proposta da equipe |
| 2 | Atributos de sequência (alertas dos últimos 5 a 15 minutos do host), sugeridos no notebook 05 | critérios 2 e 3 do objetivo 2 (fases curtas, quebra de senha e recall de ataque fora da exfiltração) |
| 3 | Modelo de tempo até a próxima fase, a partir de `fases.csv` | critério 3 do objetivo 3 |
| 4 | Levar os grupos ao nível do alerta e comparar com o aecid-alert-aggregation | critério 3 do objetivo 4 |
| 5 | Dar ao agente de reforço um estado com o andamento do ataque e cobrar o isolamento por hora fora do ar | critérios 1 e 2 do objetivo 6 |

!!! info "Fonte"
    Perguntas, tarefas e formas de avaliar: enunciado *Uma base, seis tarefas: AIT Alert Data
    Set* (`references/Base-integradora-AIT-ADS.pdf`). Metas da classificação: proposta da
    equipe no notebook `05-avaliacao.ipynb`, seção 2. Resultados: arquivos `models/metricas_*.json`,
    `models/politica_alarme.json` (execução completa do notebook 05) e cálculos com os modelos
    gravados em `models/`, situação em 11/12/2026. Validação da capacidade: as três referências
    da seção [Validação das metas](#validacao-das-metas).
