import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import AdaBoostClassifier
from sklearn.linear_model import Perceptron
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder
from sklearn.tree import DecisionTreeClassifier

from src.model.classificacao import (
    ClassificadorBalanceado,
    ComProbabilidades,
    montar_artefato,
    probabilidades,
)


def _dados():
    rng = np.random.RandomState(0)
    X = np.vstack([rng.normal(0, 1, (90, 2)), rng.normal(5, 1, (10, 2))])
    y = np.array(["normal"] * 90 + ["ataque"] * 10)
    return X, y


def test_classificador_balanceado_devolve_os_nomes_das_classes():
    X, y = _dados()
    modelo = ClassificadorBalanceado(AdaBoostClassifier(random_state=0)).fit(X, y)
    assert set(modelo.predict(X)) <= {"normal", "ataque"}
    assert list(modelo.classes_) == ["ataque", "normal"]
    assert (modelo.predict(X) == y).mean() > 0.95
    assert np.allclose(modelo.predict_proba(X).sum(axis=1), 1)


def test_probabilidades_sem_predict_proba_usa_softmax():
    X, y = _dados()
    modelo = Perceptron(random_state=0).fit(X, y)
    proba = probabilidades(modelo, X)
    assert proba.shape == (100, 2)
    assert np.allclose(proba.sum(axis=1), 1)


def test_com_probabilidades_da_predict_proba_a_quem_nao_tem():
    X, y = _dados()
    envolto = ComProbabilidades(Perceptron(random_state=0)).fit(X, y)
    assert np.allclose(envolto.predict_proba(X), probabilidades(envolto.estimador_, X))
    assert list(envolto.classes_) == ["ataque", "normal"]

    # um modelo já treinado entra sem novo treino, e o clone volta a treinar do zero
    treinado = DecisionTreeClassifier(random_state=0).fit(X, y)
    envolto = ComProbabilidades.ja_ajustado(treinado)
    assert envolto.estimador_ is treinado
    assert np.array_equal(envolto.predict(X), treinado.predict(X))
    assert not hasattr(clone(envolto), "estimador_")


ESCALAS = {"nivel_wazuh": ["3", "6", "10"], "severidade_suricata": ["3", "2", "1"]}


def _janelas():
    return pd.DataFrame(
        {
            "n_alertas": [1, 40, 2, 35],
            "alertas_w_acc_400": [0, 40, 0, 35],
            "alertas_w_sys_dov": [1, 0, 2, 0],
            "nivel_wazuh_max": pd.array([3, 10, 3, 6], dtype="Int64"),
            "severidade_suricata_mais_grave": pd.array([None, 1, None, 2], dtype="Int64"),
            "tipo_host": ["mail", "webserver", "mail", "webserver"],
            "fase": ["falso_positivo", "webshell", "falso_positivo", "webshell"],
        }
    )


def test_artefato_recebe_a_janela_crua_e_repete_o_caminho_do_treino():
    janelas = _janelas()
    entrada = [c for c in janelas.columns if c != "fase"]
    preparado = janelas.assign(
        nivel_wazuh_max=[1, 3, 1, 2], severidade_suricata_mais_grave=[0, 3, 0, 2]
    )[entrada]
    pre = ColumnTransformer(
        [
            ("numericas", MinMaxScaler(), entrada[:-1]),
            ("nominal", OneHotEncoder(sparse_output=False), ["tipo_host"]),
        ],
        verbose_feature_names_out=False,
    ).set_output(transform="pandas")
    X = pre.fit_transform(preparado)
    atributos = [c for c in X.columns if c != "alertas_w_sys_dov"]
    modelo = Perceptron(random_state=0).fit(X[atributos], janelas["fase"])

    artefato = montar_artefato(modelo, atributos, pre, ESCALAS)

    # a janela crua não traz uma contagem (vale zero) e traz uma que o treino não viu
    crua = janelas.drop(columns=["fase", "alertas_w_sys_dov"]).assign(alertas_s_nov=[0, 1, 0, 0])
    esperado = probabilidades(
        modelo, pre.transform(preparado.assign(alertas_w_sys_dov=0))[atributos]
    )
    assert np.allclose(artefato.predict_proba(crua), esperado)
    assert list(artefato.classes_) == ["falso_positivo", "webshell"]
    assert list(artefato.predict(crua)) == list(modelo.predict(X[atributos]))
    # o fim do artefato recebe a base já preparada
    assert np.allclose(artefato[-2:].predict_proba(X), probabilidades(modelo, X[atributos]))
