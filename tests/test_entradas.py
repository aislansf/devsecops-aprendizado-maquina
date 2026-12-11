import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder

from src.data.janelas import PrepararEntrada
from src.deployment.entradas import (
    ATRIBUTOS_REGRESSAO,
    codigo_da_coluna,
    colunas_codigo,
    colunas_por_ids,
    entropia,
    montar_bloco,
    montar_janela,
    prever_horizonte,
    proximo_bloco,
    tipos_host,
)

CODIGOS = ["alertas_w_acc_400", "alertas_w_sys_dov", "alertas_s_dns_qry3", "alertas_a_acc_chr1"]
ESCALAS = {"nivel_wazuh": ["3", "6", "10"], "severidade_suricata": ["3", "2", "1"]}


def test_codigo_da_coluna_inverte_o_nome_da_coluna():
    assert codigo_da_coluna("alertas_w_acc_400") == "W-Acc-400"
    assert codigo_da_coluna("alertas_a_aud_com2") == "A-Aud-Com2"


def test_colunas_codigo_ignora_as_contagens_por_ids_e_os_outros_campos():
    entrada = ["n_alertas", "alertas_wazuh", "alertas_aminer", *CODIGOS, "tipo_host"]
    assert colunas_codigo(entrada) == CODIGOS
    assert colunas_por_ids(CODIGOS) == {
        "Wazuh": ["alertas_w_acc_400", "alertas_w_sys_dov"],
        "Suricata": ["alertas_s_dns_qry3"],
        "AMiner": ["alertas_a_acc_chr1"],
    }


def test_entropia_em_bits():
    assert entropia([4, 0]) == 0.0
    assert entropia([1, 1]) == pytest.approx(1.0)
    assert entropia([0, 0]) == 0.0


def test_montar_janela_calcula_os_campos_derivados_das_contagens():
    contagens = dict.fromkeys(CODIGOS, 0) | {"alertas_w_acc_400": 3, "alertas_s_dns_qry3": 1}
    janela = montar_janela(contagens, "mail", 7, nivel_wazuh_max=6).iloc[0]

    assert janela["n_alertas"] == 4
    assert janela["tipos_alerta"] == 2
    assert janela["alertas_wazuh"] == 3
    assert janela["alertas_suricata"] == 1
    assert janela["alertas_aminer"] == 0
    assert janela["entropia_tipos"] == pytest.approx(entropia([3, 1]))
    assert janela["nivel_wazuh_max"] == 6
    assert pd.isna(janela["severidade_suricata_mais_grave"])
    assert np.isnan(janela["intervalo_medio_s"])


def test_montar_janela_recusa_contagem_negativa():
    with pytest.raises(ValueError):
        montar_janela({"alertas_w_acc_400": -1}, "mail", 0)


def test_janela_do_formulario_passa_pelo_preprocessador_do_treino():
    treino = pd.DataFrame(
        {
            "n_alertas": [1, 10],
            "nivel_wazuh_max": [0, 3],
            "alertas_w_acc_400": [0, 5],
            "tipo_host": ["mail", "vpn"],
            "cenario": ["a", "b"],  # descartada pelo pré-processador
        }
    )
    pre = ColumnTransformer(
        [
            ("num", MinMaxScaler(), ["n_alertas", "nivel_wazuh_max", "alertas_w_acc_400"]),
            ("cat", OneHotEncoder(sparse_output=False), ["tipo_host"]),
        ],
        verbose_feature_names_out=False,
    ).set_output(transform="pandas")
    pre.fit(treino)

    janela = montar_janela({"alertas_w_acc_400": 10}, "vpn", 0, nivel_wazuh_max=10)
    X = pre.transform(PrepararEntrada(ESCALAS, list(pre.feature_names_in_)).transform(janela))

    assert tipos_host(pre) == ["mail", "vpn"]
    assert X.loc[0, "n_alertas"] == pytest.approx(1.0)
    assert X.loc[0, "nivel_wazuh_max"] == pytest.approx(1.0)  # nível 10 = código 3
    assert X.loc[0, "tipo_host_vpn"] == 1.0


def test_montar_bloco_soma_a_ultima_hora_e_zera_o_contador_com_alerta():
    bloco = montar_bloco("mail", 3, 4, 1, 0, 2, 3, 1, 6, [5, 0, 0, 0, 2], blocos_desde_alerta=9)
    linha = bloco.iloc[0]

    assert list(bloco.columns) == ATRIBUTOS_REGRESSAO
    assert linha["n_alertas"] == 5
    assert linha["soma_ultima_hora"] == 12
    assert linha["media_ultima_hora"] == pytest.approx(2.0)
    assert linha["blocos_desde_alerta"] == 0


def test_montar_bloco_sem_alerta_zera_os_campos_do_bloco():
    bloco = montar_bloco("mail", 3, 0, 0, 0, 2, 3, 1, 0, [0] * 5, blocos_desde_alerta=4).iloc[0]

    assert bloco["n_alertas"] == 0
    assert bloco["tipos_alerta"] == 0
    assert bloco["minutos_com_alerta"] == 0
    assert bloco["blocos_desde_alerta"] == 4


def test_montar_bloco_exige_cinco_defasagens():
    with pytest.raises(ValueError):
        montar_bloco("mail", 0, 1, 0, 0, 1, 1, 1, 3, [1, 2], 0)


class _DobraOAtual:
    """Modelo de mentira: prevê o dobro do bloco atual."""

    def predict(self, X):
        return 2 * X["n_alertas"].to_numpy(dtype=float)


def test_proximo_bloco_anda_as_defasagens_e_mantem_o_perfil():
    bloco = montar_bloco("mail", 3, 6, 2, 2, 3, 4, 5, 6, [1, 2, 3, 4, 5], blocos_desde_alerta=0)
    seguinte = proximo_bloco(bloco, [20.0]).iloc[0]

    assert seguinte["n_alertas"] == 20
    assert [seguinte[f"n_alertas_lag{k}"] for k in range(1, 6)] == [10, 1, 2, 3, 4]
    assert seguinte["soma_ultima_hora"] == 40
    assert [seguinte["alertas_wazuh"], seguinte["alertas_suricata"]] == [12, 4]
    assert seguinte["alertas_ultimo_minuto"] == pytest.approx(10)
    assert seguinte["blocos_desde_alerta"] == 0


def test_proximo_bloco_sem_alerta_conta_os_blocos_vazios():
    bloco = montar_bloco("mail", 3, 0, 0, 0, 0, 0, 0, 0, [0] * 5, blocos_desde_alerta=2)
    seguinte = proximo_bloco(bloco, [0.1]).iloc[0]

    assert seguinte["blocos_desde_alerta"] == 3
    assert seguinte["tipos_alerta"] == 0
    assert seguinte["minutos_com_alerta"] == 0


def test_prever_horizonte_encadeia_um_bloco_por_passo():
    bloco = montar_bloco("mail", 23, 1, 0, 0, 1, 1, 1, 3, [0] * 5, blocos_desde_alerta=0)
    previsto = prever_horizonte(_DobraOAtual(), bloco, 30)

    assert previsto.shape == (1, 3)
    assert previsto[0].tolist() == [2, 4, 8]


def test_prever_horizonte_exige_multiplo_de_10_minutos():
    bloco = montar_bloco("mail", 0, 1, 0, 0, 1, 1, 1, 3, [0] * 5, 0)
    with pytest.raises(ValueError):
        prever_horizonte(_DobraOAtual(), bloco, 15)
