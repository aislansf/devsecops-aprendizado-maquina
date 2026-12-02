import numpy as np
import pandas as pd
import pytest

from src.model.regressao import Ingenuo, ganho_sobre_ingenuo, resumo_erros


def _dados():
    X = pd.DataFrame({"n_alertas": [0, 2, 4, 6], "outra": [1, 1, 1, 1]})
    y = np.array([1, 2, 5, 6])
    return X, y


def test_ingenuo_repete_o_bloco_atual():
    X, y = _dados()
    modelo = Ingenuo().fit(X, y)
    assert modelo.predict(X).tolist() == [0, 2, 4, 6]


def test_ingenuo_sem_a_coluna_falha():
    X, y = _dados()
    with pytest.raises(KeyError):
        Ingenuo(coluna="nao_existe").fit(X, y)


def test_ganho_zero_para_o_proprio_ingenuo():
    X, y = _dados()
    assert ganho_sobre_ingenuo(Ingenuo().fit(X, y), X, y) == 0


class _Perfeito:
    def predict(self, X):
        return np.array([1, 2, 5, 6])


def test_ganho_um_para_previsao_perfeita():
    X, y = _dados()
    assert ganho_sobre_ingenuo(_Perfeito(), X, y) == 1


def test_resumo_erros_com_referencia():
    resumo = resumo_erros([1, 2, 5, 6], [1, 2, 5, 6], referencia=[0, 2, 4, 6])
    assert resumo["MAE"] == 0 and resumo["RMSE"] == 0
    assert resumo["ganho de MAE"] == 1 and resumo["ganho de RMSE"] == 1
    # MAE do ingênuo: (1 + 0 + 1 + 0) / 4 = 0,5
    assert resumo_erros([1, 2, 5, 6], [0, 2, 4, 6])["MAE"] == pytest.approx(0.5)
