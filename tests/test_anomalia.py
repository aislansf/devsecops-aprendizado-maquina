import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import GridSearchCV
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder

from src.model.anomalia import (
    AutoencoderDetector,
    DetectorComLimiar,
    IQRDetector,
    NormaisPorCenario,
    ZScoreDetector,
    metricas_detector,
    montar_artefato,
    score_anomalia,
    tempo_ate_primeiro_alarme,
)


def _normais(n=300, semente=0):
    rng = np.random.default_rng(semente)
    return rng.normal(0, 1, (n, 3))


@pytest.mark.parametrize(
    "detector",
    [
        ZScoreDetector(),
        ZScoreDetector(robust=True),
        IQRDetector(),
        IQRDetector(aggregation="sum"),
        AutoencoderDetector(hidden_layer_sizes=(4,), max_iter=200, random_state=0),
    ],
)
def test_detector_marca_o_ponto_distante_e_poupa_o_central(detector):
    X = _normais()
    detector.fit(X)
    novos = np.array([[0.0, 0.0, 0.0], [12.0, 0.0, 0.0]])
    score = score_anomalia(detector, novos)
    assert score[1] > score[0]
    assert detector.predict(novos)[1] == -1
    assert detector.predict(novos[:1])[0] == 1


def test_zscore_coluna_constante_no_treino_vira_anomalia_quando_aparece():
    X = np.column_stack([_normais()[:, 0], np.zeros(300)])
    detector = ZScoreDetector(robust=True).fit(X)
    assert detector.predict(np.array([[0.0, 0.5]]))[0] == -1
    assert detector.predict(np.array([[0.0, 0.0]]))[0] == 1


def test_iqr_score_em_iqrs_alem_da_cerca():
    X = np.arange(1, 101, dtype=float).reshape(-1, 1)  # Q1 = 25,75; Q3 = 75,25; IQR = 49,5
    detector = IQRDetector(k=1.5).fit(X)
    assert score_anomalia(detector, np.array([[50.0]]))[0] == 0
    acima = 75.25 + 1.5 * 49.5 + 49.5  # um IQR além da cerca
    assert score_anomalia(detector, np.array([[acima]]))[0] == pytest.approx(1.0)


def test_normais_por_cenario_treina_so_com_normais_dos_outros_cenarios():
    y = np.array([0, 1, 0, 0, 1, 0])
    grupos = np.array(["a", "a", "b", "b", "c", "c"])
    dobras = list(NormaisPorCenario().split(np.zeros((6, 1)), y, grupos))
    assert NormaisPorCenario().get_n_splits(groups=grupos) == 3
    assert len(dobras) == 3
    treino, teste = dobras[0]
    assert teste.tolist() == [0, 1]
    assert treino.tolist() == [2, 3, 5]
    for treino, teste in dobras:
        assert (y[treino] == 0).all()
        assert set(grupos[treino]).isdisjoint(grupos[teste])


def test_normais_por_cenario_exige_rotulo_e_grupo():
    with pytest.raises(ValueError):
        list(NormaisPorCenario().split(np.zeros((2, 1)), None, np.array(["a", "b"])))


def test_grid_search_com_normais_por_cenario():
    rng = np.random.default_rng(1)
    X = rng.normal(0, 1, (120, 2))
    y = np.zeros(120, dtype=int)
    y[::10] = 1
    X[y == 1] += 8
    grupos = np.repeat(["a", "b", "c"], 40)
    busca = GridSearchCV(
        ZScoreDetector(),
        {"robust": [False, True]},
        scoring=metricas_detector(),
        refit=False,
        cv=NormaisPorCenario(),
    ).fit(X, y, groups=grupos)
    assert busca.cv_results_["mean_test_average_precision"].max() == pytest.approx(1.0)


def test_tempo_ate_primeiro_alarme():
    janelas = pd.DataFrame({"cenario": ["a", "a", "a", "b"], "minuto": [10, 12, 15, 10]})
    alarme = np.array([False, True, True, True])
    fases = pd.DataFrame(
        {
            "cenario": ["a", "a"],
            "fase": ["varredura_rede", "webshell"],
            "inicio": [10 * 60, 20 * 60],
            "fim": [16 * 60 + 30, 21 * 60],
        }
    )
    resultado = tempo_ate_primeiro_alarme(janelas, alarme, fases)
    assert resultado["atraso_min"].iloc[0] == 2
    assert resultado["janelas_em_alarme"].iloc[0] == 2
    assert resultado["duracao_min"].iloc[0] == 7
    assert np.isnan(resultado["atraso_min"].iloc[1])


ESCALAS = {"nivel_wazuh": ["3", "6", "10"], "severidade_suricata": ["3", "2", "1"]}


def _janelas_e_preprocessador():
    """Janelas cruas de dois comportamentos e um pré-processador ajustado nelas."""
    rng = np.random.default_rng(0)
    n = 40
    rotina = rng.random(n) < 0.8
    janelas = pd.DataFrame(
        {
            "n_alertas": np.where(rotina, 1, 40),
            "alertas_w_acc_400": np.where(rotina, 0, 40),
            "alertas_w_sys_dov": np.where(rotina, 1, 0),
            "nivel_wazuh_max": pd.array(np.where(rotina, 3, 10), dtype="Int64"),
            "severidade_suricata_mais_grave": pd.array([None] * n, dtype="Int64"),
            "tipo_host": np.where(rotina, "mail", "webserver"),
        }
    )
    entrada = list(janelas.columns)
    preparado = janelas.assign(
        nivel_wazuh_max=np.where(rotina, 1, 3), severidade_suricata_mais_grave=0
    )
    pre = ColumnTransformer(
        [
            ("numericas", MinMaxScaler(), entrada[:-1]),
            ("nominal", OneHotEncoder(sparse_output=False), ["tipo_host"]),
        ],
        verbose_feature_names_out=False,
    ).set_output(transform="pandas")
    X = pre.fit_transform(preparado)
    return janelas, pre, X, rotina


def test_detector_com_limiar_marca_acima_do_percentil_dos_normais():
    X = _normais()
    detector = DetectorComLimiar(ZScoreDetector(), percentil=99, nome="z").fit(X)
    assert detector.limiar_ == pytest.approx(
        np.percentile(score_anomalia(detector.detector_, X), 99)
    )
    assert (detector.predict(X) == -1).mean() == pytest.approx(0.01, abs=0.005)
    distante = np.array([[0.0, 0.0, 0.0], [12.0, 0.0, 0.0]])
    assert detector.predict(distante).tolist() == [1, -1]
    assert np.allclose(
        score_anomalia(detector, distante), score_anomalia(detector.detector_, distante)
    )


def test_artefato_de_anomalia_recebe_a_janela_crua_e_usa_o_limiar():
    janelas, pre, X, rotina = _janelas_e_preprocessador()
    atributos = list(X.columns)
    detector = ZScoreDetector(robust=True).fit(X.loc[rotina, atributos].to_numpy())
    limiar = float(np.percentile(score_anomalia(detector, X.loc[rotina].to_numpy()), 99))

    artefato = montar_artefato(detector, atributos, pre, ESCALAS, limiar, 99, "z robusto")

    score = score_anomalia(artefato, janelas)
    assert np.allclose(score, score_anomalia(detector, X[atributos].to_numpy()))
    assert np.allclose(score_anomalia(artefato[-2:], X), score)
    assert np.array_equal(artefato.predict(janelas) == -1, score > limiar)
    assert (artefato.predict(janelas)[~rotina] == -1).all()  # o comportamento raro dispara
    assert artefato[-1].limiar_ == limiar and artefato[-1].nome == "z robusto"
