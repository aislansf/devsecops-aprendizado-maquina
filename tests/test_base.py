import json

import pandas as pd
import pytest

from src.model.base import carregar_base_preparada, colunas_atributos, ordem_das_fases


def _base():
    return pd.DataFrame(
        {
            "cenario": ["a", "a", "b"],
            "host": ["h1", "h2", "h1"],
            "minuto": [1, 1, 2],
            "conjunto": ["treino", "treino", "teste"],
            "n_alertas": [0.1, 0.2, 0.3],
            "hora_seno": [0.5, 0.5, 0.1],
            "fase": ["falso_positivo", "webshell", "falso_positivo"],
            "ataque": [0, 1, 0],
            "frac_ataque": [0.0, 1.0, 0.0],
            "ataque_evento": [0, 1, 0],
        }
    )


def test_colunas_atributos_ficam_entre_conjunto_e_fase():
    assert colunas_atributos(_base()) == ["n_alertas", "hora_seno"]


def test_colunas_atributos_sem_atributos_falha():
    with pytest.raises(ValueError):
        colunas_atributos(_base().drop(columns=["n_alertas", "hora_seno"]))


def _gravar(pasta, base, teste):
    base.to_parquet(pasta / "janelas_1min_host_preparado.parquet", index=False)
    split = {"treino": ["a"], "teste": teste}
    (pasta / "split_cenarios.json").write_text(json.dumps(split), encoding="utf-8")


def test_carregar_base_confere_o_split(tmp_path):
    _gravar(tmp_path, _base(), ["b"])
    assert len(carregar_base_preparada(tmp_path)) == 3


def test_carregar_base_com_split_divergente_falha(tmp_path):
    _gravar(tmp_path, _base(), ["a"])
    with pytest.raises(ValueError):
        carregar_base_preparada(tmp_path)


def test_ordem_das_fases_segue_a_escala(tmp_path):
    pd.DataFrame(
        {
            "coluna": ["fase", "fase", "nivel_wazuh"],
            "nivel": ["webshell", "falso_positivo", "3"],
            "ordem": [2, 1, 1],
        }
    ).to_csv(tmp_path / "escala.csv", sep=";", index=False)
    assert ordem_das_fases(tmp_path) == ["falso_positivo", "webshell"]


def test_grade_rapida_fica_com_a_primeira_combinacao():
    from src.model.base import grade_rapida, n_combinacoes

    grade = {"a": [1, 2, 3], "b": ["x", "y"]}
    assert grade_rapida(grade) == {"a": [1], "b": ["x"]}
    assert grade_rapida([grade, {"c": [0]}]) == [{"a": [1], "b": ["x"]}]
    assert grade_rapida(None) is None
    assert n_combinacoes(grade) == 6
    assert n_combinacoes([grade, {"c": [0, 1]}]) == 8


def test_amostra_rapida_mantem_todos_os_grupos():
    from src.model.base import amostra_rapida

    df = pd.DataFrame({"g": ["a"] * 100 + ["raro"], "v": range(101)})
    amostra = amostra_rapida(df, "g", 0.1, random_state=0)
    assert (amostra["g"] == "a").sum() == 10
    assert (amostra["g"] == "raro").sum() == 1
    assert amostra.index.is_monotonic_increasing


def test_treino_em_amostra_limita_e_preserva_classes_raras():
    import numpy as np
    from sklearn.base import is_classifier
    from sklearn.tree import DecisionTreeClassifier

    from src.model.base import TreinoEmAmostra

    X = np.arange(1010).reshape(-1, 1)
    y = np.array(["comum"] * 1000 + ["rara"] * 10)
    modelo = TreinoEmAmostra(DecisionTreeClassifier(), n_max=100, random_state=0).fit(X, y)
    assert is_classifier(modelo)
    assert modelo.n_treino_ == 60  # 50 da classe comum (teto por classe) + as 10 raras
    assert list(modelo.classes_) == ["comum", "rara"]
    assert modelo.predict_proba(X).shape == (1010, 2)
