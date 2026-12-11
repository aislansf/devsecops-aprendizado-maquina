# Fonte de dados

Esta página descreve **de onde vêm os dados** do projeto: a origem, como ela está
organizada, qual é o grão de cada registro e como a carga é reproduzida.

## Origem

A base é o **AIT Alert Data Set (AIT-ADS)**, publicado pelo AIT Austrian Institute of
Technology junto com um artigo do CSET 2024. Ela reúne os alertas de três sistemas de
detecção de intrusão (IDS) que monitoram 8 redes corporativas simuladas. Em cada rede, um
atacante executa a mesma cadeia de ataque em várias etapas (varredura, exploração do
WordPress, quebra de senha, shell reverso, escalada de privilégio e exfiltração por DNS),
enquanto usuários simulados geram atividade normal, que também dispara alertas: são os
falsos positivos.

O projeto usa duas publicações oficiais, ambas de acesso livre e sem cadastro:

```text
https://raw.githubusercontent.com/ait-aecid/alert-data-set/main/alerts_csv/alerts_csv.zip
https://zenodo.org/records/8263181/files/labels.csv?download=1
```

| Arquivo de origem | Onde está | Conteúdo |
|:---|:---|:---|
| `alerts_csv.zip` | repositório `ait-aecid/alert-data-set` (GitHub) | um CSV por rede com os alertas rotulados: `time`, `name`, `ip`, `host`, `short`, `time_label`, `event_label` |
| `labels.csv` | Zenodo, DOI [10.5281/zenodo.8263181](https://doi.org/10.5281/zenodo.8263181) | início e fim de cada fase do ataque, por rede: `scenario`, `attack`, `start`, `end` |

**Licença:** os dados estão sob **CC BY 4.0** (os scripts do repositório de origem são
GPL-3.0, mas não são usados aqui). Os dados vêm de um ambiente de teste simulado: os
nomes de cenários e de hosts pertencem à simulação.

!!! note "Por que a versão JSON não é usada"
    O Zenodo também publica a base completa em JSON (`ait_ads.zip`). A única informação
    dela que interessa às tarefas é a severidade (`rule.level` do Wazuh e
    `alert.severity` do Suricata). Como a severidade é **fixa por tipo de alerta** em todos
    os cenários, ela foi extraída uma vez e gravada como tabela no próprio
    `src/data/download.py`. Assim o JSON não precisa ser baixado.

### Extração vigente

A extração em uso é a gerada por `src/data/download.py`, que baixa os dois arquivos,
**traduz colunas, rótulos e descrições para o português** e grava só dois arquivos em
`data/raw/`. Em relação ao CSV original:

- `name` foi separado em duas colunas: o prefixo vira `ids` (Wazuh, Suricata ou AMiner) e
  o restante vira `descricao`, traduzida (93 descrições);
- `time_label` virou `fase` e `event_label` virou `evento`, com os rótulos traduzidos;
- foram **acrescentadas** `nivel_wazuh` e `severidade_suricata`, vindas da tabela de
  severidade por tipo de alerta;
- o script falha se aparecer qualquer valor sem tradução, o que garante que nenhuma
  categoria nova passe despercebida.

| Coluna | Original | Conteúdo |
|:---|:---|:---|
| `cenario` | nome do arquivo | rede em que o alerta foi registrado: `fox`, `harrison`, `russellmitchell`, `santos`, `shaw`, `wardbeck`, `wheeler`, `wilson` |
| `tempo` | `time` | instante do alerta em epoch (segundos, UTC) |
| `ids` | prefixo de `name` | `Wazuh`, `Suricata` ou `AMiner` |
| `codigo` | `short` | código do tipo de alerta (75 valores); o prefixo `W-`, `S-` ou `A-` indica o IDS |
| `descricao` | `name` | descrição do tipo de alerta em português, sem o prefixo do IDS (93 valores) |
| `host` | `host` | máquina monitorada que gerou o alerta (29 valores) |
| `ip` | `ip` | endereço IP da máquina (87 valores) |
| `nivel_wazuh` | `rule.level` (JSON) | 0 a 15, **maior = mais grave**; preenchido no Wazuh e no Suricata (este sempre 3), vazio no AMiner |
| `severidade_suricata` | `alert.severity` (JSON) | 1 a 3, **1 = mais grave**; só nos alertas do Suricata |
| `fase` | `time_label` | fase do ataque em cuja janela o alerta caiu, ou `falso_positivo` (11 classes) |
| `evento` | `event_label` | ação do atacante que gerou o alerta, quando identificada; `sem_rotulo` quando não há (11 valores) |

As fases foram traduzidas assim (o enunciado usa os nomes originais):

| Original | Português |
|:---|:---|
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

## Organização da origem

O `alerts_csv.zip` tem um arquivo de texto por rede (`<cenario>_alerts.txt`), sem
partições. O `labels.csv` é uma tabela única. Depois da carga, o projeto guarda tudo em
dois arquivos:

```text
data/raw/
├── alertas.csv   # 8 cenários concatenados, ordenados por cenário e tempo
└── fases.csv     # uma linha por cenário e fase
```

| Característica | `alertas.csv` | `fases.csv` |
|:---|---:|---:|
| Arquivos de origem | 8 (um por cenário) | 1 |
| Registros | 2.655.821 | 79 |
| Colunas | 11 | 4 |
| Volume em disco | 384 MB | 3,8 kB |
| Período | 14/01/2022 a 08/02/2022 (UTC) | dentro do mesmo período |

Cada cenário cobre de 95,7 a 143,8 horas de gravação (4 a 6 dias). Os cenários não são
simultâneos: cada um tem seu próprio intervalo dentro do período acima (detalhe em
[Entendimento dos dados](entendimento-dados.md)).

## Grão e conteúdo

- `alertas.csv`: cada linha é **um alerta emitido por um IDS para um host, em um
  segundo** (`cenario` + `tempo` + `host` + `codigo`). Não há identificador único: o mesmo
  alerta pode se repetir várias vezes no mesmo segundo (ver
  [Entendimento dos dados](entendimento-dados.md#qualidade-dos-dados)).
- `fases.csv`: cada linha é **uma fase do ataque em um cenário** (`cenario` + `fase`), com
  `inicio` e `fim` em epoch. São 10 fases por cenário, exceto `wheeler`, que não tem
  `quebra_senha` (8 × 10 − 1 = 79 linhas).

A tabela de alertas é achatada: traz embutidas as dimensões **rede** (`cenario`),
**máquina** (`host`, `ip`), **tipo de alerta** (`ids`, `codigo`, `descricao`,
`nivel_wazuh`, `severidade_suricata`) e **rótulo do ataque** (`fase`, `evento`).

A base não tem nenhuma métrica numérica pronta. A única medida aditiva é a **contagem de
alertas**, que pode ser somada por qualquer combinação das dimensões acima. As variáveis
discretas e contínuas usadas nas tarefas são derivadas do tempo:

| Métrica derivada | Descrição |
|:---|:---|
| alertas por janela | quantidade de alertas do host em uma janela de 1 minuto (aditiva) |
| alertas por tipo ou IDS | a mesma contagem separada por `codigo` ou `ids` (aditiva) |
| tipos de alerta na janela | quantos `codigo` distintos aparecem na janela (não aditiva) |
| intervalo entre alertas | segundos desde o alerta anterior do mesmo host (não aditiva) |
| entropia da janela | diversidade dos tipos de alerta na janela, em bits (não aditiva) |

## Fluxo de dados no projeto

```mermaid
flowchart LR
    A["GitHub + Zenodo<br/>alerts_csv.zip e labels.csv"] --> B["data/raw<br/>alertas.csv e fases.csv<br/>traduzidos"]
    B --> C["data/processed<br/>alertas_tratado.parquet<br/>fases_tratado.parquet"]
    C --> D["data/processed<br/>janelas_1min_host.parquet<br/>split_cenarios.json"]
    D --> E["notebooks 03 a 06<br/>modelos, figuras e app"]
    B --> F["notebooks 00 e 01<br/>dicionário e EDA"]
```

- A carga é feita por `src/data/download.py`. Ela é **idempotente**: se os arquivos já
  existem, o script não faz nada; com `--force`, regrava os dois arquivos do zero, sem
  acrescentar linhas.
- `data/raw/` é **imutável**: só esse script grava lá. Toda transformação lê de `raw/` e
  grava em `processed/` (ver [Preparação dos dados](preparacao.md)).
- O notebook `00-dicionario-dados.ipynb` gera o dicionário de dados
  (`data/processed/dicionario.csv`) e as escalas das colunas ordinais
  (`data/processed/escala.csv`).
- Os dados não são versionados (`data/` está no `.gitignore`); tudo é reproduzível pelos
  comandos abaixo.

## Fontes complementares

| Arquivo | Conteúdo |
|:---|:---|
| `data/raw/fases.csv` | janelas de início e fim das fases do ataque; é a base do alvo "tempo até a próxima fase" e da linha do tempo de cada cenário |
| Tabela de severidade em `src/data/download.py` | `rule.level` do Wazuh e `alert.severity` do Suricata por tipo de alerta, extraídas uma vez do `ait_ads.zip` (Zenodo) e conferidas nos 8 cenários |
| `data/processed/split_cenarios.json` | divisão por cenário: treino em `santos`, `fox`, `wardbeck`, `russellmitchell`, `shaw`, `wheeler`; teste em `wilson` e `harrison` (os 2 com gravação mais recente) |
| `references/Base-integradora-AIT-ADS.pdf` | enunciado do trabalho: tipos de dados, tarefas e armadilhas da base |

## Reprodução

```bash
# baixa e traduz a base (cerca de 30 s); só grava se os arquivos não existirem
uv run python -m src.data.download

# refaz a carga do zero
uv run python -m src.data.download --force

# depois, execute os notebooks na ordem (00, 01, 02, ...) no JupyterLab
uv run invoke lab
```
