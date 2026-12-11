"""Leitura da base preparada e da divisão por cenário, comum às tarefas de modelagem.

A base preparada (`janelas_1min_host_preparado.parquet`, gerada pelo notebook 03) tem, nesta
ordem: as chaves da janela e a coluna `conjunto`, os atributos já escalonados e os rótulos.
Os atributos são, por construção, as colunas entre `conjunto` e `fase`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, MetaEstimatorMixin, TransformerMixin, clone, is_classifier
from sklearn.pipeline import Pipeline
from sklearn.utils import get_tags
from sklearn.utils.metaestimators import available_if

from src.data.janelas import PrepararEntrada

PRIMEIRO_ROTULO = "fase"
COLUNA_CONJUNTO = "conjunto"
ROTULOS = ["fase", "ataque", "frac_ataque", "ataque_evento"]


def colunas_atributos(base: pd.DataFrame) -> list[str]:
    """Colunas de atributos da base preparada: as que ficam entre `conjunto` e `fase`."""
    colunas = list(base.columns)
    inicio = colunas.index(COLUNA_CONJUNTO) + 1
    fim = colunas.index(PRIMEIRO_ROTULO)
    if fim <= inicio:
        raise ValueError("A base não tem atributos entre `conjunto` e `fase`.")
    return colunas[inicio:fim]


def carregar_base_preparada(pasta: str | Path = "../data/processed") -> pd.DataFrame:
    """Lê `janelas_1min_host_preparado.parquet` e confere a divisão contra `split_cenarios.json`."""
    pasta = Path(pasta)
    base = pd.read_parquet(pasta / "janelas_1min_host_preparado.parquet")
    split = ler_split(pasta)
    no_teste = base["cenario"].astype(str).isin(split["teste"])
    esperado = no_teste.map({True: "teste", False: "treino"})
    if not (esperado == base[COLUNA_CONJUNTO]).all():
        raise ValueError("A coluna `conjunto` não bate com split_cenarios.json.")
    return base


def ler_split(pasta: str | Path = "../data/processed") -> dict:
    """Cenários de treino e de teste gravados pelo notebook 03."""
    return json.loads((Path(pasta) / "split_cenarios.json").read_text(encoding="utf-8"))


def ordem_das_fases(pasta: str | Path = "../data/processed") -> list[str]:
    """Fases na ordem da cadeia do ataque (`escala.csv`), começando por `falso_positivo`."""
    escala = pd.read_csv(Path(pasta) / "escala.csv", sep=";", dtype={"nivel": str})
    return escala.loc[escala["coluna"].eq("fase")].sort_values("ordem")["nivel"].tolist()


# ---------------------------------------------------------------------------
# Modo rápido: uma rodada curta só para validar a estrutura dos notebooks
# ---------------------------------------------------------------------------


def grade_rapida(grade):
    """Reduz uma grade de hiperparâmetros à primeira combinação (dicionário ou lista deles)."""
    if grade is None:
        return None
    if isinstance(grade, list):
        return [grade_rapida(grade[0])] if grade else grade
    return {parametro: list(valores)[:1] for parametro, valores in grade.items()}


def n_combinacoes(grade) -> int:
    """Quantas combinações uma grade (dicionário ou lista de dicionários) testa."""
    if not grade:
        return 0
    if isinstance(grade, list):
        return sum(n_combinacoes(g) for g in grade)
    return math.prod(len(list(v)) for v in grade.values())


def amostra_rapida(df: pd.DataFrame, por, frac: float, random_state=None) -> pd.DataFrame:
    """Sorteia `frac` das linhas de cada grupo de `por`, com pelo menos uma linha por grupo.

    Mantém todos os grupos (cenários, fases raras) e a ordem original das linhas.
    """
    if not 0 < frac <= 1:
        raise ValueError("frac precisa estar em (0, 1].")
    partes = [
        g.sample(max(1, math.ceil(len(g) * frac)), random_state=random_state)
        for _, g in df.groupby(por, observed=True, sort=False)
    ]
    return df.loc[pd.concat(partes).index.sort_values()]


# ---------------------------------------------------------------------------
# Treino em amostra: para modelos cujo custo cresce com n² ou n³
# ---------------------------------------------------------------------------


def _tem(metodo):
    return lambda self: hasattr(self.estimador, metodo)


class TreinoEmAmostra(MetaEstimatorMixin, BaseEstimator):
    """Treina o `estimador` em no máximo `n_max` linhas sorteadas do treino.

    Serve para modelos que não cabem no tempo com dezenas de milhares de linhas (SVM com
    kernel, processo gaussiano, regressão quantílica). Para classificadores, o sorteio é
    estratificado com teto por classe: as classes raras entram inteiras. A previsão usa o
    modelo treinado na amostra, para qualquer número de linhas.
    """

    def __init__(self, estimador, n_max=5000, random_state=None):
        self.estimador = estimador
        self.n_max = n_max
        self.random_state = random_state

    def _indices(self, n, y):
        rng = np.random.RandomState(self.random_state)
        if n <= self.n_max:
            return np.arange(n)
        if y is not None and is_classifier(self.estimador):
            y = np.asarray(y)
            classes = np.unique(y)
            teto = math.ceil(self.n_max / len(classes))
            partes = []
            for c in classes:
                da_classe = np.flatnonzero(y == c)
                tamanho = min(len(da_classe), teto)
                partes.append(rng.choice(da_classe, tamanho, replace=False))
            return np.sort(np.concatenate(partes))
        return np.sort(rng.choice(n, self.n_max, replace=False))

    def fit(self, X, y=None):
        idx = self._indices(len(X), y)
        X_amostra = X.iloc[idx] if hasattr(X, "iloc") else np.asarray(X)[idx]
        if y is None:
            self.estimador_ = clone(self.estimador).fit(X_amostra)
        else:
            y_amostra = y.iloc[idx] if hasattr(y, "iloc") else np.asarray(y)[idx]
            self.estimador_ = clone(self.estimador).fit(X_amostra, y_amostra)
        self.n_treino_ = len(idx)
        if hasattr(self.estimador_, "classes_"):
            self.classes_ = self.estimador_.classes_
        return self

    def predict(self, X):
        return self.estimador_.predict(X)

    @available_if(_tem("predict_proba"))
    def predict_proba(self, X):
        return self.estimador_.predict_proba(X)

    @available_if(_tem("decision_function"))
    def decision_function(self, X):
        return self.estimador_.decision_function(X)

    @available_if(_tem("score_samples"))
    def score_samples(self, X):
        return self.estimador_.score_samples(X)

    def __sklearn_tags__(self):
        tags = super().__sklearn_tags__()
        interno = get_tags(self.estimador)
        tags.estimator_type = interno.estimator_type
        tags.classifier_tags = interno.classifier_tags
        tags.regressor_tags = interno.regressor_tags
        return tags


# ---------------------------------------------------------------------------
# Artefatos autossuficientes: da janela crua à saída do modelo
# ---------------------------------------------------------------------------


class SelecionarColunas(TransformerMixin, BaseEstimator):
    """Recorta as `colunas` que o modelo usa, na ordem do treino."""

    def __init__(self, colunas: list[str]):
        self.colunas = colunas

    def fit(self, X, y=None):
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        return X[list(self.colunas)]

    def get_feature_names_out(self, input_features=None) -> np.ndarray:
        return np.asarray(self.colunas, dtype=object)

    def __sklearn_is_fitted__(self) -> bool:
        return True


def como_no_treino(estimador, X):
    """`X` no tipo com que o estimador foi treinado: `DataFrame` se ele guardou os nomes das
    colunas (`feature_names_in_`), matriz do NumPy se não. Evita o aviso do scikit-learn."""
    return X if hasattr(estimador, "feature_names_in_") else np.asarray(X)


def pipeline_de_janela(preprocessador, escalas: dict, atributos: list[str], final) -> Pipeline:
    """`Pipeline` que recebe a janela crua (formato de `janelas_1min_host.parquet`).

    Os três primeiros passos são os mesmos nos modelos de janela; `final` é o par
    (nome, estimador já ajustado) que recebe os atributos:

    1. `entrada`: severidades pela escala ordinal e colunas do treino (`PrepararEntrada`);
    2. `preprocessador`: o `ColumnTransformer` do notebook 03;
    3. `colunas`: os atributos que o modelo usa (`SelecionarColunas`).

    Para a base já preparada do notebook 03, use só o fim: `artefato[-2:]`.
    """
    return Pipeline(
        [
            ("entrada", PrepararEntrada(escalas, list(preprocessador.feature_names_in_))),
            ("preprocessador", preprocessador),
            ("colunas", SelecionarColunas(list(atributos))),
            final,
        ]
    )
