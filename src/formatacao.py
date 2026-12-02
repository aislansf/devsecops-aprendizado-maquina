"""Formatação de números no padrão brasileiro (1.234.567,89) para textos, tabelas e gráficos."""

from __future__ import annotations

import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, ScalarFormatter

_TROCA = str.maketrans(",.", ".,")


def br(valor, casas: int | None = None) -> str:
    """Formata um número com ponto no milhar e vírgula no decimal.

    Sem `casas`, inteiros saem sem decimais e os demais com 2 casas. Ausentes viram "".
    """
    if valor is None or pd.isna(valor):
        return ""
    if casas is None:
        casas = 0 if float(valor).is_integer() else 2
    return f"{valor:,.{casas}f}".translate(_TROCA)


def br_pct(fracao, casas: int = 1) -> str:
    """Formata uma fração (0,25) como percentual brasileiro ("25,0%")."""
    return f"{br(fracao * 100, casas)}%"


def br_cientifico(valor, casas: int = 2) -> str:
    """Notação científica com vírgula decimal (ex.: p-valores muito pequenos)."""
    if valor is None or pd.isna(valor):
        return ""
    return f"{valor:.{casas}e}".replace(".", ",")


def _rotulo_eixo(valor, _posicao) -> str:
    """Rótulo de eixo: inteiro sem decimais, demais com até 2 casas, sem zeros à direita."""
    if abs(valor - round(valor)) < 1e-9:
        return br(round(valor), 0)
    texto = br(valor, 2).rstrip("0")
    return texto.rstrip(",")


def formatar_eixos_br(fig: Figure) -> Figure:
    """Aplica o padrão brasileiro aos eixos numéricos lineares da figura (inclui colorbars).

    Eixos categóricos e em escala log ficam como estão.
    """
    for ax in fig.axes:
        for eixo in (ax.xaxis, ax.yaxis):
            linear = eixo.get_scale() == "linear"
            if linear and isinstance(eixo.get_major_formatter(), ScalarFormatter):
                eixo.set_major_formatter(FuncFormatter(_rotulo_eixo))
    return fig


def exibir_br(df: pd.DataFrame | pd.Series, casas: int = 2, sem_milhar=(), cientifico=()):
    """Estiliza um DataFrame para exibição no notebook com números no padrão brasileiro.

    - `casas`: casas decimais dos números não inteiros;
    - `sem_milhar`: colunas numéricas exibidas sem separador de milhar (ex.: epoch);
    - `cientifico`: colunas exibidas em notação científica (ex.: p-valor).
    """
    if isinstance(df, pd.Series):
        df = df.to_frame()
    estilo = df.style.format(precision=casas, thousands=".", decimal=",", na_rep="")
    sem_milhar = [c for c in sem_milhar if c in df.columns]
    if sem_milhar:
        estilo = estilo.format(precision=0, thousands="", decimal=",", na_rep="", subset=sem_milhar)
    cientifico = [c for c in cientifico if c in df.columns]
    if cientifico:
        estilo = estilo.format(br_cientifico, subset=cientifico)
    return estilo.format_index(precision=casas, thousands=".", decimal=",")
