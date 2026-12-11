# Preparação dos dados

Esta página descreve **o que foi feito com os dados** entre o download e a modelagem: como a
base é gravada, que ajustes foram aplicados, como os alertas viram janelas de 1 minuto por
host e como essas janelas são escalonadas e divididas entre treino e teste.

Os achados de qualidade que motivaram cada decisão estão em
[Entendimento dos dados](entendimento-dados.md). Aqui ficam as decisões e os números que as
conferem.

| Etapa | Onde está |
|:---|:---|
| Download e tradução | `src/data/download.py` |
| Ajustes na base de alertas | `notebooks/02-ajustes-dados.ipynb` |
| Janelas, escalonamento e divisão | `notebooks/03-preparacao.ipynb`, `src/data/janelas.py` |
| Blocos de 10 minutos (regressão) | `src/data/blocos.py`, chamado em `notebooks/04-2-modelagem-regressao.ipynb` |
| Leitura da base preparada pelas tarefas | `src/model/base.py` |

## Arquitetura em camadas

```mermaid
flowchart TD
    A["Origem<br/>CSV do GitHub (ait-aecid) + labels.csv do Zenodo"] -->|"src/data/download.py"| B
    B["data/raw<br/>alertas.csv e fases.csv, já em pt-BR"] -->|"notebook 02"| C
    C["data/processed/alertas_tratado.parquet<br/>linhas idênticas agrupadas, tipo_host, derivadas"] -->|"notebook 03"| D
    D["data/processed/janelas_1min_host.parquet<br/>uma linha por host e minuto"] -->|"notebook 03"| E
    D -->|"notebook 04-2"| F
    E["janelas_1min_host_preparado.parquet<br/>96 atributos escalonados + rótulos"]
    F["blocos_10min_host.parquet<br/>grade completa de 10 min por host"]
```

| Camada | Arquivo | Papel |
|:---|:---|:---|
| Bruta | `data/raw/alertas.csv`, `data/raw/fases.csv` | cópia imutável da origem, traduzida |
| Curada | `data/processed/alertas_tratado.parquet`, `fases_tratado.parquet` | alertas corrigidos, sem cópias, com colunas derivadas |
| Agregada | `data/processed/janelas_1min_host.parquet` | janelas em unidades de negócio (contagens, segundos, níveis) |
| Preparada | `data/processed/janelas_1min_host_preparado.parquet` | as mesmas janelas, escalonadas, com a coluna `conjunto` |
| Agregada (tarefa 3) | `data/processed/blocos_10min_host.parquet` | blocos de 10 minutos por host, com zeros |

## Materialização da camada bruta

O `src/data/download.py` baixa os alertas rotulados (um CSV por cenário, repositório
`ait-aecid/alert-data-set`) e as janelas das fases (`labels.csv`, Zenodo, DOI
10.5281/zenodo.8263181). Ele traduz descrições e fases para pt-BR, separa o IDS do nome do
alerta, acrescenta as severidades (fixas por tipo de alerta, gravadas como tabela no próprio
script) e grava só dois arquivos:

```
data/raw/alertas.csv   # 2.655.821 alertas, ~384 MB
data/raw/fases.csv     # 79 linhas: uma por cenário e fase
```

O CSV foi mantido na camada bruta por ser o formato da origem. Todo o resto do projeto lê
Parquet.

A operação é **idempotente**: se os arquivos já existem, o script não baixa de novo (use
`--force` para refazer). A tradução falha com erro se aparecer uma descrição, fase ou IDS sem
correspondência, então uma mudança na origem não passa em silêncio. Nada em `data/raw/` é
editado à mão.

## Regras de limpeza

Todas as regras estão no notebook `02-ajustes-dados.ipynb`, aplicadas em uma única passada
sobre `data/raw/alertas.csv`. O princípio do notebook é que nenhum dado muda em silêncio: cada
regra mostra a evidência e quantos registros tocou.

