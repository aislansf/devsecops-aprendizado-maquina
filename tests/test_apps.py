"""Roda os apps Streamlit sem navegador (`AppTest`) com os modelos gravados em `models/`.

Os modelos e os dados não são versionados: cada teste é pulado se o que ele precisa não
existir. O app de regressão também é testado com um modelo pequeno treinado aqui mesmo.
"""

import joblib
import numpy as np
import pandas as pd
import pytest
import streamlit as st
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from streamlit.testing.v1 import AppTest

from src.deployment import entradas
from src.deployment.entradas import ATRIBUTOS_REGRESSAO, PASTA_DADOS, PASTA_MODELOS

PASTA_APPS = "src/deployment/"
APPS_DE_JANELA = {
    "app_classificacao.py": "classificacao_fase.joblib",
    "app_agrupamento.py": "agrupamento_janelas.joblib",
    "app_anomalia.py": "anomalia_janelas.joblib",
}


def _saidas(at) -> list[str]:
    return [e.value for lista in (at.error, at.success, at.info) for e in lista]


@pytest.fixture(autouse=True)
def _limpa_cache():
    st.cache_resource.clear()
    st.cache_data.clear()
    yield
    st.cache_resource.clear()
    st.cache_data.clear()


@pytest.mark.parametrize("app, arquivo", APPS_DE_JANELA.items())
def test_app_de_janela_preve_um_exemplo_real(app, arquivo):
    # o modelo leva dentro o pré-processamento; os dados processados dão os exemplos reais
    precisa = [PASTA_MODELOS / arquivo, PASTA_DADOS / "janelas_1min_host.parquet"]
    if not all(p.exists() for p in precisa):
        pytest.skip("modelo ou dados processados ausentes")

    at = AppTest.from_file(PASTA_APPS + app, default_timeout=120).run()
    assert not at.exception
    exemplo = at.selectbox(key="exemplo")
    exemplo.set_value(exemplo.options[1]).run()
    at.button[0].click().run()

    assert not at.exception
    assert any("Esta janela" in s for s in _saidas(at))


@pytest.mark.parametrize("app", APPS_DE_JANELA)
def test_app_de_janela_avisa_janela_sem_alerta(app):
    if not (PASTA_MODELOS / APPS_DE_JANELA[app]).exists():
        pytest.skip("modelo ausente")
    at = AppTest.from_file(PASTA_APPS + app, default_timeout=120).run()
    at.button[0].click().run()
    assert not at.exception
    assert at.warning and not _saidas(at)


def _modelo_de_regressao_pequeno(pasta):
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.integers(0, 20, size=(40, len(ATRIBUTOS_REGRESSAO) - 1)))
    X.columns = ATRIBUTOS_REGRESSAO[:-1]
    X["tipo_host"] = rng.choice(["mail", "vpn"], size=len(X))
    pipeline = Pipeline(
        [
            (
                "preprocessador",
                ColumnTransformer(
                    [("nominais", OneHotEncoder(handle_unknown="ignore"), ["tipo_host"])],
                    remainder="passthrough",
                ),
            ),
            ("modelo", Ridge()),
        ]
    ).fit(X, X["n_alertas"] * 2)
    joblib.dump(pipeline, pasta / "regressao_alertas_10min.joblib")


def test_app_de_regressao_preve_com_o_modelo_gravado(tmp_path, monkeypatch):
    _modelo_de_regressao_pequeno(tmp_path)
    monkeypatch.setattr(entradas, "PASTA_MODELOS", tmp_path)

    at = AppTest.from_file(PASTA_APPS + "app_regressao.py", default_timeout=60).run()
    assert not at.exception
    assert at.selectbox(key="tipo_host").options == ["mail", "vpn"]
    at.number_input(key="alertas_wazuh").set_value(10)
    at.number_input(key="tipos_alerta").set_value(1)
    at.number_input(key="minutos_com_alerta").set_value(2)
    at.button[0].click().run()

    assert not at.exception
    assert at.metric[0].label == "Alertas previstos nos próximos 10 minutos"

    at.select_slider(key="horizonte").set_value(60)
    at.button[0].click().run()
    assert not at.exception
    assert at.metric[0].label == "Alertas previstos nos próximos 60 minutos"


def test_app_de_regressao_sem_modelo_explica_como_gerar(tmp_path, monkeypatch):
    monkeypatch.setattr(entradas, "PASTA_MODELOS", tmp_path)
    at = AppTest.from_file(PASTA_APPS + "app_regressao.py", default_timeout=60).run()
    assert not at.exception
    assert "04-2-modelagem-regressao.ipynb" in at.error[0].value
