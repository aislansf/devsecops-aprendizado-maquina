"""Peças de apoio à classificação das janelas (tarefa 2)."""

from __future__ import annotations

import numpy as np
from scipy.special import softmax
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder
from sklearn.utils.class_weight import compute_sample_weight
from sklearn.utils.metaestimators import available_if

# `SelecionarColunas` também é importado daqui pelos arquivos gravados antes de ir para `base`
from src.model.base import SelecionarColunas, pipeline_de_janela

__all__ = [
    "ClassificadorBalanceado",
    "ComProbabilidades",
    "SelecionarColunas",
    "montar_artefato",
    "probabilidades",
]


def _tem(metodo):
    return lambda self: hasattr(self.estimador, metodo)


class ClassificadorBalanceado(ClassifierMixin, BaseEstimator):
    """Dá a qualquer classificador o efeito de `class_weight="balanced"` e rótulos inteiros.

    - XGBoost e CatBoost exigem classes numeradas de 0 a k − 1: o `LabelEncoder` traduz os
      nomes das fases na ida e na volta;
    - XGBoost e AdaBoost não têm `class_weight`: cada janela recebe um peso inversamente
      proporcional ao tamanho da sua classe (`compute_sample_weight("balanced")`), o mesmo
      efeito do `class_weight="balanced"` dos outros modelos.
    """

    def __init__(self, estimador, balancear=True):
        self.estimador = estimador
        self.balancear = balancear

    def fit(self, X, y):
        self.codificador_ = LabelEncoder().fit(y)
        self.classes_ = self.codificador_.classes_
        y_codificado = self.codificador_.transform(y)
        pesos = compute_sample_weight("balanced", y) if self.balancear else None
        self.estimador_ = clone(self.estimador).fit(X, y_codificado, sample_weight=pesos)
        return self

    def predict(self, X):
        codigos = np.asarray(self.estimador_.predict(X)).ravel().astype(int)
        return self.classes_[codigos]

    @available_if(_tem("predict_proba"))
    def predict_proba(self, X):
        return self.estimador_.predict_proba(X)


def probabilidades(modelo, X) -> np.ndarray:
    """Probabilidade de cada classe; para modelos sem `predict_proba`, a *softmax* das notas.

    O Perceptron e o SVM sem `probability=True` só dão uma nota por classe
    (`decision_function`). A *softmax* transforma as notas em números entre 0 e 1 que somam 1:
    servem para ordenar a fila de revisão, mas não são probabilidades calibradas.
    """
    if hasattr(modelo, "predict_proba"):
        return modelo.predict_proba(X)
    notas = modelo.decision_function(X)
    if notas.ndim == 1:  # caso binário: uma nota só, a da classe positiva
        notas = np.column_stack([-notas, notas])
    return softmax(notas, axis=1)


class ComProbabilidades(ClassifierMixin, BaseEstimator):
    """Dá `predict_proba` a qualquer classificador: a dele ou, se não houver, `probabilidades`.

    O vencedor do notebook 04-1 pode ser um modelo sem `predict_proba` (Perceptron, SVM). Com
    este envoltório, quem usa o arquivo chama sempre `predict_proba`, sem saber qual venceu.
    `ja_ajustado` envolve um modelo já treinado; `fit` treina uma cópia de `estimador`.
    """

    def __init__(self, estimador):
        self.estimador = estimador

    def fit(self, X, y):
        self.estimador_ = clone(self.estimador).fit(X, y)
        self.classes_ = np.asarray(self.estimador_.classes_)
        return self

    @classmethod
    def ja_ajustado(cls, estimador) -> ComProbabilidades:
        envoltorio = cls(estimador)
        envoltorio.estimador_ = estimador
        envoltorio.classes_ = np.asarray(estimador.classes_)
        return envoltorio

    def predict(self, X):
        return self.estimador_.predict(X)

    def predict_proba(self, X) -> np.ndarray:
        return probabilidades(self.estimador_, X)


def montar_artefato(modelo, atributos: list[str], preprocessador, escalas: dict) -> Pipeline:
    """O arquivo `models/classificacao_fase.joblib`: da janela crua à probabilidade das fases.

    Junta, já ajustados, tudo o que uma janela nova precisa (`pipeline_de_janela`): as escalas
    ordinais, o pré-processador do notebook 03, os atributos e, no passo `modelo`, o vencedor
    do notebook 04-1 com `predict_proba` garantido.

    `predict_proba` e `predict` recebem janelas no formato de `janelas_1min_host.parquet`;
    `classes_` são as fases. Para a base já preparada do notebook 03, use só o fim:
    `artefato[-2:]` (colunas e modelo).
    """
    final = ("modelo", ComProbabilidades.ja_ajustado(modelo))
    return pipeline_de_janela(preprocessador, escalas, atributos, final)
