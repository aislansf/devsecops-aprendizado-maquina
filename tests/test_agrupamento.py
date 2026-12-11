import numpy as np
import pandas as pd
import pytest
from sklearn.cluster import DBSCAN, KMeans
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import GridSearchCV, cross_validate
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder

from src.model.agrupamento import (
    METRICAS,
    BaseInteira,
    GruposNomeados,
    Subamostras,
    ami,
    ari,
    concordancia,
    maior_grupo,
    montar_artefato,
    n_grupos,
    neg_davies_bouldin,
    nomear_grupos,
    ranking,
    rotulos,
    ruido,
    silhueta,
)


def _nuvens():
    """Três nuvens bem separadas, 30 pontos cada, e o rótulo verdadeiro."""
    rng = np.random.default_rng(0)
    centros = np.array([[0, 0], [10, 0], [0, 10]])
    X = np.vstack([c + rng.normal(0, 0.3, (30, 2)) for c in centros])
    y = np.repeat(["a", "b", "c"], 30)
    return X, y


def test_base_inteira_usa_tudo_nos_dois_papeis():
    divisoes = list(BaseInteira().split(np.zeros((5, 2))))
    assert len(divisoes) == 1
    treino, teste = divisoes[0]
    assert (treino == teste).all() and len(treino) == 5


def test_subamostras_sorteia_fracao_sem_repetir():
    cv = Subamostras(n_splits=4, frac=0.5, random_state=1)
    divisoes = list(cv.split(np.zeros((10, 1))))
    assert cv.get_n_splits() == 4 and len(divisoes) == 4
    for treino, teste in divisoes:
        assert (treino == teste).all()
        assert len(treino) == 5 and len(np.unique(treino)) == 5


def test_metricas_em_nuvens_separadas():
    X, y = _nuvens()
    km = KMeans(n_clusters=3, n_init=10, random_state=0).fit(X)
    assert silhueta(km, X) > 0.9
    assert neg_davies_bouldin(km, X) > -0.2
    assert n_grupos(km, X) == 3
    assert ruido(km, X) == 0
    assert maior_grupo(km, X) == pytest.approx(1 / 3)
    assert ari(km, X, y) == pytest.approx(1.0)
    assert ami(km, X, y) == pytest.approx(1.0)


def test_ruido_fica_fora_das_medidas_de_forma():
    X, y = _nuvens()
    X = np.vstack([X, [[50, 50]]])
    db = DBSCAN(eps=1.5, min_samples=5).fit(X)
    assert ruido(db, X) == pytest.approx(1 / len(X))
    assert n_grupos(db, X) == 3
    assert silhueta(db, X) > 0.9


def test_um_grupo_so_devolve_nota_minima():
    X, _ = _nuvens()
    km = KMeans(n_clusters=1, n_init=1, random_state=0).fit(X)
    assert silhueta(km, X) == -1.0


def test_rotulos_atravessa_pipeline_e_gridsearch():
    X, y = _nuvens()
    df = pd.DataFrame(X, columns=["x1", "x2"]).assign(extra=1.0)
    busca = GridSearchCV(
        KMeans(n_init=10, random_state=0),
        {"n_clusters": [2, 3, 4]},
        scoring=silhueta,
        cv=BaseInteira(),
    )
    modelo = Pipeline(
        [("selecao", ColumnTransformer([("x", "passthrough", ["x1", "x2"])])), ("busca", busca)]
    )
    modelo.fit(df, y)
    Xt, grupos = rotulos(modelo, df)
    assert Xt.shape == (90, 2)
    assert busca.best_params_ == {"n_clusters": 3}
    assert len(np.unique(grupos)) == 3


def test_cross_validate_com_subamostras():
    X, y = _nuvens()
    notas = cross_validate(
        KMeans(n_clusters=3, n_init=10, random_state=0),
        X,
        y,
        cv=Subamostras(n_splits=3, frac=0.8, random_state=0),
        scoring=METRICAS,
    )
    assert np.allclose(notas["test_ari"], 1.0)
    assert np.allclose(notas["test_n_grupos"], 3)


def test_ranking_conta_vitorias_e_desempata_pela_silhueta():
    tabela = pd.DataFrame(
        {
            "silhueta": [0.5, 0.6, 0.6],
            "Calinski-Harabasz": [100.0, 50.0, 10.0],
            "Davies-Bouldin": [0.9, 0.8, 1.0],
        },
        index=["a", "b", "c"],
    )
    resultado = ranking(tabela)
    assert list(resultado.index) == ["b", "c", "a"]
    assert resultado.loc["b", "vitórias"] == 2


