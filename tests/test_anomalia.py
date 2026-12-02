import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import GridSearchCV

from src.model.anomalia import (
    AutoencoderDetector,
    IQRDetector,
    NormaisPorCenario,
    ZScoreDetector,
    metricas_detector,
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
