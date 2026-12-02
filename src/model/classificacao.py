"""Peças de apoio à classificação das janelas (tarefa 2)."""

from __future__ import annotations

import numpy as np
from scipy.special import softmax
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.preprocessing import LabelEncoder
from sklearn.utils.class_weight import compute_sample_weight
from sklearn.utils.metaestimators import available_if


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
