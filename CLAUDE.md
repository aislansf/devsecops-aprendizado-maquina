# CLAUDE.md

Projeto de ciência de dados (CRISP-DM) sobre o **AIT Alert Data Set (AIT-ADS)**: 2.655.821
alertas de três IDS (Wazuh, Suricata, AMiner) em 8 redes atacadas por um ataque em várias
etapas. O enunciado completo está em `references/Base-integradora-AIT-ADS.pdf`.

## Onde cada arquivo deve ficar

Antes de criar qualquer arquivo, coloque-o na pasta certa segundo a tabela abaixo. Não crie
pastas novas na raiz sem necessidade.

| Pasta | O que vai nela | Exemplos |
|---|---|---|
| `.github/` | Templates de issues/PRs e CODEOWNERS | `PULL_REQUEST_TEMPLATE.md` |
| `data/raw/` | Base gerada por `src/data/download.py` (já traduzida), **imutável**: só o script grava aqui | `alertas.csv`, `fases.csv` |
| `data/external/` | Dados de terceiros que não são a base principal (ex.: UWF-ZeekData22, tabelas de apoio, mapeamento MITRE) | `mitre_tactics.csv` |
| `data/processed/` | Saídas de limpeza e preparação: tabelas de janelas, features, splits treino/teste | `janelas_1min_host.parquet`, `split_cenarios.json` |
| `docs/` | Documentação publicada com o MkDocs, uma página por etapa do CRISP-DM | `fonte-dados.md`, `modelagem.md` |
| `docs/imagens/` | Imagens referenciadas pelas páginas do MkDocs | `docs/imagens/eda/volume_por_hora.png` |
| `models/` | Modelos treinados e serializados, predições e resumos de modelos | `rf_time_label.joblib`, `metricas_rf.json` |
| `notebooks/` | Notebooks Jupyter de cada passo do projeto | `02-ajustes-dados.ipynb` |
| `references/` | Dicionários de dados, artigos, manuais e material exploratório | PDF do enunciado, artigo CSET 2024 |
| `reports/` | Análises geradas (HTML, LaTeX, PDF) | `relatorio_eda.html` |
| `reports/figures/` | Figuras usadas nos relatórios | `matriz_confusao.png` |
| `src/data/` | Código de download e processamento de dados | `download.py`, `janelas.py` |
| `src/model/` | Código de modelagem: treino, avaliação, ambiente de reforço | `classificacao.py`, `ambiente_soc.py` |
| `src/deployment/` | Código de implantação do modelo (app Streamlit) | `app.py` |
| `tests/` | Testes automatizados do pytest, espelhando a estrutura de `src/` | `test_janelas.py` |

Arquivos da raiz (não crie outros sem motivo): `pyproject.toml` e `uv.lock` (dependências,
gerenciadas com `uv add`), `tasks.py` (tarefas do invoke), `mkdocs.yml`,
`.pre-commit-config.yaml`, `.python-version`, `README.md`, `LICENSE`.

### Regras práticas

- **Lógica reutilizável vai para `src/`**, não fica só no notebook. Notebooks importam de
  `src` (`from src.data.janelas import ...`) e servem para explorar e narrar.
- **Notebooks** são numerados pela ordem do CRISP-DM: `00-dicionario-dados.ipynb`,
  `01-analise-exploratoria.ipynb`, `02-ajustes-dados.ipynb` (gera
  `data/processed/alertas_tratado.parquet`, a base que as tarefas seguintes usam),
  `03-...` em diante para as tarefas. Saídas são removidas pelo `nbstripout` no pre-commit.
- **Figuras**: as da documentação vão em `docs/imagens/<etapa>/`; as de relatórios avulsos
  em `reports/figures/`. Gere-as por código, nunca salve manualmente.
- **Dados não são versionados**: `data/raw/`, `data/processed/` e `data/external/` estão no
  `.gitignore` (só os `.gitkeep` entram). Todo dado precisa ser reproduzível por um script em
  `src/data/`.
