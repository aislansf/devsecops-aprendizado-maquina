"""Blocos de 10 minutos por host em grade completa: a unidade da tarefa de predição.

As janelas de 1 minuto só existem quando há alerta. Para prever "quantos alertas virão nos
próximos 10 minutos", os minutos sem alerta também contam (valem zero): a grade de blocos
vai do primeiro ao último bloco de cada cenário, para cada host que aparece no cenário.

Os atributos de um bloco usam só o que já aconteceu até o fim dele (o próprio bloco e os
anteriores). O alvo é o total de alertas do bloco seguinte. A fase e o rótulo de ataque
ficam na tabela apenas para avaliar o erro por tipo de bloco; nunca são atributos.
"""

from __future__ import annotations

import pandas as pd

CHAVE_BLOCO = ["cenario", "host", "bloco"]
CONTAGENS_IDS = ["alertas_wazuh", "alertas_suricata", "alertas_aminer"]
FALSO_POSITIVO = "falso_positivo"


def _colunas_codigo(janelas: pd.DataFrame) -> list[str]:
    """Colunas de contagem por tipo de alerta (`alertas_<codigo>`), sem as de IDS."""
    return [c for c in janelas.columns if c.startswith("alertas_") and c not in CONTAGENS_IDS]


def _fase_do_bloco(janelas: pd.DataFrame) -> pd.Series:
    """Fase de ataque com mais alertas no bloco; `falso_positivo` se não houver ataque."""
    ataque = janelas[janelas["fase"].astype(str) != FALSO_POSITIVO]
    if ataque.empty:
        return pd.Series(dtype=object)
    soma = (
        ataque.assign(fase=ataque["fase"].astype(str))
        .groupby([*CHAVE_BLOCO, "fase"])["n_alertas"]
        .sum()
        .reset_index()
        .sort_values([*CHAVE_BLOCO, "n_alertas"], ascending=[True, True, True, False])
    )
    return soma.drop_duplicates(CHAVE_BLOCO).set_index(CHAVE_BLOCO)["fase"]


def montar_blocos(janelas: pd.DataFrame, minutos: int = 10) -> pd.DataFrame:
    """Agrega as janelas de 1 minuto em blocos de `minutos` por host, em grade completa.

    Colunas devolvidas: `cenario`, `host`, `tipo_host`, `bloco` (início em minutos desde a
    época dividido por `minutos`), `inicio` (UTC), `hora`, `n_alertas`, contagens por IDS,
    `tipos_alerta` (tipos distintos no bloco), `minutos_com_alerta`, `alertas_ultimo_minuto`
    (alertas no último minuto do bloco: a rajada ainda está acontecendo?), `nivel_wazuh_max`
    (0 = nenhum alerta do Wazuh; os níveis reais começam em 3), `ataque` (0/1) e `fase`.
    """
    if minutos < 1:
        raise ValueError("`minutos` precisa ser pelo menos 1.")
    j = janelas.assign(
        cenario=janelas["cenario"].astype(str),
        host=janelas["host"].astype(str),
        bloco=janelas["minuto"] // minutos,
    )
    codigos = _colunas_codigo(j)

    grupos = j.groupby(CHAVE_BLOCO)
    agregado = grupos[["n_alertas", *CONTAGENS_IDS]].sum()
    agregado["tipos_alerta"] = (grupos[codigos].sum() > 0).sum(axis=1)
    agregado["minutos_com_alerta"] = grupos.size()
    ultimo = j["minuto"] % minutos == minutos - 1
    agregado["alertas_ultimo_minuto"] = j[ultimo].groupby(CHAVE_BLOCO)["n_alertas"].sum()
    agregado["nivel_wazuh_max"] = grupos["nivel_wazuh_max"].max().astype("float")
    agregado["ataque"] = grupos["ataque"].max()

    # Grade: todos os blocos do cenário para cada host que aparece nele
    limites = j.groupby("cenario")["bloco"].agg(["min", "max"])
    hosts = j[["cenario", "host"]].drop_duplicates()
    grade = [
        pd.MultiIndex.from_product(
            [[c], sorted(hosts.loc[hosts["cenario"] == c, "host"]), range(lo, hi + 1)],
            names=CHAVE_BLOCO,
        )
        for c, (lo, hi) in limites.iterrows()
    ]
    indice = grade[0].append(grade[1:]) if len(grade) > 1 else grade[0]
    blocos = agregado.reindex(indice)

    contagens = [
        "n_alertas",
        *CONTAGENS_IDS,
        "tipos_alerta",
        "minutos_com_alerta",
        "alertas_ultimo_minuto",
        "ataque",
    ]
    blocos[contagens] = blocos[contagens].fillna(0).astype("int64")
    blocos["nivel_wazuh_max"] = blocos["nivel_wazuh_max"].fillna(0.0)
    blocos["fase"] = _fase_do_bloco(j).reindex(blocos.index).fillna(FALSO_POSITIVO)
    blocos = blocos.reset_index()

    tipo = j.drop_duplicates(["cenario", "host"]).set_index(["cenario", "host"])["tipo_host"]
    blocos.insert(
        2,
        "tipo_host",
        tipo.reindex(pd.MultiIndex.from_frame(blocos[["cenario", "host"]])).astype(str).to_numpy(),
    )
    blocos.insert(4, "inicio", pd.to_datetime(blocos["bloco"] * minutos * 60, unit="s", utc=True))
    blocos.insert(5, "hora", blocos["inicio"].dt.hour.astype("int64"))
    return blocos


