# Entendimento de negócio

## O problema do SOC

Um SOC (*Security Operations Center*, centro de operações de segurança) de uma pequena empresa
monitora servidores web, de e-mail, DNS, firewall e compartilhamento de arquivos. Ele recebe os
alertas de três sistemas de detecção de intrusão (IDS): **Wazuh**, **Suricata** e **AMiner**.
O volume é alto e boa parte dos alertas é falsa: na base usada pelo projeto, 33,56% dos
alertas são falsos positivos, gerados pela atividade normal dos usuários.

O enunciado do projeto (`references/Base-integradora-AIT-ADS.pdf`) resume a dor do SOC em
cinco perguntas, que guiam todo o trabalho:

1. em que **fase do ataque** a rede está agora?
2. **quantos alertas** vão chegar nos próximos minutos?
3. quais alertas pertencem ao **mesmo incidente**?
4. o que **destoa do normal** da rede, antes de alguém rotular?
5. **quando vale a pena isolar** um servidor?

Para responder, o projeto usa o **AIT Alert Data Set (AIT-ADS)**, do AIT Austrian Institute of
Technology (licença CC BY 4.0): 2.655.821 alertas registrados em 8 redes simuladas
(os **cenários**). Em cada rede, um atacante executa a mesma cadeia: varredura, exploração do
WordPress, quebra de senha, shell reverso, escalada de privilégio e exfiltração de dados por
DNS. Cada alerta vem rotulado com a fase do ataque (ou `falso_positivo`). Os detalhes da base
estão em [Fonte dos dados](fonte-dados.md).

![Linha do tempo dos alertas em cada cenário](imagens/eda/univariada-temporal-linha-do-tempo-cenarios.png)

## Objetivos de negócio

| # | Pergunta do SOC | Objetivo de negócio | Quem usa |
|:-:|:---|:---|:---|
| 1 | Como os alertas se comportam e o que muda quando o ataque começa? | Conhecer o fluxo de alertas para definir o que vale modelar | equipe do projeto e do SOC |
| 2 | Em que fase do ataque estamos? | Priorizar a fila de alertas e dizer ao analista qual etapa do ataque ele está vendo | analista do SOC |
| 3 | Quantos alertas virão? | Antecipar picos de volume para dimensionar a equipe de triagem | coordenação do SOC |
| 4 | Que alertas pertencem ao mesmo incidente? | Juntar alertas parecidos para o analista tratar um incidente, não mil alertas | analista do SOC |
| 5 | O que destoa do normal? | Avisar de comportamento estranho sem depender de rótulo, inclusive de ataques novos | analista do SOC |
| 6 | Quando isolar um servidor? | Conter o ataque sem parar a empresa à toa | coordenação do SOC |

O ganho esperado é **menos tempo gasto com falsos positivos** e **menos etapas do ataque
passando sem aviso**. Os critérios usados para dizer se cada objetivo foi atingido estão em
[Critérios de sucesso](criterios-sucesso.md).

## Avaliar a situação

### Recursos

