# Avaliação dos resultados

Enquanto a avaliação feita em [Modelagem dos dados](modelagem.md) é **técnica**, esta página
olha para o **projeto como um todo**: os resultados atendem aos objetivos de negócio, o
processo foi conduzido corretamente, e o que fazer em seguida.

O cliente é o SOC (*Security Operations Center*, centro de operações de segurança) da
empresa do enunciado, que recebe milhares de alertas por dia e quer saber em que fase do
ataque está, quantos alertas virão, que alertas formam o mesmo incidente, o que destoa do
normal e quando isolar um servidor. A avaliação detalhada está no notebook
`notebooks/05-avaliacao.ipynb`; os números vêm de `models/metricas_*.json` e de cálculos
feitos sobre os cenários de teste (`wilson` e `harrison`) com os modelos gravados em
`models/`.

!!! note "De onde vêm os números"
    O notebook 05 foi executado na versão completa (`RAPIDO = False`) em 11/12/2026. Ele gravou
    a política de alarme em `models/politica_alarme.json` e as figuras em
    `docs/imagens/avaliacao/`. Os intervalos de confiança vêm de 500 sorteios de hosts do teste
    (*bootstrap*), e o limiar de alarme foi escolhido nas previsões fora da amostra dos 6
    cenários de treino, sem olhar o teste.

## Confronto com os critérios de aceite