- **Nada em `data/raw/` é alterado à mão.** Só o `src/data/download.py` grava lá. Qualquer
  outra transformação lê de `raw/` e grava em `processed/`. Prefira Parquet para tabelas
  processadas grandes.
- **Testes** novos para funções de `src/` vão em `tests/test_<modulo>.py`.
- Código em Python 3.12, formatado pelo ruff (linha de 100 colunas): `uv run invoke lint`.

## Dados: AIT-ADS em `data/raw/`

Gere com o comando abaixo (cerca de 30 s; use `--force` para refazer):

```bash
uv run python -m src.data.download
```

O script baixa os alertas rotulados (CSV, repositório `ait-aecid/alert-data-set`) e as
janelas das fases (`labels.csv`, Zenodo, DOI 10.5281/zenodo.8263181), traduz para pt-BR e
grava só dois arquivos. A versão JSON da base (`ait_ads.zip`) **não é usada**: a única
informação dela que interessa às tarefas é a severidade, que é fixa por tipo de alerta e
está gravada como tabela no próprio script. Licença dos dados: CC BY 4.0.

**`alertas.csv`**: 2.655.821 alertas (~384 MB), um por linha, ordenados por cenário e tempo.

| Coluna | Original | Conteúdo |
|---|---|---|
| `cenario` | nome do arquivo | `fox`, `harrison`, `russellmitchell`, `santos`, `shaw`, `wardbeck`, `wheeler`, `wilson` |
| `tempo` | `time` | Instante do alerta em epoch (s, UTC) |
| `ids` | prefixo de `name` | `Wazuh` (2.293.628), `Suricata` (306.635) ou `AMiner` (55.558) |
| `codigo` | `short` | Código do tipo de alerta (75 valores), ex.: `W-Acc-400` |
| `descricao` | `name` | Descrição em pt-BR, sem o prefixo do IDS (93 valores) |
| `host` | `host` | Máquina que gerou o alerta (29 valores) |
| `ip` | `ip` | IP da máquina |
| `nivel_wazuh` | `rule.level` (JSON) | 0–15, maior = mais grave. Wazuh e Suricata (este sempre 3); vazio no AMiner |
| `severidade_suricata` | `alert.severity` (JSON) | 1–3, **1 = mais grave**. Só nos alertas do Suricata |
| `fase` | `time_label` | Fase do ataque ou `falso_positivo` (11 classes) |
| `evento` | `event_label` | Evento do ataque, mais preciso que `fase`; `sem_rotulo` quando não há |

**`fases.csv`**: janelas das fases do ataque, uma linha por cenário e fase: `cenario`,
`fase`, `inicio`, `fim` (epoch, s).

### Correspondência das fases (o PDF usa os nomes originais)

| Original | pt-BR |
|---|---|
| `false_positive` | `falso_positivo` |
| `network_scans` | `varredura_rede` |
| `service_scans` | `varredura_servicos` |
| `dirb` | `enumeracao_diretorios_web` |
| `wpscan` | `varredura_wordpress` |
| `cracking` | `quebra_senha` |
| `webshell` | `webshell` |
| `reverse_shell` | `shell_reverso` |
| `privilege_escalation` | `escalada_privilegio` |
| `service_stop` | `parada_servico` |
| `dnsteal` | `exfiltracao_dns` |

### Cuidados metodológicos (do enunciado)

- **Divida por cenário** (6 treino + 2 teste) em todas as tarefas; nunca embaralhe alertas
  do mesmo cenário entre treino e teste.
- Unidade de trabalho recomendada: **janelas de 1 minuto por host**.
- Classes muito desbalanceadas (`enumeracao_diretorios_web` tem 63,7% dos alertas): use F1
  macro e recall por fase, não acurácia.
- `fase` é aproximada (marca tudo o que caiu na janela da fase, inclusive ruído normal);
  `evento` é mais preciso, mas só existe para parte dos alertas.
- A ordem das fases varia entre cenários e `exfiltracao_dns` ocorre cerca de um dia antes
  das outras.
- `nivel_wazuh` e `severidade_suricata` têm escalas opostas e não devem ser somadas ou
  comparadas diretamente.
