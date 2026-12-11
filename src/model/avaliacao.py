"""Fila de alarmes do SOC: alarmes por janela, incidentes e carga de trabalho.

A política de alarme (notebook 05) escolhe o limiar de P(ataque) pela capacidade do SOC, medida
em **janelas** em alarme falso por rede por dia. Um analista, porém, não abre uma janela de cada
vez: alarmes seguidos do mesmo host são o mesmo caso. Este módulo agrupa as janelas em alarme em
**incidentes** e mede, para cada capacidade, o que a fila custa em incidentes e em horas de
investigação.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

INTERVALO_INCIDENTE = 30  # minutos sem alarme no host que encerram um incidente
MINUTOS_POR_INCIDENTE = 75  # média de uma investigação (Prophet Security, 2026; n = 250)


def dias_de_rede(minutos, cenarios) -> float:
    """Dias de gravação somados nas redes: do primeiro ao último minuto de cada cenário."""
    extensao = pd.DataFrame({"m": minutos, "c": cenarios}).groupby("c")["m"].agg(["min", "max"])
    return float(((extensao["max"] - extensao["min"] + 1) / (60 * 24)).sum())


def agrupar_incidentes(
    chaves: pd.DataFrame, alarme, intervalo: int = INTERVALO_INCIDENTE
) -> np.ndarray:
    """Número do incidente de cada janela, ou −1 se a janela não está em alarme.

    `chaves` tem as colunas `cenario`, `host` e `minuto`. Janelas em alarme do mesmo host, no
    mesmo cenário, com no máximo `intervalo` minutos entre uma e a seguinte, formam um
    incidente.
    """
    alarme = np.asarray(alarme, dtype=bool)
    incidente = np.full(len(chaves), -1, dtype=int)
    if not alarme.any():
        return incidente
    em_alarme = pd.DataFrame(
        {
            "cenario": chaves["cenario"].astype(str).to_numpy()[alarme],
            "host": chaves["host"].astype(str).to_numpy()[alarme],
            "minuto": chaves["minuto"].to_numpy()[alarme],
            "posicao": np.flatnonzero(alarme),
        }
    ).sort_values(["cenario", "host", "minuto"])
    novo = (
        em_alarme["cenario"].ne(em_alarme["cenario"].shift())
        | em_alarme["host"].ne(em_alarme["host"].shift())
        | (em_alarme["minuto"] - em_alarme["minuto"].shift()).gt(intervalo)
    )
    incidente[em_alarme["posicao"].to_numpy()] = novo.cumsum().to_numpy() - 1
    return incidente


def resumo_fila(
    chaves: pd.DataFrame,
    alarme,
    ataque,
    dias: float,
    intervalo: int = INTERVALO_INCIDENTE,
    minutos_por_incidente: float = MINUTOS_POR_INCIDENTE,
) -> dict:
    """Carga da fila por rede por dia: janelas, incidentes e horas de investigação."""
    alarme = np.asarray(alarme, dtype=bool)
    ataque = np.asarray(ataque).astype(bool)
    incidente = agrupar_incidentes(chaves, alarme, intervalo)
    em_alarme = incidente >= 0
    tem_ataque = pd.Series(ataque[em_alarme]).groupby(incidente[em_alarme]).any()
    n_incidentes = len(tem_ataque)
    return {
        "recall": (alarme & ataque).sum() / max(ataque.sum(), 1),
        "precisão": (alarme & ataque).sum() / max(alarme.sum(), 1),
        "janelas em alarme falso por dia": (alarme & ~ataque).sum() / dias,
        "janelas em alarme por dia": alarme.sum() / dias,
        "incidentes por dia": n_incidentes / dias,
        "incidentes falsos por dia": int((~tem_ataque).sum()) / dias,
        "horas de investigação por dia": n_incidentes * minutos_por_incidente / 60 / dias,
    }


def limiar_para_capacidade(p_ataque, ataque, dias: float, capacidade: float, limiares) -> float:
    """Menor limiar cujas janelas em alarme falso por dia cabem na capacidade."""
    p_ataque = np.asarray(p_ataque)
    normal = ~np.asarray(ataque).astype(bool)
    limiares = np.sort(np.asarray(limiares))
    for limiar in limiares:
        if ((p_ataque >= limiar) & normal).sum() / dias <= capacidade:
            return float(limiar)
    return float(limiares[-1])


def fila_por_capacidade(
    capacidades,
    limiares,
    treino: dict,
    teste: dict,
    intervalo: int = INTERVALO_INCIDENTE,
    minutos_por_incidente: float = MINUTOS_POR_INCIDENTE,
) -> pd.DataFrame:
    """Para cada capacidade: limiar escolhido no treino e a fila que ele gera no teste.

    `treino` e `teste` são dicionários com `p_ataque`, `ataque` e `dias`; `teste` também traz
    `chaves` (colunas `cenario`, `host` e `minuto`).
    """
    linhas = []
    for capacidade in capacidades:
        limiar = limiar_para_capacidade(
            treino["p_ataque"], treino["ataque"], treino["dias"], capacidade, limiares
        )
        alarme = np.asarray(teste["p_ataque"]) >= limiar
        linhas.append(
            {
                "capacidade": capacidade,
                "limiar": limiar,
                **resumo_fila(
                    teste["chaves"],
                    alarme,
                    teste["ataque"],
                    teste["dias"],
                    intervalo,
                    minutos_por_incidente,
                ),
            }
        )
    return pd.DataFrame(linhas).set_index("capacidade")
