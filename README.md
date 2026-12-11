# Alertas de intrusão com aprendizado de máquina: AIT Alert Data Set

Um centro de operações de segurança (SOC) recebe milhares de alertas por dia de três sistemas
de detecção de intrusão (IDS), e cerca de um terço deles são falsos positivos. Este projeto usa
o [AIT Alert Data Set](https://github.com/ait-aecid/alert-data-set) (AIT-ADS) para responder,
com aprendizado de máquina, às perguntas que o analista faz diante dessa fila:

- **Em que fase do ataque estamos?** (classificação)
- **Quantos alertas virão nos próximos minutos?** (predição)
- **Que alertas pertencem ao mesmo comportamento?** (agrupamento)
- **O que destoa do normal da rede?** (detecção de anomalia)
- **Quando vale a pena isolar um servidor?** (aprendizado por reforço)

A base tem 2.655.821 alertas do Wazuh, do Suricata e do AMiner, registrados em 8 redes
corporativas simuladas (os *cenários*) que sofrem o mesmo ataque em várias etapas: varredura,
exploração do WordPress, quebra de senha, *shell* reverso, escalada de privilégio e
exfiltração de dados por DNS. Cada alerta traz a fase do ataque em que caiu, ou
`falso_positivo`. O trabalho segue o CRISP-DM e o enunciado em
[`references/Base-integradora-AIT-ADS.pdf`](references/Base-integradora-AIT-ADS.pdf).

A documentação completa, uma página por etapa do CRISP-DM, está em [`docs/`](docs/) e é
servida com `uv run invoke docs`.

## Objetivos e resultados-chave

Todas as tarefas usam a mesma unidade, a **janela de 1 minuto por host**, e a mesma divisão:
**treino em 6 cenários e teste em 2** (`wilson` e `harrison`), sem nunca misturar alertas do
mesmo cenário entre treino e teste. Os números abaixo são do teste.

| Tarefa | Objetivo | Modelo vencedor | Resultado no teste |
|:---|:---|:---|:---|
| 1. Análise exploratória | Entender como os alertas se distribuem no tempo, por host e por tipo | — | Achados que viraram hipóteses para as tarefas 2 a 5 |
| 2. Classificação | Dizer se a janela é falso positivo ou de qual das 10 fases do ataque | Floresta aleatória | F1 macro de 0,38; recall de 0,96 no falso positivo e de 0,93 na exfiltração por DNS |
| 3. Predição | Prever quantos alertas o host gera nos próximos 10 minutos | XGBoost com alvo em log | MAE de 42,5 alertas por bloco, contra 54,8 do ingênuo (repetir o bloco atual): 22% menor |
| 4. Agrupamento | Agrupar janelas de comportamento parecido, sem usar os rótulos | K-means com 8 grupos | Silhueta de 0,70; ARI de 0,42 contra as fases |
| 5. Detecção de anomalia | Apontar janelas fora do normal, treinando só com o normal | Autoencoder com limiar no percentil 99 | PR-AUC de 0,86, contra 0,41 do AMiner; precisão de 0,98; as 20 fases de ataque do teste disparam pelo menos um alarme |
| 6. Aprendizado por reforço | Decidir entre observar, investigar ou isolar um servidor | Bandit contextual (Q-learning tabular com γ = 0), escolhido pela validação | Retorno médio de −24,2, abaixo das duas bases do enunciado: o classificador da tarefa 2 virado política (+15) e a regra do nível do Wazuh (−10); nunca agir dá −40 e o oráculo, +75 |

A classificação acerta bem o que é volumoso ou muito característico (falso positivo,
exfiltração, parada de serviço), mas erra a maior parte das fases curtas; por isso o F1 macro
fica em 0,38 enquanto a acurácia passa de 0,93. Como fila de alarmes, com o limiar
P(ataque) ≥ 0,76 da política do notebook 05, ela fica em 32,3 alarmes falsos por rede por dia e
acha 0,845 das janelas de ataque do teste (0,109 no `wilson`). Agrupados por host, esses alarmes
são 9,6 incidentes por rede por dia, cerca de 1,5 analista; a capacidade foi validada com
referências públicas, mas ainda precisa ser confirmada por um SOC. A avaliação decide **iterar**
antes de implantar. No reforço, o agente aprendido isola pouco e deixa a escalada de privilégio
se completar no `harrison`; a melhor política para o SOC é o próprio classificador com limiar de
0,9. Os detalhes estão em
[`docs/modelagem.md`](docs/modelagem.md) e [`docs/avaliacao.md`](docs/avaliacao.md).

## Conteúdo

| Notebook | O que faz | Gera |
|:---|:---|:---|
| [`00-dicionario-dados`](notebooks/00-dicionario-dados.ipynb) | Dicionário de dados da base traduzida e escalas ordinais | `data/processed/dicionario.csv`, `escala.csv` |
| [`01-analise-exploratoria`](notebooks/01-analise-exploratoria.ipynb) | Tarefa 1: os cinco tipos de dados, análises uni, bi e multivariadas | figuras em `docs/imagens/eda/`, tabelas em `docs/tabelas/eda/` |
| [`02-ajustes-dados`](notebooks/02-ajustes-dados.ipynb) | Limpeza e tratamento dos alertas e das fases | `data/processed/alertas_tratado.parquet`, `fases_tratado.parquet` |
| [`03-preparacao`](notebooks/03-preparacao.ipynb) | Janelas de 1 minuto por host, divisão por cenário e pré-processador | `janelas_1min_host*.parquet`, `split_cenarios.json`, `models/preprocessador_janelas.joblib` |
| [`04-1-modelagem-classificacao`](notebooks/04-1-modelagem-classificacao.ipynb) | Tarefa 2: fase do ataque da janela | `models/classificacao_fase.joblib` |
| [`04-2-modelagem-regressao`](notebooks/04-2-modelagem-regressao.ipynb) | Tarefa 3: alertas nos próximos 10 minutos (blocos de 10 min por host) | `models/regressao_alertas_10min.joblib` |
| [`04-3-modelagem-clusterizacao`](notebooks/04-3-modelagem-clusterizacao.ipynb) | Tarefa 4: agrupamento das janelas | `models/agrupamento_janelas.joblib` |
| [`04-4-modelagem-deteccao-anomalia`](notebooks/04-4-modelagem-deteccao-anomalia.ipynb) | Tarefa 5: detecção de anomalia | `models/anomalia_janelas.joblib` |
| [`04-5-modelagem-reforco`](notebooks/04-5-modelagem-reforco.ipynb) | Tarefa 6: ambiente do SOC, bases de comparação e agente de Q-learning | `models/politica_reforco.joblib` |
| [`05-avaliacao`](notebooks/05-avaliacao.ipynb) | Avaliação final contra os objetivos de negócio e política de alarme | `models/politica_alarme.json`, figuras em `docs/imagens/avaliacao/` |
| [`06-implantacao`](notebooks/06-implantacao.ipynb) | Serviço de classificação em lote e monitoramento | figuras em `docs/imagens/implantacao/` |

Cada notebook de modelagem grava também um resumo `models/metricas_*.json`. A lógica
reutilizável fica em `src/`: download e montagem das janelas em `src/data/`, peças dos
modelos em `src/model/` e a implantação em `src/deployment/`.

### Aplicações

- **Apps Streamlit** (`src/deployment/app.py`): um app por modelo vencedor, com os campos
  que o modelo usa, o botão **Realizar predição** e a saída. Uma caixa opcional preenche o
  formulário com um caso real dos cenários de teste. No app de regressão dá para escolher
  prever de 10 a 120 minutos à frente.
- **Classificador em lote** (`src/deployment/classificador.py`): recebe um CSV de alertas
  brutos, sem rótulos, e devolve a fila de janelas ordenada pela probabilidade de ataque.

## Utilização

O projeto usa o [uv](https://docs.astral.sh/uv/) para o ambiente e as dependências. A versão
do Python está fixada em [`.python-version`](.python-version) (3.12).

```bash
# Criar o ambiente e instalar as dependências (usa o uv.lock)
uv sync

# Instalar os hooks de pre-commit (ruff + nbstripout)
uv run pre-commit install

# Listar as tarefas do projeto
uv run invoke --list
```

### Reproduzir o projeto

Dados, modelos e as figuras da documentação não são versionados: todos são gerados pelo
código, nesta ordem.

1. **Baixar a base** (cerca de 30 s). O script baixa os alertas e as janelas das fases,
   traduz tudo para pt-BR e grava `data/raw/alertas.csv` (2.655.821 alertas, cerca de
   384 MB) e `data/raw/fases.csv`. Use `--force` para baixar de novo.

    ```bash
    uv run python -m src.data.download
    ```

2. **Executar os notebooks em ordem**, de `00` a `06`. Um comando roda todos, na sequência
   do CRISP-DM (cerca de 40 minutos na execução completa):

    ```bash
    uv run invoke notebooks                # execução completa: grava models/ e docs/imagens/
    uv run invoke notebooks --rapido       # modo rápido: confere que tudo roda, sem gravar
    uv run invoke notebooks --desde 04-1   # continua a partir de um notebook
    uv run invoke notebooks --ate 03       # para num notebook (aqui, até a preparação)
    ```

    Os notebooks de modelagem têm um modo rápido (`RAPIDO = True`) para conferir que tudo
    roda; só a execução completa (`RAPIDO = False`) grava os modelos em `models/` e as figuras
    em `docs/imagens/`. O comando troca o `RAPIDO` só na memória (os arquivos do repositório
    não mudam), grava as cópias executadas em `reports/notebooks/`, para no primeiro erro e
    baixa a base antes, se ela ainda não existir. Para abrir um notebook e rodar à mão, use
    `uv run invoke lab` (JupyterLab).

3. **Usar os resultados**:

    ```bash
    uv run invoke app      # os quatro apps Streamlit, um por página
    uv run invoke docs     # a documentação em http://127.0.0.1:8000
    uv run python -m src.deployment.classificador entrada.csv saida.csv
    ```

    Para abrir um app só: `uv run invoke app-classificacao`, `app-regressao`,
    `app-agrupamento` ou `app-anomalia`. Se faltar um modelo, o app indica qual notebook o gera.

### Outras tarefas

```bash
uv run invoke notebooks  # todos os notebooks, de 00 a 06 (--rapido, --desde, --ate)
uv run invoke test     # testes com o pytest
uv run invoke lint     # verificação com o ruff
uv run invoke fmt      # formatação com o ruff
uv run invoke build    # site estático da documentação em site/
uv add <pacote>        # nova dependência (use --group dev ou --group docs se for o caso)
```

## Dados

- **Fonte**: [AIT Alert Data Set](https://github.com/ait-aecid/alert-data-set), do AIT
  Austrian Institute of Technology (Landauer, Skopik e Wurzenberger, CSET 2024). Janelas das
  fases no Zenodo, DOI [10.5281/zenodo.8263181](https://doi.org/10.5281/zenodo.8263181).
- **Licença dos dados**: CC BY 4.0.
- **Colunas** de `alertas.csv`: `cenario`, `tempo` (epoch em s, UTC), `ids`, `codigo`
  (75 tipos), `descricao`, `host` (29), `ip`, `nivel_wazuh` (0 a 15, maior = mais grave),
  `severidade_suricata` (1 a 3, 1 = mais grave), `fase` (11 classes) e `evento`. O
  dicionário completo está em [`docs/fonte-dados.md`](docs/fonte-dados.md).

## Desenvolvedores

- [Aislan Freitas](https://github.com/aislansf)

## Organização de diretórios

```
.
├── .github/                # Templates de issues/PRs e CODEOWNERS
├── data/                   # Dados (não versionados; gerados pelo código)
│   ├── external/           # Dados de terceiros que não são a base principal
│   ├── processed/          # Alertas tratados, janelas, blocos, split por cenário
│   └── raw/                # alertas.csv e fases.csv, gravados só por src/data/download.py
├── docs/                   # Documentação do MkDocs, uma página por etapa do CRISP-DM
│   ├── imagens/            # Figuras geradas pelos notebooks (eda, modelagem, implantação)
│   └── tabelas/            # Tabelas geradas pela análise exploratória
├── models/                 # Modelos treinados (.joblib) e resumos (metricas_*.json)
├── notebooks/              # Notebooks de 00 a 06, na ordem do CRISP-DM
├── references/             # Enunciado da base integradora
├── reports/                # Relatórios avulsos
│   └── figures/            # Figuras dos relatórios
├── src/
│   ├── data/               # Download, janelas de 1 min e blocos de 10 min
│   ├── deployment/         # Apps Streamlit, classificador em lote e monitoramento
│   └── model/              # Classificação, regressão, agrupamento, anomalia, reforço e fila de alarmes
├── tests/                  # Testes do pytest, espelhando src/
├── .pre-commit-config.yaml # Hooks de qualidade (ruff, nbstripout)
├── .python-version         # Versão do Python usada pelo uv
├── LICENSE                 # Licença do projeto
├── mkdocs.yml              # Configuração do site de documentação
├── pyproject.toml          # Dependências
├── uv.lock                 # Versões exatas das dependências
├── README.md               # Este arquivo
└── tasks.py                # Tarefas do invoke
```