def test_concordancia_conta_ruido_como_desacordo():
    a = np.array([0, 0, 1, 1, -1])
    b = np.array([5, 5, 7, 7, 7])
    assert concordancia(a, b) == pytest.approx(4 / 5)


def test_nomear_grupos_pela_presenca_e_volume():
    presenca = pd.DataFrame(
        {"W-All-Evt": [1.0, 1.0, 0.9], "S-Tls": [0.9, 0.1, 0.2], "S-Dns": [0.6, 0.3, 0.4]},
        index=[0, 1, 2],
    )
    volume = pd.Series([8.0, 1.0, 1.0], index=[0, 1, 2])
    nomes = nomear_grupos(presenca, volume, ignorar=["W-All-Evt"])
    # os tipos saem em ordem alfabética, mesmo com S-Tls mais presente
    assert nomes[0] == "S-Dns + S-Tls · 8 alertas/min"
    # sem tipo acima de 50%: o mais presente "e outros"; nomes iguais ganham o número do grupo
    assert nomes[1] == "S-Dns e outros · 1 alerta/min (grupo 1)"
    assert nomes[2] == "S-Dns e outros · 1 alerta/min (grupo 2)"


def _tres_nuvens():
    import numpy as np

    rng = np.random.RandomState(0)
    centros = np.array([[0, 0], [8, 0], [0, 8]])
    X = np.vstack([rng.normal(c, 0.5, (40, 2)) for c in centros])
    return X, np.repeat([0, 1, 2], 40)


def test_algoritmos_feitos_a_mao_acham_tres_nuvens():
    from sklearn.metrics import adjusted_rand_score

    from src.model.agrupamento import SOM, FuzzyCMeans, KMedoids

    X, y = _tres_nuvens()
    for modelo in [
        KMedoids(n_clusters=3, random_state=0),
        KMedoids(n_clusters=3, metric="manhattan", random_state=0),
        FuzzyCMeans(n_clusters=3, random_state=0),
        SOM(linhas=1, colunas=3, n_iter=2000, random_state=0),
    ]:
        modelo.fit(X)
        assert adjusted_rand_score(y, modelo.labels_) > 0.95, type(modelo).__name__
        assert (modelo.predict(X) == modelo.labels_).mean() > 0.95


def test_kmedoids_usa_pontos_reais_como_centro():
    import numpy as np

    from src.model.agrupamento import KMedoids

    X, _ = _tres_nuvens()
    modelo = KMedoids(n_clusters=3, random_state=0).fit(X)
    assert np.array_equal(modelo.cluster_centers_, X[modelo.medoid_indices_])


def test_fuzzy_c_means_pertinencias_somam_um():
    import numpy as np

    from src.model.agrupamento import FuzzyCMeans

    X, _ = _tres_nuvens()
    modelo = FuzzyCMeans(n_clusters=3, random_state=0).fit(X)
    assert np.allclose(modelo.pertinencia_.sum(axis=1), 1)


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


def test_artefato_de_agrupamento_recebe_a_janela_crua_e_nomeia_o_grupo():
    janelas, pre, X, _ = _janelas_e_preprocessador()
    colunas = ["n_alertas", "alertas_w_acc_400", "alertas_w_sys_dov"]
    kmeans = KMeans(n_clusters=2, n_init=10, random_state=0).fit(X[colunas].to_numpy())
    nomes = {np.int64(g): f"grupo {g}" for g in range(2)}  # chaves do NumPy viram int

    artefato = montar_artefato(kmeans, colunas, pre, ESCALAS, nomes)

    # a janela crua traz um tipo de alerta que o treino não viu: fica de fora
    crua = janelas.assign(alertas_s_nov=1)
    grupos = artefato.predict(crua)
    assert np.array_equal(grupos, kmeans.predict(X[colunas].to_numpy()))
    assert np.array_equal(artefato[-2:].predict(X), grupos)
    assert artefato[-1].nome(grupos[0]) == f"grupo {grupos[0]}"
    assert artefato[-1].nome(7) is None


def test_grupos_nomeados_treina_uma_copia_do_algoritmo():
    X, _ = _nuvens()
    algoritmo = KMeans(n_clusters=3, n_init=10, random_state=0)
    grupos = GruposNomeados(algoritmo, {0: "a"}).fit(X)
    assert not hasattr(algoritmo, "cluster_centers_")
    assert np.array_equal(grupos.predict(X), grupos.labels_)