| Recurso | Situação |
|:---|:---|
| Dados | AIT-ADS, público e sem cadastro. Os alertas rotulados vêm do repositório `ait-aecid/alert-data-set` (CSV) e as janelas das fases do Zenodo (`labels.csv`, DOI 10.5281/zenodo.8263181). O script `src/data/download.py` baixa, traduz para pt-BR e grava `data/raw/alertas.csv` e `data/raw/fases.csv` |
| Computação | Computador pessoal. A base inteira cabe em memória (cerca de 384 MB em CSV); nenhuma etapa precisou de nuvem ou GPU |
| Software | Somente ferramentas livres (lista em [Requisitos técnicos](#requisitos-tecnicos)) |
| Pessoas | Equipe do projeto da disciplina. Não houve especialista de um SOC real disponível: o papel do SOC foi assumido a partir do enunciado |
| Orçamento | Não há custo financeiro: dados, bibliotecas e hospedagem da documentação são gratuitos |

### Requisitos do projeto

#### Necessidades de negócio

- Reduzir o tempo que o analista gasta com falsos positivos, pondo no topo da fila as janelas
  mais suspeitas.
- Ser avisado de **cada etapa** do ataque o quanto antes, e não só da etapa mais barulhenta.
- Ter números que valham para **redes novas**, e não só para as redes vistas no treino.

#### Requisitos funcionais

- Receber alertas brutos dos três IDS e montar as mesmas janelas usadas no treino.
- Para cada janela de 1 minuto de cada host: devolver a fase provável, a probabilidade de
  ataque, o grupo de comportamento e o score de anomalia.
- Para cada bloco de 10 minutos de cada host: prever quantos alertas virão no bloco seguinte.
- Disponibilizar os modelos numa interface simples para o analista. Isso foi feito com uma
  aplicação Streamlit (`src/deployment/app.py`, uma página por modelo), descrita em
  [Implementação](implementacao.md).

#### Requisitos técnicos

| Ferramenta | Uso no projeto |
|:---|:---|
| :simple-github: Git e GitHub | Controle de versões; pre-commit com ruff (lint e formatação) e nbstripout (remove saídas dos notebooks) |
| :simple-python: Python 3.12 | Linguagem de todo o projeto |
| :simple-uv: uv | Gerência do Python e das dependências (`pyproject.toml` e `uv.lock`) |
| :simple-jupyter: JupyterLab | Notebooks de cada etapa do CRISP-DM, em `notebooks/` |
| :material-bookshelf: Bibliotecas de dados | pandas, NumPy, Matplotlib, seaborn, prince, UMAP, rapidfuzz |
| :material-brain: Bibliotecas de modelos | scikit-learn, XGBoost, LightGBM, CatBoost |
| :simple-streamlit: Streamlit | Aplicação com os quatro modelos vencedores |
| :material-book-open-variant: MkDocs Material | Esta documentação |
| :material-console: invoke | Tarefas do dia a dia (`uv run invoke app`, `lint`, `test`, `docs`) |
| :material-test-tube: pytest | Testes da lógica reutilizável de `src/`, em `tests/` |

#### Requisitos de dados

- **Unidade de trabalho**: janela de 1 minuto por host, com contagens por tipo de alerta,
  severidade e intervalo entre alertas. São 80.731 janelas. A predição de volume usa blocos
  de 10 minutos por host (67.778 blocos).
- **Divisão por cenário**: treino em 6 cenários (`santos`, `fox`, `wardbeck`,
  `russellmitchell`, `shaw`, `wheeler`) e teste em 2 (`wilson`, `harrison`), os dois com
  gravação mais recente (`data/processed/split_cenarios.json`). Nenhum alerta de um cenário
  aparece nos dois lados. São 47.646 janelas de treino e 33.085 de teste.
- **Rótulos**: `fase` (11 classes: 10 fases do ataque e `falso_positivo`) e `evento` (mais
  preciso, mas só existe para parte dos alertas). Os rótulos ficam fora do agrupamento e do
  treino da detecção de anomalias.
- **Reprodutibilidade**: nada é versionado em `data/`. Todo dado sai de um script
  (`src/data/download.py`, `janelas.py`, `blocos.py`) ou de um notebook numerado, e
  `data/raw/` não é alterado à mão.

### Riscos e limitações

| Risco ou limitação | Efeito | Como o projeto tratou |
|:---|:---|:---|
| **Rótulo `fase` aproximado**: marca tudo o que caiu no intervalo da fase, inclusive ruído normal | Parte do "erro" medido é do rótulo, não do modelo | O notebook 02 corrige os alertas de exfiltração por DNS rotulados como falso positivo, usando o `evento`; a avaliação (notebook 05) compara o modelo também contra o `evento` |
| **Classes muito desbalanceadas**: a enumeração de diretórios web tem 63,67% dos alertas; `parada_servico`, `shell_reverso` e `webshell` ficam abaixo de 0,01% | A acurácia fica alta mesmo com um modelo inútil | Métricas por classe: F1 macro e recall por fase |
| **A ordem das fases varia**: a varredura do WordPress e a enumeração de diretórios trocam de ordem entre cenários, e o `wheeler` não tem a fase `quebra_senha` | A "fase na cadeia" é uma convenção, não uma ordem fixa | A fase é tratada como classe nominal, não como sequência |
| **Exfiltração fora de ordem**: em 6 dos 8 cenários, a exfiltração por DNS e a parada de serviço começam de 17,5 a 62,0 horas antes da varredura de rede | Modelos que supõem uma cadeia cronológica erram | Cada janela é classificada sozinha, sem supor ordem |
| **Vazamento entre cenários**: embaralhar alertas põe o mesmo ataque no treino e no teste | Resultado inflado, que não se repete numa rede nova | Divisão 6 + 2 por cenário em todas as tarefas, e validação "deixe um cenário de fora" no treino |
| **Só 2 cenários de teste** | Os números do teste variam muito com um host a mais ou a menos | Resultados por cenário e por fase, além do total |
| **Ambiente simulado**: redes, usuários e ataque foram gerados em laboratório, sem defesa ativa | O desempenho numa rede real pode ser outro | Monitoramento previsto na implantação (volume, tipos de alerta novos, PSI) |
| **Severidades em escalas opostas**: `nivel_wazuh` (maior = mais grave) e `severidade_suricata` (1 = mais grave) | Somar ou comparar as duas daria um número sem sentido | As duas entram como variáveis separadas |

### Custos e benefícios

O projeto não tem custo financeiro direto. O custo está no tempo do analista: cada alarme falso
é uma investigação perdida, e cada etapa do ataque sem aviso é tempo a mais para o atacante.
Por isso os modelos são avaliados pelos dois lados: quantas etapas do ataque são avisadas e
quantos alarmes falsos por dia o SOC recebe. O enunciado não traz custos em reais nem metas
do SOC; os números usados para comparar estão em [Critérios de sucesso](criterios-sucesso.md).

## Objetivos de mineração de dados

As seis tarefas do enunciado usam a mesma tabela de janelas; só muda o alvo.

| Tarefa | Pergunta | Tipo | Alvo e unidade | Como avaliar (enunciado) | Situação |
|:-:|:---|:---|:---|:---|:---|
| 1 | Como os alertas se distribuem no tempo, por host e por tipo? | análise exploratória | alertas, sem alvo | gráficos e achados que viram hipóteses | feita (notebook 01) |
| 2 | Esta janela é falso positivo ou de qual fase? | classificação supervisionada | `fase` (11 classes), janela de 1 min por host | F1 macro, recall por fase, matriz de confusão | feita (notebook 04-1); vencedor: floresta aleatória |
| 3 | Quantos alertas virão nos próximos 10 minutos? | regressão supervisionada | alertas do bloco seguinte, bloco de 10 min por host | MAE e RMSE contra o ingênuo (repetir o bloco atual) | feita (notebook 04-2); vencedor: XGBoost com alvo em log. A segunda pergunta da tarefa (tempo até a próxima fase) não foi feita |
| 4 | Sem rótulos, quais janelas pertencem ao mesmo incidente? | agrupamento não supervisionado | sem alvo, janela de 1 min por host | silhueta e ARI contra as fases | feita (notebook 04-3); vencedor: K-means com k = 8 |
| 5 | O que destoa do normal da rede? | detecção de anomalias | treino só com janelas normais | PR-AUC e tempo até o primeiro alarme, contra o AMiner | feita (notebook 04-4); vencedor: autoencoder |
| 6 | Em cada janela, observar, investigar ou isolar o servidor? | aprendizado por reforço | política de ação por janela | retorno médio, fases contidas, isolamentos desnecessários | feita (notebook 04-5); o agente aprendido (bandit contextual) fica abaixo das bases de comparação |

!!! warning "Tarefa 6: o agente não supera as regras"
    A base não traz ações nem recompensas, então o ambiente do SOC (episódios, ações,
    recompensas) foi construído pela equipe, seguindo o enunciado. O agente aprendido fica
    abaixo das duas bases de comparação no teste. Para a pergunta "quando vale a pena isolar um
    servidor?", a melhor resposta encontrada é o classificador da tarefa 2 com limiar de 0,9
    (ver [Modelagem](modelagem.md#tarefa-6-aprendizado-por-reforco)).

## Plano do projeto

O projeto segue o CRISP-DM (ver [Metodologia](metodologia.md)). Cada etapa tem um notebook
numerado, e a lógica reutilizável fica em `src/`.

| Etapa do CRISP-DM | Notebook ou código | Saída principal |
|:---|:---|:---|
| Entendimento do negócio | esta página e [Critérios de sucesso](criterios-sucesso.md) | objetivos e critérios |
| Entendimento dos dados | `src/data/download.py`, `00-dicionario-dados.ipynb`, `01-analise-exploratoria.ipynb` | `data/raw/`, dicionário de dados, figuras em `docs/imagens/eda/` |
| Preparação dos dados | `02-ajustes-dados.ipynb`, `03-preparacao.ipynb`, `src/data/janelas.py`, `src/data/blocos.py` | `alertas_tratado.parquet`, janelas de 1 min, blocos de 10 min, `split_cenarios.json`, pré-processador |
| Modelagem | `04-1` (classificação), `04-2` (regressão), `04-3` (agrupamento), `04-4` (anomalia), `04-5` (reforço), `src/model/` | modelos e métricas em `models/` |
| Avaliação | `05-avaliacao.ipynb` | confronto com os critérios e decisão |
| Implantação | `06-implantacao.ipynb`, `src/deployment/` | serviço de classificação, monitoramento e aplicação Streamlit |

O andamento de cada item está em [Status do projeto](status.md).