| # | Regra | Motivo | Efeito |
|:-:|:---|:---|:---|
| 1 | Alertas com `evento = exfiltracao_dns` e `fase = falso_positivo` passam para `fase = exfiltracao_dns` | O `evento` é o rótulo preciso; a exfiltração continua depois da janela registrada em `fases.csv` | 72.212 alertas corrigidos; falsos positivos caem de 33,6% para 30,8% dos alertas |
| 2 | Nova coluna `tipo_host`: os 20 hosts `<nome>_mail` viram `mail_nomeado`; os 9 hosts presentes nos 8 cenários mantêm o nome (com `_` no lugar de `-`) | Na divisão por cenário, o modelo veria no teste hosts que nunca viu. O tipo é comparável entre cenários | 29 hosts → 10 tipos de host; a coluna `host` fica como veio |
| 3 | Conferência de grafia com o rapidfuzz em descrições (limiar 90) e hosts (limiar 80) | Grafias diferentes da mesma coisa viram classes falsas | Nenhum par idêntico; nada foi unificado |
| 4 | Severidades ausentes ficam ausentes | São estruturais: o AMiner não tem severidade e só o Suricata tem `severidade_suricata`. Imputar inventaria uma severidade | Conferido que os vazios coincidem 100% com o IDS |
| 5 | Linhas idênticas viram uma linha com a contagem `n_alertas` | O tempo tem resolução de 1 s e o `dirb` gera centenas de alertas iguais no mesmo segundo. Apagar as cópias apagaria o volume, que é o alvo da tarefa 3 | 2.655.821 alertas → 381.458 linhas; a maior linha vale 514 alertas |
| 6 | Colunas derivadas: `data_hora`, `hora`, `dia_semana`, `ataque` (1 se a fase não é falso positivo), `intervalo_anterior_s` (segundos desde o alerta anterior no mesmo host e cenário) e `duracao_s` nas fases | Base para as janelas e para o alvo binário | 94 linhas sem intervalo, uma por host e cenário (o primeiro alerta) |

Os textos viram categorias e a base é gravada em Parquet: `alertas_tratado.parquet` tem
381.458 linhas e 18 colunas (4,2 MB, contra 384 MB do CSV bruto). As fases tratadas ficam em
`fases_tratado.parquet` (79 linhas, 5 colunas).

O dicionário da tabela de janelas fica em `data/processed/dicionario_janelas.csv`
(separador `;`), gerado pela função `dicionario_janelas` de `src/data/janelas.py`. Ele
registra, para cada uma das 95 colunas, a descrição, o tipo de dado e o **papel** na
modelagem: `chave`, `entrada`, `alvo` ou `excluir`.

## Conferências

Validações feitas por `assert` nos notebooks 02 e 03 (o notebook para se alguma falhar):

- **contagem de alertas**: a soma de `n_alertas` reproduz os 2.655.821 alertas na base
  tratada, nas janelas e nos blocos de 10 minutos;
- **unicidade**: cada janela é única por `cenario`, `host` e `minuto`, e o número de janelas
  é igual ao de combinações distintas dessas chaves na base tratada; cada bloco é único por
  `cenario`, `host` e `bloco`;
- **contagens internas**: em cada janela, as contagens por IDS e as contagens pelos 75 tipos
  de alerta somam o `n_alertas`;
- **vazios**: na base tratada, só `nivel_wazuh`, `severidade_suricata` e
  `intervalo_anterior_s` têm vazios; nas janelas, só as três colunas estruturais da tabela
  abaixo;
- **divisão**: as 11 classes de `fase` aparecem no treino e no teste, e a coluna `conjunto`
  é conferida contra `split_cenarios.json` sempre que a base preparada é lida
  (`carregar_base_preparada`);
- **escala**: depois do pré-processamento não sobra nenhum vazio, e no treino todos os
  atributos ficam entre 0 e 1.

| Coluna da janela | Janelas vazias | % | Por quê |
|:---|--:|--:|:---|
| `severidade_suricata_mais_grave` | 43.529 | 53,9 | nenhum alerta do Suricata na janela |
| `nivel_wazuh_max` | 2.410 | 3,0 | janela só com alertas do AMiner |
| `intervalo_medio_s` | 26 | 0,03 | o único alerta da janela é o primeiro do host no cenário |

## Agregados

### Janelas de 1 minuto por host

A unidade recomendada pelo enunciado. A função `montar_janelas` agrupa os alertas por
`cenario`, `host` e `minuto`, ponderando cada linha pelo seu `n_alertas`. Só existem janelas
com pelo menos um alerta: os minutos sem alerta valem zero em tudo e podem ser recriados
reindexando o `minuto`.