Os critérios abaixo são os que o notebook 05 (seção 2) propõe para o objetivo principal,
**classificar as janelas de 1 minuto por host para o SOC**. Eles foram escritos antes de
olhar o resultado. Foram confrontados com referências públicas
([Validação das metas](criterios-sucesso.md#validacao-das-metas)), mas ainda não com o SOC. O modelo avaliado é a floresta
aleatória (`max_features = "sqrt"`, `min_samples_leaf = 5`), vencedora da validação
"deixe um cenário de fora" no notebook 04-1. O notebook confere que o modelo gravado reproduz
o F1 macro do JSON da modelagem (0,3818 gravado e reproduzido).

| # | Critério de aceite | Situação | Resultado no teste | Evidência |
|:-:|:---|:---|:---|:---|
| 1 | F1 macro no teste ≥ 0,35 | atendido | 0,382 (IC 95%: 0,220 a 0,494); o classificador trivial, que só responde `falso_positivo`, dá 0,068 | notebook 05, seção 3 |
| 2 | recall ≥ 0,30 em pelo menos 6 das 10 fases do ataque | não atendido | 3 de 10: `parada_servico` (1,000), `exfiltracao_dns` (0,935) e `escalada_privilegio` (0,300) | notebook 05, seção 3 |
| 3 | recall da classe ataque ≥ 0,90 com o limiar da política | não atendido | 0,845 com P(ataque) ≥ 0,76 | notebook 05, seção 4 |
| 4 | no máximo 50 alarmes falsos por rede por dia no teste | atendido | 32,3 com P(ataque) ≥ 0,76 | notebook 05, seção 4 |
| 5 | pelo menos 80% das fases do teste com um alarme dentro do intervalo da fase | atendido | 100% (20 de 20), atraso mediano de 0 minuto | notebook 05, seção 5 |
| 6 | F1 macro de cada cenário de teste ≥ média − 2 desvios da validação (0,344 − 2 × 0,083 = 0,178) | atendido | `harrison` 0,391; `wilson` 0,298 | notebook 05, seção 3 |

**4 de 6 critérios atendidos.** A regra de decisão do notebook 05 pede os três critérios
binários (3, 4 e 5) para implantar a fila de priorização, e o critério 3 não passou. A decisão
gravada na política é **iterar**.

### Os resultados com incerteza

O teste tem só 2 cenários e 22 hosts, e as janelas de um mesmo host são parecidas entre si.
Por isso o notebook sorteia hosts com reposição, 500 vezes, e recalcula as métricas:

| Métrica | No teste | IC 95% |
|:---|---:|:---|
| F1 macro (fases) | 0,382 | 0,220 a 0,494 |
| acurácia balanceada (fases) | 0,379 | 0,218 a 0,493 |
| precisão (ataque, classe mais provável) | 0,945 | 0,081 a 0,985 |
| recall (ataque, classe mais provável) | 0,917 | 0,076 a 0,957 |

![F1 macro e recall de ataque em 500 sorteios de hosts do teste](imagens/avaliacao/bootstrap_metricas.png)

O intervalo do F1 macro cruza a meta de 0,35: o critério 1 passa no teste, mas não com folga.
O recall de ataque tem duas modas. Na maior parte dos sorteios ele fica entre 0,8 e 0,96, e em
cerca de 55 dos 500 fica abaixo de 0,25. São os sorteios que deixam de fora o host do
`harrison` com a exfiltração, que concentra as janelas de ataque do teste.

### A política de alarme

Os critérios 3, 4 e 5 tratam o modelo como uma **fila binária** (ataque ou não), com
P(ataque) = 1 − P(falso positivo). O notebook retreina o modelo 6 vezes, deixando um cenário
de treino de fora em cada vez. Assim obtém previsões fora da amostra para as 47.646 janelas de
treino (29,0 dias de rede) e escolhe o **menor limiar que cabe na capacidade de 50 alarmes
falsos por rede por dia**: P(ataque) ≥ **0,76**.

| Conjunto | Limiar | Recall (ataque) | Precisão (ataque) | Alarmes falsos por rede por dia | Alarmes por rede por dia |
|:---|---:|---:|---:|---:|---:|
| treino, fora da amostra | 0,50 | 0,063 | 0,059 | 257,0 | 273,1 |
| treino, fora da amostra | **0,76** | 0,015 | 0,073 | 49,0 | 52,8 |
| teste (11,0 dias de rede) | 0,50 | 0,935 | 0,815 | 260,6 | 1.405,3 |
| teste (11,0 dias de rede) | **0,76** | **0,845** | **0,970** | **32,3** | 1.067,6 |
| meta | | ≥ 0,90 | | ≤ 50 | |

![Recall contra alarmes falsos por dia, e alarmes falsos conforme o limiar](imagens/avaliacao/politica_alarme.png)

O limiar escolhido no treino se comporta como esperado no teste quanto aos **alarmes
falsos**: as duas curvas da direita quase se sobrepõem até 0,76, e o teste fica abaixo da
capacidade (32,3 por dia). O **recall** não. Fora da amostra, no treino, o modelo quase não
acha ataque com esse limiar (0,015). No teste ele acha 0,845 das janelas de ataque, porque
elas são quase todas exfiltração por DNS, que o modelo reconhece bem. Por cenário, com o
limiar da política:

| Cenário | Janelas | Janelas de ataque | Alarmes | Alarmes falsos | Recall | Precisão |
|:---|---:|---:|---:|---:|---:|---:|
| `harrison` | 19.284 | 13.088 | 11.478 | 137 | 0,867 | 0,988 |
| `wilson` | 13.801 | 376 | 259 | 218 | 0,109 | 0,158 |

No `wilson`, que tem um ataque sem exfiltração em massa, o modelo avisa só 1 de cada 9
janelas de ataque, e 84% dos seus alarmes são falsos (cerca de 36 por dia). É esse o
comportamento esperado numa rede nova, mais do que o número agregado do teste.

### A capacidade em incidentes

A capacidade de 50 é contada em **janelas** falsas. O notebook (seção 5) agrupa as janelas em
alarme seguidas do mesmo host, com até 30 minutos entre uma e outra, em **incidentes**, e
converte cada incidente em 75 minutos de investigação, a média relatada por uma pesquisa com
250 profissionais de segurança. Com o limiar de 0,76, a fila do teste tem **9,6 incidentes por
rede por dia**, 7,7 deles falsos: **11,9 horas de investigação, cerca de 1,5 analista por
rede**. A meta de recall de 0,90 é atingida com a capacidade de 100 (limiar de 0,64, recall de
0,904), ao custo de 16,1 incidentes e 2,5 analistas por rede.

![A fila em janelas e em incidentes, e o recall contra as horas de analista](imagens/avaliacao/capacidade_incidentes.png)

As referências públicas tornam a capacidade de 50 **plausível**: a maioria das organizações
recebe bem mais alertas por dia. Mas o número depende de quantos analistas o SOC põe em cada
rede, e o critério deveria ser contado em incidentes. A tabela completa, as referências e o
roteiro de perguntas para o SOC estão em
[Validação das metas](criterios-sucesso.md#validacao-das-metas).

### As fases do ataque

A pergunta do SOC é se **cada etapa do ataque gerou um aviso, e quanto tempo depois de
começar**. Com o limiar de 0,76, as 20 fases dos dois cenários de teste têm pelo menos uma
janela de ataque em alarme, com atraso mediano de 0 minuto. O AMiner, a base de comparação,
também dispara nas 20.

O ponto fraco é a exfiltração no `harrison`: dentro do intervalo de 121 minutos da fase em
`fases.csv`, só 1 janela entra em alarme, 113 minutos depois do início. As janelas de
exfiltração que o modelo acerta ficam antes desse intervalo, com o rótulo corrigido pelo
notebook 02 a partir do `evento`.

### O rótulo preciso

A `fase` marca como ataque tudo o que caiu no intervalo da fase, inclusive o ruído normal.
Contra o `evento` (janelas com algum evento de ataque rotulado), com o limiar da política:

| Verdade | Janelas de ataque | Recall | Precisão |
|:---|---:|---:|---:|
| `ataque` (pela fase, aproximado) | 13.464 | 0,845 | 0,970 |
| `ataque_evento` (pelo evento, preciso) | 12.705 | 0,895 | 0,969 |

Parte do que o modelo "perde" pela `fase` é ruído que caiu dentro da fase. Pelo evento o
recall chega a 0,895, ainda abaixo da meta de 0,90.

**Leitura consolidada.** Para o negócio:

- o modelo **cabe na capacidade do SOC** com o limiar de 0,76 e avisa todas as fases do
  teste, mas o recall de ataque depende de que ataque é: alto na exfiltração, baixo no resto.
  No `wilson` ele avisa 0,109 das janelas de ataque;
- ele **não nomeia bem a fase** sozinho: das 10 fases do ataque, só 3 têm recall de pelo
  menos 0,30. A fase prevista deve acompanhar o alarme como **sugestão** para o analista, e
  não como resposta;
- com só 2 cenários de teste, os intervalos de confiança são largos. A política foi escolhida
  num conjunto (o treino) em que o recall fica perto de zero, o que pede cautela antes de
  confiar no 0,845 do teste.

### Os outros objetivos do enunciado

O enunciado pede seis tarefas sobre a mesma base. A tarefa 1 (análise exploratória) está em
[Análise exploratória](analise-exploratoria.md). As demais, contra a forma de avaliar que o
próprio enunciado indica:

| Tarefa | Pergunta do SOC | Como avaliar (enunciado) | Resultado no teste | Situação |
|:---|:---|:---|:---|:---|
| 2. Classificação | em que fase do ataque estamos? | F1 macro e recall por fase | critérios da tabela anterior | parcial |
| 3. Predição | quantos alertas virão nos próximos 10 minutos? | MAE e RMSE contra o ingênuo (repetir o último bloco) | XGBoost com alvo em log: MAE 42,5 contra 54,8 do ingênuo (22,5% menor); RMSE 2.179,0 contra 2.609,6 (16,5% menor); R² 0,444 contra 0,203 | atendido |
| 3. Predição | quanto tempo falta para a próxima fase? | idem | não feito (o notebook 04-2 deixa como exercício) | não atendido |
| 4. Agrupamento | que alertas pertencem ao mesmo incidente? | silhueta, ARI contra as fases e comparação com o aecid-alert-aggregation | K-means com 8 grupos: silhueta 0,696; ARI com a fase 0,422 (0,212 no treino); comparação com o aecid-alert-aggregation não feita | parcial |
| 5. Detecção de anomalia | o que destoa do normal? | PR-AUC e tempo até o primeiro alarme; o AMiner é a base de comparação | autoencoder com limiar no percentil 99: PR-AUC (precisão média) 0,861 contra 0,409 do AMiner; ROC AUC 0,907 contra 0,487; precisão 0,978, revocação 0,476; 13,0 alarmes falsos por dia; 20 de 20 fases detectadas (o AMiner também detecta as 20) | atendido |
| 6. Aprendizado por reforço | quando isolar um servidor? | retorno médio, fases contidas antes da escalada, isolamentos desnecessários | bandit contextual (escolhido pela validação): retorno médio −24,2 contra +15 do classificador virado política e −10 da regra do nível do Wazuh; 12,2 fases contidas antes da escalada, mas a escalada se completa no `harrison` em 4 de 5 treinos; 4,8 isolamentos desnecessários (regra: 10) | parcial |

Na predição, o modelo prevê só os próximos 10 minutos; horizontes até 120 minutos são obtidos
encadeando as previsões, e o encadeamento também erra menos que o ingênuo (tabela em
[Implementação](implementacao.md#aplicacoes-streamlit)). Na detecção de anomalia, o ganho
sobre o AMiner está na ordenação (PR-AUC) e na precisão; a revocação de 0,476 diz que metade
das janelas de ataque não passa do limiar.

### Critérios não atendidos

| Critério | Causa | Natureza |
|:---|:---|:---|
| recall ≥ 0,30 em 6 das 10 fases (classificação) | as varreduras, a quebra de senha e as fases curtas (`webshell`, `shell_reverso`) têm alertas parecidos com a rotina quando vistas um minuto de cada vez, e as fases curtas têm poucas janelas no teste (2 de `parada_servico`, 5 de `webshell`, 5 de `shell_reverso`, 10 de `escalada_privilegio`) | restrição técnica (atributos) e limitação do dado |
| recall da classe ataque ≥ 0,90 com o limiar da política | com 50 alarmes falsos por dia, o modelo acha a exfiltração mas quase não acha as outras fases: 0,845 no teste, 0,109 no `wilson` e 0,015 fora da amostra no treino | restrição técnica (atributos) e limitação do dado |
| tempo até a próxima fase (tarefa 3) | o alvo não foi construído | mudança de escopo |
| comparação com o aecid-alert-aggregation (tarefa 4) | a ferramenta agrupa alertas, não janelas; a comparação não foi feita | mudança de escopo |
| agente de reforço acima das bases de comparação e contendo a escalada (tarefa 6) | o estado não diz em que ponto do ataque a rede está, e o agente aprende com 6 episódios, um deles (`santos`) com milhares de janelas de exfiltração que dominam a tabela; o bandit isola pouco, e o Q-learning com γ > 0 investiga demais | restrição técnica (estado e volume de episódios) |

O que destravaria cada um, e de quem depende:

- **recall por fase**: criar atributos de **sequência** (alertas dos últimos 5 a 15 minutos
  do host), voltando à preparação dos dados. Depende da equipe do projeto;
- **recall da fila de alarmes**: os mesmos atributos de sequência, que devem ajudar o modelo a
  separar as fases curtas da rotina. A meta de capacidade (50 alarmes falsos por rede por
  dia) é plausível pelas referências públicas, mas depende do SOC: com a capacidade de 100, o
  limiar desce para 0,64 e o recall chega a 0,904, acima da meta, com 2,5 analistas por rede;
- **tempo até a próxima fase**: montar o alvo com `fases_tratado.parquet` (segundos entre o
  fim do bloco e o início da próxima fase do mesmo cenário) e repetir a modelagem do
  notebook 04-2. Depende da equipe do projeto;
- **aecid-alert-aggregation**: rodar a ferramenta do AIT sobre os alertas e comparar os
  incidentes com os grupos do K-means. Depende da equipe do projeto;
- **aprendizado por reforço**: dar ao agente um estado com o andamento do ataque (por exemplo,
  quantos hosts da rede já tiveram P(ataque) alta na última hora), cobrar o isolamento por hora
  fora do ar e pesar os episódios para que o `santos` não domine o treino. Depende da equipe do
  projeto.

## Revisão do processo

Retrospectiva da condução, independente do resultado.

- **O que funcionou**: a divisão **por cenário** (6 de treino, 2 de teste) em todas as
  tarefas, com o teste guardado até o fim; a escolha de modelos só no treino, com validação
  "deixe um cenário de fora"; o pré-processador ajustado só no treino e gravado
  (`preprocessador_janelas.joblib`), o que permite repetir o mesmo caminho em produção; a
  conferência de que o modelo gravado reproduz o F1 macro do JSON (notebook 05, seção 1); a
  lógica reutilizável em `src/`, com testes em `tests/`, e os dados reproduzíveis por script.
- **O que atrasou**: a execução completa do notebook 05, com o retreino do modelo 6 vezes para
  escolher o limiar fora da amostra, ficou para o fim. A política de alarme, as figuras da
  avaliação e os intervalos de confiança por *bootstrap* só saíram em 11/12/2026, depois das
  outras páginas desta documentação.
- **O que foi esquecido**: as metas de sucesso foram propostas no notebook 05, e não antes da
  modelagem; elas foram confrontadas com referências públicas, mas ainda não com o SOC. A
  capacidade de 50 alarmes falsos por rede por dia era contada em janelas, e só a validação
  mostrou que ela equivale a 9,6 incidentes e 1,5 analista por rede por dia. A segunda pergunta da tarefa 3 ficou de fora, e a tarefa 6
  foi feita por último, depois da avaliação da classificação.

Respostas às perguntas de revisão:

- **conclusão apoiada em dado não conferido?** As métricas de teste vêm dos JSON gravados
  pela modelagem e da execução completa do notebook 05, que reproduz o F1 macro gravado e
  grava os critérios em `models/politica_alarme.json`.
- **decisões registradas?** Sim: nos notebooks (células de texto), nas páginas desta
  documentação e nos JSON de métricas, que guardam hiperparâmetros e resultados.
- **dá para reproduzir a partir do repositório?** Sim, com uma ressalva: dados e modelos não
  são versionados (`data/` e `models/` estão no `.gitignore`). É preciso gerar a base com
  `uv run python -m src.data.download` e rodar os notebooks 02 a 05 na ordem.
- **dados pessoais e sigilosos?** A base é pública (CC BY 4.0) e vem de redes de teste com
  usuários simulados; não há dado pessoal real.

Limitações que pesam nos resultados:

- **só 2 cenários de teste**: um terceiro cenário poderia mudar a conclusão; é limite do dado
  (8 cenários no total);
- **rótulo aproximado**: a `fase` marca como ataque o ruído normal que cai no intervalo da
  fase; parte do erro medido é do rótulo;
- **a exfiltração domina** as janelas de ataque do teste, quase todas no `harrison`;
- **fases com poucas janelas** no teste (de 2 a 11 janelas nas fases curtas e na varredura
  do WordPress, contra 12.910 da exfiltração): o recall delas muda muito com uma única
  janela, para qualquer modelo.

## Próximas etapas

Decisão sobre o destino do projeto, com base nas duas seções anteriores.

!!! info "Decisão"
    - [ ] **Implantar**: ainda não. A regra do notebook 05 é implantar a fila de
      priorização se os critérios 3, 4 e 5 passarem, e o critério 3 (recall de ataque
      ≥ 0,90) não passou: 0,845 no teste e 0,109 no `wilson`.
    - [x] **Iterar**: é a decisão gravada em `models/politica_alarme.json`. Voltar à
      preparação dos dados para os atributos de sequência e rever a capacidade com o SOC. O
      serviço de classificação e os apps Streamlit (ver [Implementação](implementacao.md))
      ficam como protótipo, já com o limiar de 0,76.
    - [ ] **Encerrar**: não. Há resultado útil para o SOC (fila binária, predição e anomalia
      acima das bases de comparação) e há caminho claro para melhorar.

| Ação | Responsável | Prazo |
|:---|:---|:---|
| confirmar as metas e a capacidade com o SOC, em incidentes ou analistas por rede, usando o [roteiro](criterios-sucesso.md#roteiro-para-o-soc) | equipe do projeto, com o SOC | antes de implantar |
| criar atributos de sequência e refazer a classificação (notebooks 03 e 04-1) | equipe do projeto | próxima iteração |
| melhorar o estado e o custo de isolamento do ambiente de reforço e treinar de novo o agente (tarefa 6) | equipe do projeto | próxima iteração |
| modelar o tempo até a próxima fase (tarefa 3) e comparar o agrupamento com o aecid-alert-aggregation (tarefa 4) | equipe do projeto | próxima iteração |
| monitorar o serviço em produção e retreinar quando chegar um cenário rotulado novo | quem mantém o modelo | depois da implantação |
