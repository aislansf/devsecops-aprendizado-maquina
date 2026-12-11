import numpy as np
import pandas as pd
import pytest

from src.model.reforco import (
    ACOES_VALIDAS,
    INVESTIGACAO,
    INVESTIGAR,
    ISOLAR,
    N_ACOES,
    N_ESTADOS,
    OBSERVAR,
    AmbienteSOC,
    PoliticaClassificador,
    PoliticaFixa,
    PoliticaOraculo,
    PoliticaQ,
    PoliticaRegra,
    avaliar,
    codificar_estado,
    decodificar_estado,
    escolher_limiar,
    montar_episodios,
    pode_investigar,
    treinar_q,
)


def _janelas():
    """Um cenário com dois hosts: o servidor web é atacado; o e-mail só tem rotina.

    Minutos 0 a 3: rotina nos dois hosts. Minuto 4: varredura no servidor (evento). Minuto 5:
    escalada no servidor (evento). Minuto 6: exfiltração no servidor (evento).
    """
    linhas = []
    for minuto in range(7):
        linhas.append(("c1", "mail", minuto, "mail", 3.0, "falso_positivo", 0, 0.1))
    fases = ["falso_positivo"] * 4 + ["varredura_rede", "escalada_privilegio", "exfiltracao_dns"]
    for minuto, fase in enumerate(fases):
        evento = int(fase != "falso_positivo")
        nivel = 10.0 if evento else 3.0
        linhas.append(
            ("c1", "intranet_server", minuto, "intranet_server", nivel, fase, evento, 0.95 * evento)
        )
    tabela = pd.DataFrame(
        linhas,
        columns=[
            "cenario",
            "host",
            "minuto",
            "tipo_host",
            "nivel_wazuh_max",
            "fase",
            "ataque_evento",
            "p",
        ],
    )
    return tabela


def _episodio():
    tabela = _janelas()
    return montar_episodios(tabela, tabela["p"])["c1"]


def test_estado_codifica_e_decodifica():
    for estado in [0, 7, N_ESTADOS - 1]:
        assert codificar_estado(*decodificar_estado(estado)) == estado


def test_montar_episodio_em_ordem_e_com_as_fases_criticas():
    ep = _episodio()
    assert len(ep) == 14
    assert (np.diff(ep.minuto) >= 0).all()
    assert ep.inicio_escalada == 5
    assert ep.criticas == {"escalada_privilegio": 5, "exfiltracao_dns": 6}


def test_nunca_agir_paga_as_duas_fases_criticas():
    resumo = avaliar(_episodio(), PoliticaFixa())
    assert resumo["retorno"] == -40
    assert resumo["escalada completou"] and resumo["exfiltração completou"]


def test_oraculo_isola_antes_da_escalada_e_contem_o_ataque():
    resumo = avaliar(_episodio(), PoliticaOraculo())
    assert resumo["retorno"] == 10  # isolou na varredura: +10 e nada se completa
    assert resumo["isolamentos"] == 1
    assert resumo["isolamentos desnecessários"] == 0
    assert not resumo["escalada completou"]
    assert resumo["fases contidas antes da escalada"] == 0  # o que sumiu veio depois


def test_isolar_na_rotina_custa_e_conta_como_desnecessario():
    resumo = avaliar(_episodio(), PoliticaFixa(ISOLAR, "isolar tudo"))
    # isola os dois hosts no minuto 0, em janelas normais: −5 cada; o ataque nunca aparece
    assert resumo["retorno"] == -10
    assert resumo["isolamentos desnecessários"] == 2
    assert resumo["horas de host isolado"] == pytest.approx(2 * 6 / 60)


def test_isolar_durante_a_escalada_e_tarde_demais():
    ep = _episodio()
    ambiente = AmbienteSOC(ep)
    while not ambiente.fim:
        k = ambiente.k
        acao = ISOLAR if ep.fase[k] == "escalada_privilegio" else OBSERVAR
        ambiente.step(acao)
    # a escalada apareceu (−20), o isolamento nela não dá bônus, a exfiltração some
    assert ambiente.retorno == -20
    assert not ambiente.completou["exfiltracao_dns"]


def test_investigar_custa_revela_e_bloqueia_nova_investigacao():
    ep = _episodio()
    ambiente = AmbienteSOC(ep)
    estado = ambiente.estado
    assert pode_investigar(estado)
    _, recompensa, _, _ = ambiente.step(INVESTIGAR)
    assert recompensa == -1
    # avança até a próxima janela do mesmo host: a investigação ainda vale
    host = ep.host[0]
    while ep.host[ambiente.k] != host:
        ambiente.step(OBSERVAR)
    assert decodificar_estado(ambiente.estado)[3] == 2  # investigado: normal
    assert not pode_investigar(ambiente.estado)
    with pytest.raises(ValueError):
        ambiente.step(INVESTIGAR)


def test_acoes_validas_so_bloqueiam_investigar():
    assert ACOES_VALIDAS.shape == (N_ESTADOS, N_ACOES)
    assert ACOES_VALIDAS[:, [OBSERVAR, ISOLAR]].all()
    assert ACOES_VALIDAS[:, INVESTIGAR].sum() == N_ESTADOS // len(INVESTIGACAO)


def test_regras_de_base():
    ep = _episodio()
    assert avaliar(ep, PoliticaRegra(10))["retorno"] == 10
    assert avaliar(ep, PoliticaClassificador(0.9))["retorno"] == 10
    assert PoliticaClassificador(0.76).nome == "classificador: P(ataque) ≥ 0,76"
    limiar, medias = escolher_limiar([ep], PoliticaClassificador, [0.5, 0.99])
    assert limiar == 0.5
    assert len(medias) == 2


def test_q_learning_aprende_a_isolar_o_estado_de_ataque():
    ep = _episodio()
    Q = treinar_q([ep], gamma=0.9, epocas=30, prob_investigar=0.0)
    politica = PoliticaQ(Q)
    resumo = avaliar(ep, politica)
    assert resumo["retorno"] == 10
    estado_ataque = codificar_estado(4, 2, 0, 0)  # P ≥ 0,9, nível ≥ 10, servidor web
    assert politica.acao(estado_ataque, ep, 0) == ISOLAR
    assert politica.tabela()[estado_ataque] == ISOLAR
    assert (politica.tabela() == -1).sum() > 0  # estados nunca vistos ficam marcados


def test_q_learning_desconta_o_futuro_com_gamma():
    ep = _episodio()
    Q = treinar_q([ep], gamma=0.0, epocas=30, prob_investigar=0.0)
    # com gamma 0, o valor de cada ação é só a recompensa do passo
    estado_rotina = codificar_estado(0, 0, 0, 0)
    assert Q[estado_rotina, OBSERVAR] == pytest.approx(0)
    assert Q[estado_rotina, ISOLAR] == pytest.approx(-5)
    # o estado de ataque aparece 3 vezes: observar deixa a escalada e a exfiltração aparecerem
    # (−20 nas duas primeiras) e a última termina o episódio (0): média de −40 / 3
    estado_ataque = codificar_estado(4, 2, 0, 0)
    assert Q[estado_ataque, OBSERVAR] == pytest.approx(-40 / 3, abs=1)
    # isolar só rende +10 na varredura; na escalada e na exfiltração já é tarde (0)
    assert 0 < Q[estado_ataque, ISOLAR] < 10
