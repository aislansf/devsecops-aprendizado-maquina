import numpy as np
import pandas as pd
import pytest

from src.model.avaliacao import (
    agrupar_incidentes,
    dias_de_rede,
    fila_por_capacidade,
    limiar_para_capacidade,
    resumo_fila,
)


@pytest.fixture
def chaves():
    # host a: minutos 0, 1, 2 e 100; host b: minutos 1 e 50; outro cenário: host a no minuto 0
    return pd.DataFrame(
        {
            "cenario": ["x", "x", "x", "x", "x", "x", "y"],
            "host": ["a", "a", "a", "a", "b", "b", "a"],
            "minuto": [0, 1, 2, 100, 1, 50, 0],
        }
    )


def test_dias_de_rede_soma_os_cenarios():
    minutos = [0, 1439, 0, 719]
    cenarios = ["x", "x", "y", "y"]
    assert dias_de_rede(minutos, cenarios) == pytest.approx(1.5)


def test_agrupar_incidentes_junta_janelas_proximas_do_mesmo_host(chaves):
    incidente = agrupar_incidentes(chaves, [True] * 7, intervalo=30)
    # a: {0, 1, 2} e {100}; b: {1} e {50}; o host a do cenário y é outro incidente
    assert incidente[0] == incidente[1] == incidente[2]
    assert len(set(incidente)) == 5


def test_agrupar_incidentes_ignora_janelas_sem_alarme(chaves):
    alarme = [True, False, True, False, False, False, False]
    incidente = agrupar_incidentes(chaves, alarme, intervalo=30)
    assert incidente.tolist()[1:] == [-1, 0, -1, -1, -1, -1]
    assert incidente[0] == 0  # os minutos 0 e 2 ficam a 2 minutos: mesmo incidente
    assert (agrupar_incidentes(chaves, [False] * 7) == -1).all()


def test_resumo_fila_conta_incidentes_falsos(chaves):
    alarme = [True] * 7
    ataque = [1, 0, 0, 0, 0, 0, 0]  # só o primeiro incidente tem ataque
    resumo = resumo_fila(chaves, alarme, ataque, dias=1.0, minutos_por_incidente=60)
    assert resumo["janelas em alarme por dia"] == 7
    assert resumo["janelas em alarme falso por dia"] == 6
    assert resumo["incidentes por dia"] == 5
    assert resumo["incidentes falsos por dia"] == 4
    assert resumo["horas de investigação por dia"] == 5
    assert resumo["recall"] == 1


def test_limiar_para_capacidade_escolhe_o_menor_que_cabe():
    p = np.array([0.9, 0.8, 0.6, 0.4, 0.2])
    ataque = np.array([1, 0, 0, 0, 0])
    limiares = [0.1, 0.3, 0.5, 0.7]
    assert limiar_para_capacidade(p, ataque, 1.0, capacidade=1, limiares=limiares) == 0.7
    assert limiar_para_capacidade(p, ataque, 1.0, capacidade=2, limiares=limiares) == 0.5
    assert limiar_para_capacidade(p, ataque, 1.0, capacidade=10, limiares=limiares) == 0.1
    assert limiar_para_capacidade(p, ataque, 1.0, capacidade=0, limiares=limiares) == 0.7


def test_fila_por_capacidade_cresce_com_a_capacidade(chaves):
    treino = {"p_ataque": [0.9, 0.8, 0.6, 0.4], "ataque": [1, 0, 0, 0], "dias": 1.0}
    teste = {
        "p_ataque": [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3],
        "ataque": [1, 1, 0, 0, 0, 0, 0],
        "dias": 1.0,
        "chaves": chaves,
    }
    fila = fila_por_capacidade([0, 1, 3], [0.3, 0.5, 0.7], treino, teste)
    assert fila["limiar"].tolist() == [0.7, 0.7, 0.3]
    assert fila["incidentes por dia"].is_monotonic_increasing
    assert fila.loc[3, "recall"] == 1