| Grupo | Colunas | Tipo |
|:---|:---|:---|
| Volume | `n_alertas`, `alertas_wazuh`, `alertas_suricata`, `alertas_aminer` | Discreta |
| Composição | `alertas_<codigo>` (75 colunas, uma por tipo de alerta), `tipos_alerta` | Discreta |
| Diversidade | `entropia_tipos` (entropia de Shannon dos tipos, em bits) | Contínua |
| Ritmo | `intervalo_medio_s` (média dos intervalos entre alertas consecutivos do host) | Contínua |
| Severidade | `nivel_wazuh_max`, `severidade_suricata_mais_grave` (o mínimo, porque 1 é o mais grave) | Ordinal |
| Contexto | `tipo_host`, `hora`, `dia_semana` | Nominal / Temporal |
| Rótulos | `fase`, `ataque`, `frac_ataque`, `ataque_evento` | Alvos |

**Rótulo da janela.** Basta um alerta de ataque para a janela ser de ataque (`ataque = 1`). A
`fase` da janela é a fase de ataque com mais alertas nela; em empate, a que vem antes na
cadeia do ataque (a ordem de `escala.csv`). Sem ataque, a fase é `falso_positivo`. A fração
de alertas de ataque fica em `frac_ataque`, e `ataque_evento` marca as janelas com algum
evento rotulado (o rótulo preciso).

A mudança de unidade inverte o desbalanceamento: 69,2% dos **alertas** são de ataque, mas só
25,9% das **janelas**, porque o ataque concentra milhares de alertas em poucos minutos.

| Fase | Janelas | Treino | Teste |
|:---|--:|--:|--:|
| `falso_positivo` | 59.861 | 40.240 | 19.621 |
| `varredura_rede` | 80 | 39 | 41 |
| `varredura_servicos` | 95 | 40 | 55 |
| `enumeracao_diretorios_web` | 293 | 107 | 186 |
| `varredura_wordpress` | 21 | 10 | 11 |
| `webshell` | 13 | 8 | 5 |
| `quebra_senha` | 484 | 245 | 239 |
| `shell_reverso` | 9 | 4 | 5 |
| `escalada_privilegio` | 23 | 13 | 10 |
| `parada_servico` | 8 | 6 | 2 |
| `exfiltracao_dns` | 19.844 | 6.934 | 12.910 |
| **Total** | **80.731** | **47.646** | **33.085** |

### Blocos de 10 minutos por host

A tarefa 3 pergunta quantos alertas virão nos próximos 10 minutos. Para ela, os minutos sem
alerta também contam. A função `montar_blocos` (`src/data/blocos.py`) agrega as janelas em
blocos de 10 minutos numa **grade completa**: do primeiro ao último bloco de cada cenário,
para cada host do cenário, com zero onde não houve alerta.

- `adicionar_defasagens` acrescenta o histórico do host sem olhar o futuro: `n_alertas_lag1`
  a `lag5`, soma e média da última hora (6 blocos) e `blocos_desde_alerta`;
- `adicionar_alvo` cria o alvo `alvo_n_alertas` (alertas do bloco seguinte). O último bloco de
  cada host fica sem alvo: é o "próximo bloco" que ainda não aconteceu;
- a `fase` e o `ataque` do bloco ficam na tabela só para avaliar o erro; nunca são atributos.

### Tamanho das tabelas

Calculado a partir dos Parquets em `data/processed/`:

| Arquivo | Linhas | Colunas | Tamanho | Grão |
|:---|--:|--:|--:|:---|
| `alertas_tratado.parquet` | 381.458 | 18 | 4,2 MB | grupo de alertas idênticos |
| `fases_tratado.parquet` | 79 | 5 | < 0,1 MB | cenário × fase |
| `janelas_1min_host.parquet` | 80.731 | 95 | 1,2 MB | cenário × host × minuto |
| `janelas_1min_host_preparado.parquet` | 80.731 | 104 | 0,9 MB | cenário × host × minuto |
| `blocos_10min_host.parquet` | 67.778 | 27 | 0,5 MB | cenário × host × bloco de 10 min |

Na base preparada, as 104 colunas são 4 de chave e conjunto (`cenario`, `host`, `minuto`,
`conjunto`), 96 atributos e 4 rótulos. Nos blocos, 94 linhas não têm alvo (uma por host e
cenário) e 70,9% dos blocos não têm nenhum alerta.

## Divisão por cenário

Alertas do mesmo ataque se parecem muito. Se o mesmo cenário estiver no treino e no teste, o
modelo reconhece o ataque que já viu e a métrica sai otimista. O teste fica com os **2
cenários com início de gravação mais recente**: o modelo aprende com ataques passados e é
cobrado em ataques que ainda não viu.

