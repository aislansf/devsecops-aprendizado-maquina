"""Entradas dos apps Streamlit: do formulário ao formato que cada modelo espera.

Os três modelos de janela (classificação, agrupamento e anomalia) leem a janela de 1 minuto
por host já passada pelo pré-processador do notebook 03. O formulário pede só o que não dá
para calcular (contagem de cada tipo de alerta, tipo de host, hora, severidades e intervalo
médio); o resto (total de alertas, tipos distintos, entropia e contagem por IDS) sai das
contagens, do mesmo jeito que em `montar_janelas`.

O modelo de regressão lê o bloco de 10 minutos por host cru (o pré-processamento está dentro
do pipeline). O total do bloco, a soma e a média da última hora saem das outras entradas,
como em `montar_blocos` e `adicionar_defasagens`. O modelo prevê só o bloco seguinte; para
horizontes maiores, `prever_horizonte` encadeia as previsões, bloco a bloco.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from src.data.blocos import CONTAGENS_IDS, adicionar_defasagens
from src.data.janelas import FALSO_POSITIVO
from src.deployment.classificador import codificar_severidades, ler_escalas

RAIZ = Path(__file__).resolve().parents[2]
PASTA_MODELOS = RAIZ / "models"
PASTA_DADOS = RAIZ / "data" / "processed"

PREFIXO_IDS = {"w": "Wazuh", "s": "Suricata", "a": "AMiner"}
COLUNA_IDS = {"Wazuh": "alertas_wazuh", "Suricata": "alertas_suricata", "AMiner": "alertas_aminer"}

# Atributos do modelo de regressão (notebook 04-2), na ordem do treino
DEFASAGENS = [f"n_alertas_lag{k}" for k in range(1, 6)]
ATRIBUTOS_REGRESSAO = [
    "n_alertas",
    "minutos_com_alerta",
    "alertas_ultimo_minuto",
    "alertas_wazuh",
    "alertas_suricata",
    "alertas_aminer",
    "tipos_alerta",
    *DEFASAGENS,
    "soma_ultima_hora",
    "media_ultima_hora",
    "blocos_desde_alerta",
    "nivel_wazuh_max",
    "hora",
    "tipo_host",
]
BLOCOS_NA_HORA = 6
MINUTOS_POR_BLOCO = 10
HORIZONTES = list(range(MINUTOS_POR_BLOCO, 121, MINUTOS_POR_BLOCO))  # minutos à frente
MINIMO_COM_ALERTA = 0.5  # previsão abaixo disto conta como bloco sem alerta


# ---------------------------------------------------------------------------------------------
# Artefatos
# ---------------------------------------------------------------------------------------------


def carregar_modelo(nome: str, pasta: Path | None = None):
    """Lê `models/<nome>`; devolve `None` se o arquivo ainda não foi gerado."""
    arquivo = Path(pasta or PASTA_MODELOS) / nome
    return joblib.load(arquivo) if arquivo.exists() else None


def ler_json(nome: str, pasta: Path | None = None) -> dict:
    """Lê `models/<nome>` (resumo do modelo); `{}` se não existir."""
    arquivo = Path(pasta or PASTA_MODELOS) / nome
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}


def escalas_padrao(pasta_dados: Path = PASTA_DADOS) -> dict[str, list[str]]:
    """Níveis das escalas ordinais (`escala.csv`); sem o arquivo, as escalas da base."""
    if (Path(pasta_dados) / "escala.csv").exists():
        return ler_escalas(pasta_dados)
    return {
        "nivel_wazuh": [str(n) for n in range(16)],
        "severidade_suricata": ["3", "2", "1"],
    }


# ---------------------------------------------------------------------------------------------
# Colunas
# ---------------------------------------------------------------------------------------------


def codigo_da_coluna(coluna: str) -> str:
    """Inverso de `nome_coluna_codigo`: `alertas_w_acc_400` -> `W-Acc-400`."""
    partes = coluna.removeprefix("alertas_").split("_")
    return "-".join(p.capitalize() for p in partes)


def colunas_codigo(entrada: list[str]) -> list[str]:
    """Colunas de contagem por tipo de alerta (`alertas_<codigo>`), sem as de IDS."""
    return [c for c in entrada if c[:8] == "alertas_" and c[8:9] in PREFIXO_IDS and c[9:10] == "_"]


def colunas_por_ids(colunas: list[str]) -> dict[str, list[str]]:
    """Agrupa as colunas de tipo de alerta pelo IDS que gera o alerta."""
    grupos: dict[str, list[str]] = {ids: [] for ids in PREFIXO_IDS.values()}
    for coluna in colunas:
        grupos[PREFIXO_IDS[coluna[8]]].append(coluna)
    return grupos


def tipos_host(preprocessador) -> list[str]:
    """Tipos de host que o codificador *one-hot* do pré-processador conhece."""
    for _, transformador, colunas in preprocessador.transformers_:
        if isinstance(colunas, str) or "tipo_host" not in list(colunas):
            continue
        passos = getattr(transformador, "named_steps", {"": transformador}).values()
        for passo in passos:
            if hasattr(passo, "categories_"):
                return [str(c) for c in passo.categories_[list(colunas).index("tipo_host")]]
    return []


# ---------------------------------------------------------------------------------------------
# Janela de 1 minuto (classificação, agrupamento, anomalia)
# ---------------------------------------------------------------------------------------------


def entropia(contagens) -> float:
    """Entropia de Shannon (bits) das contagens, como em `montar_janelas`."""
    valores = np.asarray(contagens, dtype=float)
    total = valores.sum()
    if total <= 0:
        return 0.0
    p = valores[valores > 0] / total
    return float(-(p * np.log2(p)).sum() + 0.0)


def montar_janela(
    contagens: dict[str, int],
    tipo_host: str,
    hora: int,
    nivel_wazuh_max=None,
    severidade_suricata_mais_grave=None,
    intervalo_medio_s=None,
) -> pd.DataFrame:
    """Uma janela crua (uma linha), com os campos calculados a partir das contagens.

    `contagens` traz o número de alertas de cada tipo (`alertas_<codigo>`). Severidade ou
    intervalo `None` viram ausentes, como numa janela sem alerta daquele IDS ou com um alerta.
    """
    contagens = {c: int(v or 0) for c, v in contagens.items()}
    if any(v < 0 for v in contagens.values()):
        raise ValueError("As contagens de alertas não podem ser negativas.")
    janela = {
        "tipo_host": tipo_host,
        "hora": int(hora),
        "n_alertas": sum(contagens.values()),
        "tipos_alerta": sum(v > 0 for v in contagens.values()),
        "entropia_tipos": entropia(list(contagens.values())),
        "intervalo_medio_s": np.nan if intervalo_medio_s is None else float(intervalo_medio_s),
        "nivel_wazuh_max": pd.NA if nivel_wazuh_max is None else int(nivel_wazuh_max),
        "severidade_suricata_mais_grave": (
            pd.NA if severidade_suricata_mais_grave is None else int(severidade_suricata_mais_grave)
        ),
    }
    for ids, coluna in COLUNA_IDS.items():
        janela[coluna] = sum(v for c, v in contagens.items() if PREFIXO_IDS[c[8]] == ids)
    janela.update(contagens)
    df = pd.DataFrame([janela])
    for coluna in ["nivel_wazuh_max", "severidade_suricata_mais_grave"]:
        df[coluna] = df[coluna].astype("Int64")
    return df


def preparar_janela(janela: pd.DataFrame, preprocessador, escalas: dict) -> pd.DataFrame:
    """Passa a janela crua pela escala ordinal e pelo pré-processador do treino (notebook 03).

    Devolve os atributos com os nomes de saída do pré-processador (`n_alertas`, `hora_seno`,
    `tipo_host_mail`...), que são as colunas que os três modelos de janela leem.
    """
    X, _ = codificar_severidades(janela, escalas)
    entrada = X.reindex(columns=list(preprocessador.feature_names_in_))
    contagens = [c for c in entrada.columns if c.startswith("alertas_")]
    entrada[contagens] = entrada[contagens].fillna(0)
    atributos = preprocessador.transform(entrada)
    if not isinstance(atributos, pd.DataFrame):
        atributos = pd.DataFrame(atributos, columns=preprocessador.get_feature_names_out())
    return atributos


def exemplos_janelas(pasta_dados: Path = PASTA_DADOS, cenarios=None) -> pd.DataFrame:
    """Janelas reais dos cenários de teste para preencher o formulário: uma por fase.

    De cada fase fica a janela com mais alertas. Devolve um quadro vazio se a base
    processada não existir (os dados não são versionados).
    """
    arquivo = Path(pasta_dados) / "janelas_1min_host.parquet"
    if not arquivo.exists():
        return pd.DataFrame()
    janelas = pd.read_parquet(arquivo)
    if cenarios is None:
        cenarios = _cenarios_teste(pasta_dados)
    if cenarios:
        janelas = janelas[janelas["cenario"].astype(str).isin(cenarios)]
    janelas = janelas.assign(fase=janelas["fase"].astype(str))
    exemplos = janelas.sort_values("n_alertas", ascending=False).drop_duplicates("fase")
    normal = janelas[janelas["fase"] == FALSO_POSITIVO]
    if len(normal):  # a janela normal mais típica, não a maior
        exemplos = pd.concat(
            [normal.sample(1, random_state=42), exemplos[exemplos["fase"] != FALSO_POSITIVO]]
        )
    exemplos = exemplos.assign(
        rotulo=lambda d: (
            d["fase"]
            + " · "
            + d["cenario"].astype(str)
            + " · "
            + d["host"].astype(str)
            + " · "
            + d["n_alertas"].astype(str)
            + " alertas"
        )
    )
    # Sem colunas de data: o cache do Streamlit falha ao copiar datas com fuso no Windows
    return exemplos.select_dtypes(exclude="datetimetz").reset_index(drop=True)


def _cenarios_teste(pasta_dados: Path) -> list[str]:
    arquivo = Path(pasta_dados) / "split_cenarios.json"
    if not arquivo.exists():
        return []
    return json.loads(arquivo.read_text(encoding="utf-8")).get("teste", [])


# ---------------------------------------------------------------------------------------------
# Bloco de 10 minutos (regressão)
# ---------------------------------------------------------------------------------------------


def montar_bloco(
    tipo_host: str,
    hora: int,
    alertas_wazuh: int,
    alertas_suricata: int,
    alertas_aminer: int,
    tipos_alerta: int,
    minutos_com_alerta: int,
    alertas_ultimo_minuto: int,
    nivel_wazuh_max: int,
    defasagens: list[int],
    blocos_desde_alerta: int,
) -> pd.DataFrame:
    """Um bloco cru (uma linha) nas colunas do modelo de regressão.

    `defasagens` são os alertas dos 5 blocos anteriores (o mais recente primeiro). O total do
    bloco, a soma e a média da última hora (o bloco e os 5 anteriores) são calculados; com
    alerta no bloco, `blocos_desde_alerta` vale 0.
    """
    if len(defasagens) != len(DEFASAGENS):
        raise ValueError(f"Informe os alertas dos {len(DEFASAGENS)} blocos anteriores.")
    n_alertas = int(alertas_wazuh) + int(alertas_suricata) + int(alertas_aminer)
    if n_alertas == 0:
        tipos_alerta = minutos_com_alerta = alertas_ultimo_minuto = 0
    soma = n_alertas + sum(int(v) for v in defasagens)
    bloco = {
        "n_alertas": n_alertas,
        "minutos_com_alerta": int(minutos_com_alerta),
        "alertas_ultimo_minuto": int(alertas_ultimo_minuto),
        "alertas_wazuh": int(alertas_wazuh),
        "alertas_suricata": int(alertas_suricata),
        "alertas_aminer": int(alertas_aminer),
        "tipos_alerta": int(tipos_alerta),
        **{c: int(v) for c, v in zip(DEFASAGENS, defasagens)},
        "soma_ultima_hora": soma,
        "media_ultima_hora": soma / BLOCOS_NA_HORA,
        "blocos_desde_alerta": 0 if n_alertas > 0 else int(blocos_desde_alerta),
        "nivel_wazuh_max": float(nivel_wazuh_max),
        "hora": int(hora),
        "tipo_host": tipo_host,
    }
    return pd.DataFrame([bloco], columns=ATRIBUTOS_REGRESSAO)


def exemplos_blocos(pasta_dados: Path = PASTA_DADOS, cenarios=None) -> pd.DataFrame:
    """Blocos reais dos cenários de teste para preencher o formulário da regressão.

    Um bloco tranquilo (sem alerta), um típico (mediana dos que têm alerta), um com ataque e o
    de maior volume. Vazio se a base processada não existir.
    """
    arquivo = Path(pasta_dados) / "blocos_10min_host.parquet"
    if not arquivo.exists():
        return pd.DataFrame()
    blocos = adicionar_defasagens(pd.read_parquet(arquivo))
    if cenarios is None:
        cenarios = _cenarios_teste(pasta_dados)
    if cenarios:
        blocos = blocos[blocos["cenario"].astype(str).isin(cenarios)]
    com_alerta = blocos[blocos["n_alertas"] > 0].sort_values("n_alertas", ignore_index=True)
    escolhidos = {
        "sem alerta": blocos[blocos["n_alertas"] == 0].sample(1, random_state=42),
        "típico": com_alerta.iloc[[len(com_alerta) // 2]],
        "durante um ataque": com_alerta[com_alerta["ataque"] == 1].sample(1, random_state=42),
        "maior volume": com_alerta.iloc[[-1]],
    }
    linhas = []
    for nome, linha in escolhidos.items():
        if len(linha):
            linha = linha.iloc[0]
            linhas.append(
                {
                    **linha.to_dict(),
                    "rotulo": f"{nome} · {linha['cenario']} · {linha['host']} · "
                    f"{linha['n_alertas']} alertas",
                }
            )
    return pd.DataFrame(linhas).select_dtypes(exclude="datetimetz")


def proximo_bloco(bloco: pd.DataFrame, previsto) -> pd.DataFrame:
    """Atributos do bloco seguinte, supondo que ele terá `previsto` alertas.

    As defasagens andam uma casa, a soma e a média da última hora são refeitas e o contador
    de blocos sem alerta avança ou zera. O que o modelo não prevê (divisão entre os IDS,
    tipos de alerta, minutos com alerta, alertas no último minuto e nível do Wazuh) repete o
    perfil do bloco atual, na escala do novo total. A hora fica com quem chama.
    """
    b = bloco.copy()
    previsto = np.clip(np.asarray(previsto, dtype=float), 0, None)
    tem_alerta = previsto >= MINIMO_COM_ALERTA
    atual = bloco["n_alertas"].to_numpy(dtype=float)
    com_atual = np.where(atual > 0, atual, 1.0)

    b["n_alertas_lag1"] = atual
    for k in range(2, len(DEFASAGENS) + 1):
        b[f"n_alertas_lag{k}"] = bloco[f"n_alertas_lag{k - 1}"].to_numpy(dtype=float)
    b["n_alertas"] = previsto

    # Divisão entre os IDS: a do bloco atual; sem alerta nele, tudo no Wazuh (o mais comum)
    ids = bloco[CONTAGENS_IDS].to_numpy(dtype=float)
    proporcao = np.where(atual[:, None] > 0, ids / com_atual[:, None], [1.0, 0.0, 0.0])
    b[CONTAGENS_IDS] = proporcao * previsto[:, None]

    fracao_ultimo = np.where(
        atual > 0, bloco["alertas_ultimo_minuto"].to_numpy(dtype=float) / com_atual, 0.1
    )
    b["alertas_ultimo_minuto"] = fracao_ultimo * previsto
    b["tipos_alerta"] = np.where(tem_alerta, np.maximum(bloco["tipos_alerta"], 1), 0)
    b["minutos_com_alerta"] = np.where(
        tem_alerta, np.clip(bloco["minutos_com_alerta"], 1, MINUTOS_POR_BLOCO), 0
    )
    nivel = bloco["nivel_wazuh_max"].to_numpy(dtype=float)
    b["nivel_wazuh_max"] = np.where(tem_alerta, np.where(nivel > 0, nivel, 3.0), 0.0)

    soma = previsto + b[DEFASAGENS].to_numpy(dtype=float).sum(axis=1)
    b["soma_ultima_hora"] = soma
    b["media_ultima_hora"] = soma / BLOCOS_NA_HORA
    b["blocos_desde_alerta"] = np.where(tem_alerta, 0, bloco["blocos_desde_alerta"] + 1)
    return b


def prever_horizonte(modelo, bloco: pd.DataFrame, minutos: int) -> np.ndarray:
    """Alertas previstos em cada bloco de 10 minutos dos próximos `minutos` minutos.

    O modelo foi treinado para o bloco seguinte. Para ir além, a previsão de um bloco vira a
    entrada do próximo (`proximo_bloco`), e o erro se acumula a cada passo. A hora avança
    supondo que o bloco atual começa na hora cheia. Devolve uma matriz linhas × blocos.
    """
    if minutos < MINUTOS_POR_BLOCO or minutos % MINUTOS_POR_BLOCO:
        raise ValueError(f"O horizonte precisa ser múltiplo de {MINUTOS_POR_BLOCO} minutos.")
    passos = minutos // MINUTOS_POR_BLOCO
    atual = bloco[ATRIBUTOS_REGRESSAO].copy()
    hora_inicial = atual["hora"].to_numpy(dtype=int)
    previsoes = []
    for passo in range(1, passos + 1):
        previsto = np.clip(modelo.predict(atual), 0, None)
        previsoes.append(previsto)
        if passo < passos:
            atual = proximo_bloco(atual, previsto)
            atual["hora"] = (hora_inicial + passo * MINUTOS_POR_BLOCO // 60) % 24
    return np.column_stack(previsoes)
