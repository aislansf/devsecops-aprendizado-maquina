"""Janelas de 1 minuto por host: a unidade de trabalho comum às tarefas do projeto.

Cada janela reúne os alertas de um host em um minuto de um cenário e os resume em
contagens (total, por IDS e por tipo de alerta), diversidade, ritmo e severidade. Os
rótulos (`fase`, `ataque`...) ficam na mesma tabela, mas nunca entram como entrada.

Só existem janelas com pelo menos um alerta: os minutos omitidos têm zero alertas por
construção e podem ser recriados reindexando o `minuto` de cada host.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

CHAVE_JANELA = ["cenario", "host", "minuto"]
FALSO_POSITIVO = "falso_positivo"
SEM_ROTULO = "sem_rotulo"
# Escala de origem (`escala.csv`) de cada severidade da janela
ESCALA_DA_COLUNA = {
    "nivel_wazuh_max": "nivel_wazuh",
    "severidade_suricata_mais_grave": "severidade_suricata",
}


def _categorias(serie: pd.Series) -> list:
    """Categorias da coluna: as declaradas (se categórica) ou os valores distintos."""
    if isinstance(serie.dtype, pd.CategoricalDtype):
        return list(serie.cat.categories)
    return sorted(serie.dropna().unique())


def nome_coluna_codigo(codigo: str) -> str:
    """Nome da coluna de contagem de um tipo de alerta: `W-Acc-400` -> `alertas_w_acc_400`."""
    return "alertas_" + codigo.lower().replace("-", "_")


def nome_coluna_ids(ids: str) -> str:
    """Nome da coluna de contagem de um IDS: `Wazuh` -> `alertas_wazuh`."""
    return "alertas_" + ids.lower()


def _contagem_por(df: pd.DataFrame, coluna: str, nomear) -> pd.DataFrame:
    """Alertas por janela e valor da coluna, uma coluna por categoria (zeros incluídos)."""
    categorias = _categorias(df[coluna])
    contagem = (
        df.groupby([*CHAVE_JANELA, coluna], observed=True)["n_alertas"]
        .sum()
        .unstack(coluna, fill_value=0)
        .reindex(columns=categorias, fill_value=0)
    )
    contagem.columns = [nomear(str(c)) for c in contagem.columns]
    return contagem


def _entropia(contagem: pd.DataFrame) -> pd.Series:
    """Entropia de Shannon (bits) das contagens de cada linha."""
    valores = contagem.to_numpy(dtype=float)
    proporcao = valores / valores.sum(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        termos = np.where(proporcao > 0, -proporcao * np.log2(proporcao), 0.0)
    return pd.Series(termos.sum(axis=1) + 0.0, index=contagem.index)


def montar_janelas(alertas: pd.DataFrame, ordem_fases: list[str] | None = None) -> pd.DataFrame:
    """Resume a base tratada em janelas de 1 minuto por host e cenário.

    Espera as colunas de `alertas_tratado.parquet`: `cenario`, `tempo`, `host`, `tipo_host`,
    `ids`, `codigo`, `nivel_wazuh`, `severidade_suricata`, `n_alertas`,
    `intervalo_anterior_s`, `fase`, `evento` e `ataque`. Cada linha da base vale
    `n_alertas` alertas idênticos.

    `ordem_fases` (cadeia do ataque) desempata a fase da janela: em empate, vale a fase
    que vem antes na cadeia. Sem ela, vale a ordem alfabética.
    """
    df = alertas.assign(minuto=alertas["tempo"] // 60)
    # Grupos de linhas idênticas: só o primeiro alerta tem intervalo; os demais são 0
    df["_soma_intervalo"] = df["intervalo_anterior_s"].fillna(0)
    df["_n_intervalos"] = df["n_alertas"] - df["intervalo_anterior_s"].isna()
    df["_alertas_ataque"] = df["n_alertas"] * df["ataque"]
    df["_com_evento"] = df["evento"].astype(str).ne(SEM_ROTULO)

    grupos = df.groupby(CHAVE_JANELA, observed=True, sort=True)
    janelas = grupos.agg(
        tipo_host=("tipo_host", "first"),
        n_alertas=("n_alertas", "sum"),
        tipos_alerta=("codigo", "nunique"),
        _soma_intervalo=("_soma_intervalo", "sum"),
        _n_intervalos=("_n_intervalos", "sum"),
        nivel_wazuh_max=("nivel_wazuh", "max"),
        # Na escala do Suricata, 1 é o mais grave: o mais grave da janela é o mínimo
        severidade_suricata_mais_grave=("severidade_suricata", "min"),
        _alertas_ataque=("_alertas_ataque", "sum"),
        ataque=("ataque", "max"),
        ataque_evento=("_com_evento", "max"),
    )

    por_ids = _contagem_por(df, "ids", nome_coluna_ids)
    por_codigo = _contagem_por(df, "codigo", nome_coluna_codigo)
    janelas["entropia_tipos"] = _entropia(por_codigo)
    janelas["intervalo_medio_s"] = janelas["_soma_intervalo"] / janelas["_n_intervalos"].where(
        janelas["_n_intervalos"] > 0
    )

    # Fase: a fase de ataque com mais alertas na janela; sem ataque, falso positivo
    ordem = list(ordem_fases) if ordem_fases is not None else _categorias(df["fase"])
    ataques = df[df["ataque"].eq(1)]
    por_fase = (
        ataques.groupby([*CHAVE_JANELA, "fase"], observed=True)["n_alertas"]
        .sum()
        .unstack("fase", fill_value=0)
    )
    por_fase = por_fase[[f for f in ordem if f in por_fase.columns]]
    janelas["fase"] = por_fase.idxmax(axis=1).reindex(janelas.index).fillna(FALSO_POSITIVO)
    janelas["frac_ataque"] = janelas["_alertas_ataque"] / janelas["n_alertas"]

    janelas = janelas.join(por_ids).join(por_codigo).reset_index()
    janelas["inicio"] = pd.to_datetime(janelas["minuto"] * 60, unit="s", utc=True)
    janelas["hora"] = janelas["inicio"].dt.hour
    janelas["dia_semana"] = janelas["inicio"].dt.dayofweek
    janelas["ataque"] = janelas["ataque"].astype(int)
    janelas["ataque_evento"] = janelas["ataque_evento"].astype(int)

    ordem_colunas = [
        *CHAVE_JANELA,
        "inicio",
        "tipo_host",
        "hora",
        "dia_semana",
        "n_alertas",
        "tipos_alerta",
        "entropia_tipos",
        "intervalo_medio_s",
        *por_ids.columns,
        "nivel_wazuh_max",
        "severidade_suricata_mais_grave",
        *por_codigo.columns,
        "fase",
        "ataque",
        "frac_ataque",
        "ataque_evento",
    ]
    return janelas[ordem_colunas]


def dicionario_janelas(janelas: pd.DataFrame) -> pd.DataFrame:
    """Dicionário da tabela de janelas: descrição, tipo de dado e papel de cada coluna.

    O `papel` diz como a coluna entra na modelagem: `chave` (identifica a janela),
    `entrada`, `excluir` (fica na tabela, mas não entra no modelo) ou `alvo`.
    """
    fixas = {
        "cenario": ("Rede simulada (define treino e teste)", "Nominal", "chave"),
        "host": ("Máquina que gerou os alertas", "Nominal", "chave"),
        "minuto": ("Início da janela em minutos desde a época (UTC)", "Temporal", "chave"),
        "inicio": ("Início da janela (data e hora, UTC)", "Temporal", "chave"),
        "tipo_host": ("Tipo do host, comparável entre cenários", "Nominal", "entrada"),
        "hora": ("Hora do dia do início da janela (UTC)", "Temporal", "entrada"),
        "dia_semana": ("Dia da semana (0 = segunda-feira)", "Temporal", "excluir"),
        "n_alertas": ("Alertas na janela", "Discreta", "entrada"),
        "tipos_alerta": ("Tipos de alerta distintos na janela", "Discreta", "entrada"),
        "entropia_tipos": ("Entropia dos tipos de alerta na janela (bits)", "Contínua", "entrada"),
        "intervalo_medio_s": (
            "Intervalo médio entre alertas consecutivos do host (s)",
            "Contínua",
            "entrada",
        ),
        "nivel_wazuh_max": (
            "Maior nível do Wazuh na janela (vazio = só AMiner)",
            "Ordinal",
            "entrada",
        ),
        "severidade_suricata_mais_grave": (
            "Severidade mais grave do Suricata, 1 = mais grave (vazio = sem Suricata)",
            "Ordinal",
            "entrada",
        ),
        "fase": ("Fase de ataque com mais alertas, ou falso positivo", "Ordinal", "alvo"),
        "ataque": ("1 se a janela tem algum alerta de ataque", "Nominal", "alvo"),
        "frac_ataque": ("Fração dos alertas da janela que são de ataque", "Contínua", "alvo"),
        "ataque_evento": (
            "1 se algum alerta tem evento rotulado (rótulo preciso)",
            "Nominal",
            "alvo",
        ),
    }
    linhas = []
    for coluna in janelas.columns:
        if coluna in fixas:
            descricao, tipo, papel = fixas[coluna]
        elif coluna in {"alertas_wazuh", "alertas_suricata", "alertas_aminer"}:
            descricao = f"Alertas do {coluna.removeprefix('alertas_').capitalize()} na janela"
            tipo, papel = "Discreta", "entrada"
        elif coluna.startswith("alertas_"):
            descricao = f"Alertas do tipo {coluna.removeprefix('alertas_')} na janela"
            tipo, papel = "Discreta", "entrada"
        else:
            raise KeyError(f"Coluna sem descrição no dicionário: {coluna}")
        linhas.append((coluna, descricao, tipo, papel))
    return pd.DataFrame(linhas, columns=["variavel", "descricao", "Tipo", "papel"])


def hora_ciclica(hora) -> np.ndarray:
    """Seno e cosseno da hora do dia: 23 h e 0 h ficam vizinhas, como no relógio."""
    angulo = 2 * np.pi * np.asarray(hora, dtype=float).reshape(-1, 1) / 24
    return np.hstack([np.sin(angulo), np.cos(angulo)])


def nomes_hora_ciclica(_transformador, _entrada=None) -> np.ndarray:
    """Nomes das colunas geradas por `hora_ciclica` (para o `FunctionTransformer`)."""
    return np.array(["hora_seno", "hora_cosseno"], dtype=object)


def ler_escalas(pasta_dados: str | Path) -> dict[str, list[str]]:
    """Níveis de cada escala ordinal (`escala.csv`), na ordem."""
    escala = pd.read_csv(Path(pasta_dados) / "escala.csv", sep=";", dtype={"nivel": str})
    escala = escala.sort_values(["coluna", "ordem"])
    return escala.groupby("coluna")["nivel"].apply(list).to_dict()


def codificar_severidades(janelas: pd.DataFrame, escalas: dict) -> tuple[pd.DataFrame, int]:
    """Troca as severidades pelo código da escala (0 = ausente), como no notebook 03.

    Um valor fora da escala do treino vira 0 e é contado, em vez de derrubar o lote.
    """
    X = janelas.copy()
    fora_da_escala = 0
    for coluna, origem in ESCALA_DA_COLUNA.items():
        niveis = pd.to_numeric(pd.Series(escalas[origem])).tolist()
        codigo_do_nivel = {nivel: i + 1 for i, nivel in enumerate(niveis)}
        valores = pd.to_numeric(X[coluna]).astype("Float64")
        codigos = valores.map(codigo_do_nivel)
        fora_da_escala += int((valores.notna() & codigos.isna()).sum())
        X[coluna] = codigos.fillna(0).astype(int)
    return X, fora_da_escala


class PrepararEntrada(TransformerMixin, BaseEstimator):
    """Leva a janela crua (formato de `janelas_1min_host.parquet`) à entrada do pré-processador.

    Faz o que vem antes do `ColumnTransformer` do notebook 03: codifica as severidades pela
    escala ordinal e alinha as colunas às `colunas` do treino. Contagens de tipos de alerta que
    não aparecem na janela valem zero; colunas que o treino não viu ficam de fora. Não aprende
    nada: `escalas` e `colunas` vêm prontas do notebook 03.

    - `escalas`: níveis de `escala.csv` (`ler_escalas`), inclusive a ordem das fases;
    - `colunas`: as colunas de entrada do pré-processador (`feature_names_in_`).
    """

    def __init__(self, escalas: dict, colunas: list[str]):
        self.escalas = escalas
        self.colunas = colunas

    def fit(self, X, y=None):
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        codificado, _ = codificar_severidades(X, self.escalas)
        entrada = codificado.reindex(columns=list(self.colunas))
        contagens = [c for c in entrada.columns if c.startswith("alertas_")]
        entrada[contagens] = entrada[contagens].fillna(0)
        return entrada

    def __sklearn_is_fitted__(self) -> bool:
        return True