| Conjunto | Cenários | Janelas | % de janelas de ataque |
|:---|:---|--:|--:|
| Treino | `santos`, `fox`, `wardbeck`, `russellmitchell`, `shaw`, `wheeler` | 47.646 | 15,5 |
| Teste | `wilson`, `harrison` | 33.085 | 40,7 |

A divisão é gravada em `data/processed/split_cenarios.json`, e todas as tarefas usam a mesma.
O teste tem mais ataque porque, no `harrison`, cerca de dois terços das janelas caem na
exfiltração por DNS. É uma diferença real entre os ataques, e reforça o uso de F1 macro e
recall por fase em vez de acurácia.

## Transformações para a modelagem

O notebook 03 leva as janelas à forma que os algoritmos consomem. A regra: **o teste não
ensina nada ao pré-processamento**. Mínimos, máximos, medianas e categorias vêm só dos 6
cenários de treino.

### Papel de cada coluna

Pelo dicionário das janelas:

- **chave** (`cenario`, `host`, `minuto`, `inicio`): identifica a janela e nunca entra no
  modelo. O `host` é chave porque 20 dos 29 hosts existem em um cenário só; o que generaliza
  é o `tipo_host`;
- **entrada**: 86 colunas (80 contagens, 2 contínuas, 2 ordinais, `hora` e `tipo_host`);
- **alvo**: `fase`, `ataque`, `frac_ataque`, `ataque_evento`. Cada tarefa escolhe o seu, e
  nenhum entra como atributo;
- **excluir**: `dia_semana`. Cada cenário cobre poucos dias, e o dia da semana acabaria
  identificando o cenário.

### Codificação ordinal das severidades

`nivel_wazuh_max` (0 a 15, maior = mais grave) e `severidade_suricata_mais_grave` (1 a 3,
**1 = mais grave**) têm escalas opostas. Usada como está, a severidade 1 do Suricata seria
lida como "baixa". Cada nível vira a sua posição na escala de `data/processed/escala.csv`,
ordenada do menos para o mais grave:

| Coluna | Ausente | Níveis originais → código |
|:---|:-:|:---|
| `nivel_wazuh_max` | 0 | 0 → 1, 1 → 2, …, 15 → 16 |
| `severidade_suricata_mais_grave` | 0 | 3 → 1, 2 → 2, 1 → 3 |

Depois disso, nas duas colunas, **maior = mais grave**. A ausência (nenhum alerta daquele
IDS na janela) vira o menor código, 0: não é imputada, porque não houve severidade, mas
também não é descartada, porque "o Suricata não disse nada" é informação. As duas escalas
continuam em colunas separadas e nunca são somadas.

### Escalonamento e codificação

As contagens têm cauda muito longa. No treino, o `n_alertas` tem mediana 8, percentil 99 de
105 e máximo de 27.238 alertas por minuto. Com o `MinMaxScaler` sozinho, o máximo vira 1 e
quase todas as janelas ficam espremidas perto de 0, indistinguíveis para um algoritmo de
distância. O `log1p` (log de 1 + x) antes do escalonamento espalha essa faixa sem mudar a
ordem dos valores e mantém o zero no zero.

| Coluna (treino) | Mediana | Percentil 99 | Máximo | Mediana com MinMax | Mediana com log1p + MinMax |
|:---|--:|--:|--:|--:|--:|
| `n_alertas` | 8 | 105,1 | 27.238 | 0,0003 | 0,1580 |
| `alertas_wazuh` | 4 | 52 | 26.952 | 0,0001 | 0,1578 |
| `intervalo_medio_s` | 11,2 | 3.615,7 | 166.500 | 0,0001 | 0,2078 |

Um pipeline por grupo de colunas, montado num `ColumnTransformer`. Todos terminam entre 0 e 1
no treino, para que nenhum grupo domine a distância:

