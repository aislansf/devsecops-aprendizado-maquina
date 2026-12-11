import numpy as np
import pandas as pd
import pytest

from src.data.janelas import (
    PrepararEntrada,
    dicionario_janelas,
    hora_ciclica,
    montar_janelas,
    nome_coluna_codigo,
    nomes_hora_ciclica,
)

ORDEM_FASES = ["falso_positivo", "varredura_rede", "enumeracao_diretorios_web"]


def _alertas():
    """Duas janelas do host `web` (minutos 0 e 1) e uma do host `dns` (minuto 0)."""
    linhas = [
        # cenario, tempo, host, tipo_host, ids, codigo, nivel, sev, n, intervalo, fase, evento
        ("a", 10, "web", "webserver", "Wazuh", "W-Acc-400", 6, pd.NA, 3, np.nan,
         "enumeracao_diretorios_web", "enumeracao_diretorios_web"),
        ("a", 20, "web", "webserver", "Suricata", "S-Flw-Nmp", 3, 2, 1, 10.0,
         "varredura_rede", "sem_rotulo"),
        ("a", 30, "web", "webserver", "Suricata", "S-Flw-Nmp", 3, 1, 1, 10.0,
         "varredura_rede", "sem_rotulo"),
        ("a", 70, "web", "webserver", "AMiner", "A-All-Evt", pd.NA, pd.NA, 2, 40.0,
         "falso_positivo", "sem_rotulo"),
        ("a", 5, "dns", "inet_dns", "Wazuh", "W-Sys-Cav", 3, pd.NA, 1, np.nan,
         "falso_positivo", "sem_rotulo"),
    ]  # fmt: skip
    colunas = [
        "cenario", "tempo", "host", "tipo_host", "ids", "codigo", "nivel_wazuh",
        "severidade_suricata", "n_alertas", "intervalo_anterior_s", "fase", "evento",
    ]  # fmt: skip
    df = pd.DataFrame(linhas, columns=colunas)
    df["nivel_wazuh"] = df["nivel_wazuh"].astype("Int64")
    df["severidade_suricata"] = df["severidade_suricata"].astype("Int64")
    df["ataque"] = df["fase"].ne("falso_positivo").astype(int)
    return df


@pytest.fixture
def janelas():
    return montar_janelas(_alertas(), ORDEM_FASES).set_index(["host", "minuto"])


def test_uma_linha_por_janela_e_volume_preservado(janelas):
    assert len(janelas) == 3
    assert janelas["n_alertas"].sum() == _alertas()["n_alertas"].sum()
    contagens_ids = janelas[["alertas_aminer", "alertas_suricata", "alertas_wazuh"]].sum(axis=1)
    assert (contagens_ids == janelas["n_alertas"]).all()


def test_contagem_por_tipo_de_alerta(janelas):
    assert nome_coluna_codigo("W-Acc-400") == "alertas_w_acc_400"
    janela = janelas.loc[("web", 0)]
    assert janela["alertas_w_acc_400"] == 3
    assert janela["alertas_s_flw_nmp"] == 2
    assert janela["alertas_a_all_evt"] == 0
    assert janela["tipos_alerta"] == 2


def test_entropia(janelas):
    # 3 e 2 alertas de dois tipos
    p = np.array([3, 2]) / 5
    assert janelas.loc[("web", 0), "entropia_tipos"] == pytest.approx(-(p * np.log2(p)).sum())
    assert janelas.loc[("web", 1), "entropia_tipos"] == 0


def test_intervalo_medio(janelas):
    # web/0: 3 alertas sem intervalo no primeiro (2 zeros) + 10 + 10 -> 20 / 4
    assert janelas.loc[("web", 0), "intervalo_medio_s"] == pytest.approx(5.0)
    # web/1: 40 + 0 -> 20
    assert janelas.loc[("web", 1), "intervalo_medio_s"] == pytest.approx(20.0)
    # dns/0: o único alerta não tem anterior
    assert np.isnan(janelas.loc[("dns", 0), "intervalo_medio_s"])


def test_severidades(janelas):
    assert janelas.loc[("web", 0), "nivel_wazuh_max"] == 6
    assert janelas.loc[("web", 0), "severidade_suricata_mais_grave"] == 1
    assert pd.isna(janelas.loc[("web", 1), "nivel_wazuh_max"])
    assert pd.isna(janelas.loc[("dns", 0), "severidade_suricata_mais_grave"])


def test_rotulos(janelas):
    janela = janelas.loc[("web", 0)]
    assert janela["fase"] == "enumeracao_diretorios_web"  # 3 alertas contra 2
    assert janela["ataque"] == 1
    assert janela["frac_ataque"] == 1
    assert janela["ataque_evento"] == 1
    assert janelas.loc[("web", 1), "fase"] == "falso_positivo"
    assert janelas.loc[("web", 1), "ataque"] == 0


def test_empate_de_fase_segue_a_cadeia():
    df = _alertas()
    df.loc[0, "n_alertas"] = 2  # 2 x 2: vence a fase que vem antes na cadeia
    janelas = montar_janelas(df, ORDEM_FASES).set_index(["host", "minuto"])
    assert janelas.loc[("web", 0), "fase"] == "varredura_rede"


def test_hora_e_dicionario(janelas):
    assert janelas.loc[("web", 1), "hora"] == 0
    dicionario = dicionario_janelas(janelas.reset_index())
    assert set(dicionario["papel"]) <= {"chave", "entrada", "excluir", "alvo"}
    assert dicionario.set_index("variavel").loc["fase", "papel"] == "alvo"


def test_hora_ciclica():
    resultado = hora_ciclica(pd.Series([0, 6, 12, 23]))
    assert resultado.shape == (4, 2)
    np.testing.assert_allclose(resultado[0], [0, 1], atol=1e-12)
    np.testing.assert_allclose(resultado[1], [1, 0], atol=1e-12)
    # 23 h fica mais perto de 0 h do que de 12 h
    assert np.linalg.norm(resultado[3] - resultado[0]) < np.linalg.norm(resultado[3] - resultado[2])
    assert list(nomes_hora_ciclica(None)) == ["hora_seno", "hora_cosseno"]


def test_preparar_entrada_codifica_severidades_e_alinha_as_colunas():
    escalas = {"nivel_wazuh": ["3", "6", "10"], "severidade_suricata": ["3", "2", "1"]}
    janela = pd.DataFrame(
        {
            "alertas_s_nov": [5],  # tipo que o treino não viu: fica de fora
            "nivel_wazuh_max": pd.array([10], dtype="Int64"),
            "severidade_suricata_mais_grave": pd.array([None], dtype="Int64"),
            "tipo_host": ["mail"],
        }
    )
    colunas = [
        "tipo_host",
        "alertas_w_acc_400",
        "nivel_wazuh_max",
        "severidade_suricata_mais_grave",
    ]
    entrada = PrepararEntrada(escalas, colunas).fit(janela).transform(janela)
    assert list(entrada.columns) == colunas
    assert entrada.iloc[0].tolist() == ["mail", 0, 3, 0]
