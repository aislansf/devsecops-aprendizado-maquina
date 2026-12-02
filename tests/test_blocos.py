import numpy as np
import pandas as pd
import pytest

from src.data.blocos import adicionar_alvo, adicionar_defasagens, montar_blocos


def _janelas():
    """Cenário `a` (minutos 0 a 25, hosts web e dns) e cenário `b` (minuto 100, host web)."""
    linhas = [
        # cenario, host, tipo, minuto, n, wazuh, suricata, aminer, nivel, fase, ataque, cod1, cod2
        ("a", "web", "webserver", 0, 3, 3, 0, 0, 6, "falso_positivo", 0, 3, 0),
        ("a", "web", "webserver", 5, 2, 0, 2, 0, np.nan, "varredura_rede", 1, 0, 2),
        ("a", "web", "webserver", 25, 4, 4, 0, 0, 3, "quebra_senha", 1, 4, 0),
        ("a", "dns", "inet_dns", 12, 1, 0, 0, 1, np.nan, "falso_positivo", 0, 0, 1),
        ("b", "web", "webserver", 100, 7, 7, 0, 0, 5, "falso_positivo", 0, 7, 0),
    ]  # fmt: skip
    colunas = [
        "cenario", "host", "tipo_host", "minuto", "n_alertas", "alertas_wazuh",
        "alertas_suricata", "alertas_aminer", "nivel_wazuh_max", "fase", "ataque",
        "alertas_w_acc_400", "alertas_s_flw_nmp",
    ]  # fmt: skip
    j = pd.DataFrame(linhas, columns=colunas)
    j["nivel_wazuh_max"] = j["nivel_wazuh_max"].astype("Int64")
    for c in ["cenario", "host", "tipo_host", "fase"]:
        j[c] = j[c].astype("category")
    return j


def test_grade_completa_por_cenario_e_host():
    blocos = montar_blocos(_janelas(), minutos=10)
    # cenário a: blocos 0, 1 e 2 para 2 hosts; cenário b: bloco 10 para 1 host
    assert len(blocos) == 3 * 2 + 1
    assert blocos["n_alertas"].sum() == _janelas()["n_alertas"].sum()
    dns = blocos[(blocos["cenario"] == "a") & (blocos["host"] == "dns")]
    assert dns["n_alertas"].tolist() == [0, 1, 0]
    assert (dns["tipo_host"] == "inet_dns").all()


def test_agregacao_do_bloco():
    blocos = montar_blocos(_janelas(), minutos=10).set_index(["cenario", "host", "bloco"])
    web0 = blocos.loc[("a", "web", 0)]
    assert web0["n_alertas"] == 5
    assert web0["alertas_suricata"] == 2
    assert web0["tipos_alerta"] == 2
    assert web0["minutos_com_alerta"] == 2
    assert web0["alertas_ultimo_minuto"] == 0
    assert web0["nivel_wazuh_max"] == 6
    assert web0["ataque"] == 1
    assert web0["fase"] == "varredura_rede"
    vazio = blocos.loc[("a", "web", 1)]
    assert vazio["nivel_wazuh_max"] == 0 and vazio["fase"] == "falso_positivo"
    assert blocos.loc[("b", "web", 10), "hora"] == 1  # minuto 100 = 01:40 UTC
    assert blocos.loc[("a", "dns", 1), "alertas_ultimo_minuto"] == 0
    # com blocos de 13 minutos, o minuto 25 é o último do bloco 1
    em_13 = montar_blocos(_janelas(), minutos=13).set_index(["cenario", "host", "bloco"])
    assert em_13.loc[("a", "web", 1), "alertas_ultimo_minuto"] == 4


def test_minutos_invalidos():
    with pytest.raises(ValueError):
        montar_blocos(_janelas(), minutos=0)


def test_defasagens_nao_olham_o_futuro():
    blocos = adicionar_defasagens(montar_blocos(_janelas(), minutos=10), defasagens=2, janela=2)
    web = blocos[(blocos["cenario"] == "a") & (blocos["host"] == "web")]
    assert web["n_alertas"].tolist() == [5, 0, 4]
    assert web["n_alertas_lag1"].tolist() == [0, 5, 0]
    assert web["n_alertas_lag2"].tolist() == [0, 0, 5]
    assert web["soma_ultima_hora"].tolist() == [5, 5, 4]
    assert web["blocos_desde_alerta"].tolist() == [0, 1, 0]
    dns = blocos[(blocos["cenario"] == "a") & (blocos["host"] == "dns")]
    assert dns["blocos_desde_alerta"].tolist() == [1, 0, 1]


def test_alvo_e_o_bloco_seguinte_do_mesmo_host():
    blocos = adicionar_alvo(montar_blocos(_janelas(), minutos=10))
    web = blocos[(blocos["cenario"] == "a") & (blocos["host"] == "web")]
    assert web["alvo_n_alertas"].tolist()[:2] == [0, 4]
    assert pd.isna(web["alvo_n_alertas"].iloc[-1])
    assert web["alvo_fase"].tolist()[:2] == ["falso_positivo", "quebra_senha"]
    # o cenário b tem um bloco só: alvo vazio, sem herdar nada do cenário a
    assert blocos.loc[blocos["cenario"] == "b", "alvo_n_alertas"].isna().all()
