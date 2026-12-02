import pandas as pd
import pytest

from src.data.download import (
    DESCRICOES,
    NIVEL_WAZUH,
    SEVERIDADE_SURICATA,
    traduzir_alertas,
    traduzir_fases,
)


def _alertas(**sobrescrever):
    linha = {
        "time": "1642213952",
        "name": "Wazuh: Web server 400 error code.",
        "ip": "10.0.0.1",
        "host": "intranet_server",
        "short": "W-Acc-400",
        "time_label": "dirb",
        "event_label": "-",
    }
    return pd.DataFrame([{**linha, **sobrescrever}])


def test_severidades_tem_traducao():
    assert set(NIVEL_WAZUH) <= set(DESCRICOES)
    assert set(SEVERIDADE_SURICATA) <= set(DESCRICOES)


def test_traduz_alerta_wazuh():
    linha = traduzir_alertas(_alertas(), "fox").iloc[0]
    assert linha["cenario"] == "fox"
    assert linha["ids"] == "Wazuh"
    assert linha["descricao"] == "Servidor web: código de erro 400"
    assert linha["nivel_wazuh"] == 5
    assert pd.isna(linha["severidade_suricata"])
    assert linha["fase"] == "enumeracao_diretorios_web"
    assert linha["evento"] == "sem_rotulo"


def test_traduz_alerta_suricata_e_aminer():
    df = pd.concat(
        [
            _alertas(name="Suricata: Alert - ET SCAN Possible Nmap User-Agent Observed"),
            _alertas(name="AMiner: New event type.", time_label="false_positive"),
        ],
        ignore_index=True,
    )
    out = traduzir_alertas(df, "fox")
    assert out["ids"].tolist() == ["Suricata", "AMiner"]
    assert out.loc[0, "nivel_wazuh"] == 3
    assert out.loc[0, "severidade_suricata"] == 1
    assert out.loc[1, ["nivel_wazuh", "severidade_suricata"]].isna().all()
    assert out.loc[1, "fase"] == "falso_positivo"


def test_falha_com_valor_sem_traducao():
    with pytest.raises(ValueError, match="sem tradução"):
        traduzir_alertas(_alertas(time_label="nova_fase"), "fox")


def test_traduz_fases():
    df = pd.DataFrame(
        {"scenario": ["fox"], "attack": ["dnsteal"], "start": [1.0e9], "end": [1.1e9]}
    )
    out = traduzir_fases(df)
    assert out.columns.tolist() == ["cenario", "fase", "inicio", "fim"]
    assert out.loc[0, "fase"] == "exfiltracao_dns"
    assert out.loc[0, "inicio"] == 1_000_000_000
