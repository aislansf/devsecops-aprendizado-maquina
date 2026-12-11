import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.tree import DecisionTreeClassifier

from src.data.janelas import codificar_severidades, montar_janelas
from src.deployment.classificador import ClassificadorJanelas, tipo_do_host, tratar_alertas
from src.model.classificacao import montar_artefato

ESCALAS = {
    "fase": ["falso_positivo", "webshell"],
    "nivel_wazuh": ["3", "6", "10"],
    "severidade_suricata": ["3", "2", "1"],
}


def _alertas(linhas):
    """linhas: (tempo, host, ids, codigo, nivel_wazuh, severidade_suricata)."""
    df = pd.DataFrame(
        linhas, columns=["tempo", "host", "ids", "codigo", "nivel_wazuh", "severidade_suricata"]
    )
    return df.assign(cenario="c")


def test_tipo_do_host_segue_a_regra_do_notebook_02():
    assert tipo_do_host("inet-firewall") == "inet_firewall"
    assert tipo_do_host("mail") == "mail"
    assert tipo_do_host("joao_mail") == "mail_nomeado"


def test_tratar_alertas_agrupa_descarta_rotulos_e_usa_o_lote_anterior():
    brutos = _alertas(
        [
            (120, "mail", "Wazuh", "W-Sys-Dov", 3, None),
            (120, "mail", "Wazuh", "W-Sys-Dov", 3, None),
            (130, "mail", "Wazuh", "W-Sys-Dov", 3, None),
        ]
    ).assign(fase="webshell", ataque=1)
    tratados = tratar_alertas(brutos, ultimo_tempo={("c", "mail"): 100})
    assert tratados["n_alertas"].tolist() == [2, 1]
    assert tratados["intervalo_anterior_s"].tolist() == [20, 10]
    assert (tratados["ataque"] == 0).all()
    assert (tratados["fase"] == "falso_positivo").all()


def test_tratar_alertas_sem_coluna_obrigatoria_falha():
    with pytest.raises(ValueError):
        tratar_alertas(_alertas([(60, "mail", "Wazuh", "W-Sys-Dov", 3, None)]).drop(columns="ids"))


def test_codificar_severidades_conta_valor_fora_da_escala():
    janelas = pd.DataFrame(
        {
            "nivel_wazuh_max": pd.array([3, 10, None, 7], dtype="Int64"),
            "severidade_suricata_mais_grave": pd.array([None, 1, 3, None], dtype="Int64"),
        }
    )
    X, fora = codificar_severidades(janelas, ESCALAS)
    assert X["nivel_wazuh_max"].tolist() == [1, 3, 0, 0]
    assert X["severidade_suricata_mais_grave"].tolist() == [0, 3, 1, 0]
    assert fora == 1


def _servico():
    """Um serviço pequeno: pré-processador e árvore ajustados em janelas sintéticas."""
    treino = []
    for minuto in range(40):
        treino.append((minuto * 60, "mail", "Wazuh", "W-Sys-Dov", 3, None))
        if minuto % 4 == 0:
            for _ in range(30):
                treino.append((minuto * 60 + 1, "webserver", "Wazuh", "W-Acc-400", 6, None))
        treino.append((minuto * 60 + 2, "inet-dns", "Suricata", "S-Dns-Qry3", 3, 2))
    janelas = montar_janelas(tratar_alertas(_alertas(treino)), ESCALAS["fase"])
    X, _ = codificar_severidades(janelas, ESCALAS)
    contagens = [c for c in X.columns if c.startswith("alertas_")]
    preprocessador = ColumnTransformer(
        [
            ("contagens", "passthrough", ["n_alertas", *contagens, "nivel_wazuh_max"]),
            ("nominal", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["tipo_host"]),
        ],
        verbose_feature_names_out=False,
    ).set_output(transform="pandas")
    atributos = preprocessador.fit(X).get_feature_names_out().tolist()
    y = np.where(X["n_alertas"] > 10, "webshell", "falso_positivo")
    modelo = DecisionTreeClassifier(random_state=0).fit(preprocessador.transform(X), y)
    artefato = montar_artefato(modelo, atributos, preprocessador, ESCALAS)
    return ClassificadorJanelas(artefato, limiar=0.5)


def test_classificar_lote_novo_com_tipo_desconhecido_e_estado_entre_lotes():
    servico = _servico()
    lote1 = _alertas(
        [(6000 + s, "webserver", "Wazuh", "W-Acc-400", 6, None) for s in range(25)]
        + [(6000, "joao_mail", "Wazuh", "W-Sys-Dov", 3, None)]
    )
    fila = servico.classificar(lote1, lote="primeiro")
    assert len(fila) == 2
    assert fila.loc[0, "host"] == "webserver"  # a mais suspeita vem primeiro
    assert fila.loc[0, "fase_prevista"] == "webshell"
    assert bool(fila.loc[0, "alarme"])
    assert fila["p_ataque"].between(0, 1).all()

    # Segundo lote: um tipo de alerta nunca visto e um alerta atrasado do minuto 100
    lote2 = _alertas(
        [
            (6120, "webserver", "AMiner", "A-Nov-Xyz", None, None),
            (6030, "webserver", "Wazuh", "W-Acc-400", 6, None),
        ]
    )
    servico.classificar(lote2, lote="segundo")
    monitor = servico.monitoramento()
    assert monitor["lote"].tolist() == ["primeiro", "segundo"]
    assert monitor.loc[0, "tipos_host_desconhecidos"] == ["mail_nomeado"]
    # o AMiner também não existia no treino sintético: as duas contagens ficam de fora
    assert monitor.loc[1, "contagens_desconhecidas"] == ["alertas_a_nov_xyz", "alertas_aminer"]
    assert monitor.loc[1, "janelas_com_contagem_desconhecida"] == 1
    assert monitor.loc[1, "alertas_atrasados"] == 1
