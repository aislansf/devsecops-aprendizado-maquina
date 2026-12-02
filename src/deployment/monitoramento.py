"""Medidas de monitoramento do modelo em produção (notebook 06).

O **PSI** (*Population Stability Index*, índice de estabilidade da população) compara a
distribuição de uma variável em produção com a do treino. As faixas de leitura usuais:

- abaixo de 0,10: estável;
- de 0,10 a 0,25: atenção, a distribuição começou a mudar;
- acima de 0,25: mudança forte; o modelo pode estar vendo uma rede diferente da do treino.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MINIMO = 1e-4  # proporção mínima de cada faixa, para o log não explodir com faixas vazias


def _psi(proporcao_referencia: np.ndarray, proporcao_atual: np.ndarray) -> float:
    r = np.clip(proporcao_referencia, MINIMO, None)
    a = np.clip(proporcao_atual, MINIMO, None)
    return float(np.sum((a - r) * np.log(a / r)))


def indice_estabilidade(referencia, atual, n_faixas: int = 10) -> float:
    """PSI de uma variável numérica, com faixas pelos quantis da referência (o treino).

    Variáveis com muitos valores repetidos (contagens com muito zero) ficam com menos faixas:
    os quantis iguais se fundem.
    """
    referencia = np.asarray(referencia, dtype=float)
    atual = np.asarray(atual, dtype=float)
    cortes = np.unique(np.quantile(referencia, np.linspace(0, 1, n_faixas + 1)))
    if len(cortes) < 2:  # referência constante: só há "igual" ou "diferente"
        return _psi(
            np.array([1.0, 0.0]),
            np.array([(atual == cortes[0]).mean(), (atual != cortes[0]).mean()]),
        )
    cortes[0], cortes[-1] = -np.inf, np.inf
    r = np.histogram(referencia, cortes)[0] / len(referencia)
    a = np.histogram(atual, cortes)[0] / len(atual)
    return _psi(r, a)


def indice_estabilidade_categorias(referencia, atual) -> float:
    """PSI de uma variável categórica: cada categoria é uma faixa."""
    r = pd.Series(referencia).astype(str).value_counts(normalize=True)
    a = pd.Series(atual).astype(str).value_counts(normalize=True)
    categorias = r.index.union(a.index)
    return _psi(
        r.reindex(categorias, fill_value=0).to_numpy(),
        a.reindex(categorias, fill_value=0).to_numpy(),
    )


def situacao_psi(valor: float) -> str:
    """Leitura do PSI pelas faixas usuais."""
    if valor < 0.10:
        return "estável"
    if valor < 0.25:
        return "atenção"
    return "mudança"