def adicionar_defasagens(
    blocos: pd.DataFrame, defasagens: int = 5, janela: int = 6
) -> pd.DataFrame:
    """Acrescenta o histórico de cada host, sem olhar para o futuro.

    - `n_alertas_lag<k>`: alertas do bloco b − k (0 antes do início da gravação);
    - `soma_ultima_hora` e `media_ultima_hora`: soma e média dos `janela` blocos até b;
    - `blocos_desde_alerta`: blocos desde o último com alerta (0 se o bloco atual tem alerta;
      antes do primeiro alerta, conta desde o início da série).
    """
    b = blocos.sort_values(CHAVE_BLOCO).reset_index(drop=True)
    por_host = b.groupby(["cenario", "host"], sort=False)["n_alertas"]
    for k in range(1, defasagens + 1):
        b[f"n_alertas_lag{k}"] = por_host.shift(k).fillna(0).astype("int64")
    soma = por_host.transform(lambda s: s.rolling(janela, min_periods=1).sum())
    b["soma_ultima_hora"] = soma.astype("int64")
    b["media_ultima_hora"] = soma / janela

    posicao = b.groupby(["cenario", "host"], sort=False).cumcount()
    ultima = posicao.where(b["n_alertas"] > 0)
    ultima = ultima.groupby([b["cenario"], b["host"]], sort=False).ffill()
    b["blocos_desde_alerta"] = (posicao - ultima.fillna(-1)).astype("int64")
    sem_alerta_ainda = ultima.isna()
    b.loc[sem_alerta_ainda, "blocos_desde_alerta"] = posicao[sem_alerta_ainda] + 1
    return b


def adicionar_alvo(blocos: pd.DataFrame) -> pd.DataFrame:
    """Alvo do bloco b: `alvo_n_alertas` (alertas em b + 1), mais `alvo_ataque` e `alvo_fase`.

    O último bloco de cada host fica com alvo vazio: é o "próximo bloco" ainda desconhecido.
    """
    b = blocos.sort_values(CHAVE_BLOCO).reset_index(drop=True)
    por_host = b.groupby(["cenario", "host"], sort=False)
    b["alvo_n_alertas"] = por_host["n_alertas"].shift(-1).astype("Int64")
    b["alvo_ataque"] = por_host["ataque"].shift(-1).astype("Int64")
    b["alvo_fase"] = por_host["fase"].shift(-1)
    return b