| Grupo | Colunas | Passos | Por quê |
|:---|:---|:---|:---|
| Discretas | 80 contagens: `n_alertas`, `tipos_alerta`, 3 por IDS e 75 por tipo de alerta | `log1p` → `MinMaxScaler` | cauda longa |
| Contínua de cauda longa | `intervalo_medio_s` | mediana → `log1p` → `MinMaxScaler` | cauda longa; a mediana do treino (11,2 s) preenche os 26 vazios estruturais |
| Contínua limitada | `entropia_tipos` | `MinMaxScaler` | já varia numa faixa curta (0 a log2 de 75 bits) |
| Ordinais | as duas severidades codificadas | `MinMaxScaler` | preserva a ordem e iguala o peso |
| Temporal | `hora` | seno e cosseno (`hora_ciclica`) → `MinMaxScaler` | 23 h e 0 h ficam vizinhas, como no relógio |
| Nominal | `tipo_host` | `OneHotEncoder(handle_unknown="ignore")` | categorias sem ordem; um tipo nunca visto vira uma linha de zeros |

As 86 colunas de entrada viram **96 atributos**: 80 + 1 + 1 + 2 + 2 (seno e cosseno da hora)
+ 10 (um por tipo de host). O `ColumnTransformer` é ajustado só nas janelas de treino e
gravado em `models/preprocessador_janelas.joblib`, para transformar janelas novas na
implantação. As funções `log1p` e `hora_ciclica` vêm do NumPy e de `src/data/janelas.py`, e
não do notebook, para que o arquivo possa ser carregado fora dele.

No teste, 13 janelas (0,04%) têm algum atributo acima do máximo do treino, em 9 atributos
(contagens de alguns tipos de alerta e o intervalo médio). Esses valores **não são cortados**:
cortar esconderia justamente a intensidade fora do comum que a detecção de anomalias precisa
ver.

A tarefa 3 usa outro pré-processamento, ajustado dentro do próprio pipeline do modelo
(`notebooks/04-2-modelagem-regressao.ipynb`): `log1p` + `StandardScaler` nas contagens e
defasagens, `StandardScaler` no `nivel_wazuh_max` (0 = nenhum alerta do Wazuh), seno e cosseno
da hora e *one-hot* do `tipo_host`. Os blocos não têm lacunas, porque a grade completa
preenche com zero os blocos calados.

### Como cada tarefa usa a base preparada

| Tarefa | Tabela | Linhas | Alvo |
|:---|:---|:---|:---|
| 2 · Classificação | base preparada | todas | `fase` (11 classes); `ataque` derivado das probabilidades |
| 3 · Predição | blocos de 10 min | grade completa com alvo | `alvo_n_alertas` (alertas no bloco seguinte) |
| 4 · Agrupamento | base preparada | todas, sem rótulos e sem o perfil (`tipo_host`, hora) | nenhum; `fase` só para o ARI a posteriori |
| 5 · Anomalias | base preparada | treino com `ataque = 0` | nenhum; `ataque` só para a PR-AUC |

Em todas, o filtro de treino e teste é a coluna `conjunto` (ou `split_cenarios.json`, nos
blocos), e os atributos são as colunas entre `conjunto` e `fase` (`colunas_atributos` em
`src/model/base.py`).

## Tratamento de outliers

Os valores extremos são **legítimos** e foram **mantidos**. As rajadas de dezenas de milhares
de alertas por minuto são a varredura `dirb` e o resto do ataque, e não erro de medida.
Cortá-las apagaria o ataque mais barulhento da base e o próprio alvo da tarefa 3.

Onde o extremo distorce a leitura, a resposta é a escala, não o corte:

- `log1p` em todas as contagens antes do escalonamento, nas janelas e nos blocos;
- na regressão, o alvo também é aprendido em `log1p` e devolvido com `expm1`. Nos blocos, o
  critério do IQR marcaria como discrepante qualquer bloco com 3 alertas ou mais (23,1% dos
  blocos, segundo o notebook 04-2), o que mostra que ele não serve para esta distribuição;
- no teste, valores acima do máximo do treino passam sem corte (13 janelas).

## Reprodução

```bash
uv run python -m src.data.download   # data/raw (use --force para refazer)
uv run invoke lab                    # abre o JupyterLab
```

No JupyterLab, execute na ordem:

1. `notebooks/02-ajustes-dados.ipynb` → `alertas_tratado.parquet` e `fases_tratado.parquet`;
2. `notebooks/03-preparacao.ipynb` → janelas, dicionário, divisão, base preparada e
   `models/preprocessador_janelas.joblib`;
3. `notebooks/04-2-modelagem-regressao.ipynb` (seção 1) → `blocos_10min_host.parquet`.

As funções de `src/data/` têm testes em `tests/test_janelas.py` e `tests/test_blocos.py`
(`uv run invoke test`).
