"""App Streamlit: quantos alertas um host vai gerar nos próximos minutos.

Usa o modelo vencedor do notebook 04-2 (`models/regressao_alertas_10min.joblib`): um pipeline
com o pré-processamento dentro, que lê o bloco de 10 minutos por host cru e prevê o bloco
seguinte. Horizontes maiores encadeiam as previsões, bloco a bloco (`prever_horizonte`).
Execute com `uv run invoke app-regressao`.
"""

import pandas as pd
import streamlit as st

from src.deployment.entradas import (
    DEFASAGENS,
    HORIZONTES,
    MINUTOS_POR_BLOCO,
    exemplos_blocos,
    ler_json,
    montar_bloco,
    prever_horizonte,
    tipos_host,
)
from src.deployment.interface import cabecalho, exigir, modelo, seletor_de_exemplo
from src.formatacao import br

ARQUIVO = "regressao_alertas_10min.joblib"
CONTAGENS = [
    ("alertas_wazuh", "Alertas do Wazuh"),
    ("alertas_suricata", "Alertas do Suricata"),
    ("alertas_aminer", "Alertas do AMiner"),
    ("tipos_alerta", "Tipos de alerta distintos"),
    ("minutos_com_alerta", "Minutos com alerta (0 a 10)"),
    ("alertas_ultimo_minuto", "Alertas no último minuto"),
]

cabecalho(
    "Predição de alertas nos próximos minutos",
    "Dado o que um host gerou no bloco de 10 minutos atual e nos 5 anteriores, o modelo "
    "prevê quantos alertas virão nos próximos minutos.",
)
pipeline = exigir(modelo(ARQUIVO), ARQUIVO, "04-2-modelagem-regressao.ipynb")
nome = ler_json("metricas_regressao.json").get("modelo", type(pipeline[-1]).__name__)
st.caption(f"Modelo: {nome}")
hosts = tipos_host(pipeline[0]) or ["webserver"]

padroes = {"tipo_host": hosts[0], "hora": 12, "nivel_wazuh_max": 0, "blocos_desde_alerta": 0}
padroes |= dict.fromkeys([c for c, _ in CONTAGENS] + DEFASAGENS, 0)
for chave, valor in padroes.items():
    st.session_state.setdefault(chave, valor)
st.session_state.setdefault("horizonte", HORIZONTES[0])


def preencher(linha):
    for chave in padroes:
        valor = linha[chave]
        st.session_state[chave] = str(valor) if chave == "tipo_host" else int(valor)


@st.cache_data
def _exemplos() -> pd.DataFrame:
    return exemplos_blocos()


seletor_de_exemplo(_exemplos(), preencher)

with st.form("bloco"):
    st.subheader("Campos que o modelo usa")
    st.markdown("**Bloco atual** (os últimos 10 minutos do host)")
    c1, c2, c3 = st.columns(3)
    tipo_host = c1.selectbox("Tipo de host", hosts, key="tipo_host")
    hora = c2.number_input("Hora (UTC)", min_value=0, max_value=23, step=1, key="hora")
    nivel = c3.number_input(
        "Nível Wazuh máximo",
        min_value=0,
        max_value=15,
        step=1,
        key="nivel_wazuh_max",
        help="0 = nenhum alerta do Wazuh no bloco; os níveis reais começam em 3.",
    )
    colunas = st.columns(len(CONTAGENS))
    valores = {
        chave: coluna.number_input(rotulo, min_value=0, step=1, key=chave)
        for coluna, (chave, rotulo) in zip(colunas, CONTAGENS)
    }

    st.markdown("**Histórico** (alertas em cada um dos 5 blocos anteriores)")
    colunas = st.columns(len(DEFASAGENS) + 1)
    defasagens = [
        coluna.number_input(f"Há {k * 10} min", min_value=0, step=1, key=chave)
        for k, (coluna, chave) in enumerate(zip(colunas, DEFASAGENS), start=1)
    ]
    desde = colunas[-1].number_input(
        "Blocos desde o último alerta",
        min_value=0,
        step=1,
        key="blocos_desde_alerta",
        help="Só conta quando o bloco atual não tem alerta (com alerta, vale 0).",
    )

    st.markdown("**Horizonte da previsão**")
    minutos = st.select_slider(
        "Prever os próximos (minutos)",
        options=HORIZONTES,
        key="horizonte",
        help="O modelo foi treinado para os próximos 10 minutos. Acima disso, a previsão de "
        "cada bloco de 10 minutos vira a entrada do bloco seguinte, e o erro cresce com o prazo.",
    )
    enviado = st.form_submit_button("Realizar predição", type="primary")

if enviado:
    if valores["minutos_com_alerta"] > 10:
        st.warning("Um bloco tem no máximo 10 minutos com alerta.")
        st.stop()
    bloco = montar_bloco(
        tipo_host,
        hora,
        valores["alertas_wazuh"],
        valores["alertas_suricata"],
        valores["alertas_aminer"],
        valores["tipos_alerta"],
        valores["minutos_com_alerta"],
        valores["alertas_ultimo_minuto"],
        nivel,
        defasagens,
        desde,
    )
    with st.expander("Campos calculados"):
        st.dataframe(
            bloco[["n_alertas", "soma_ultima_hora", "media_ultima_hora", "blocos_desde_alerta"]],
            hide_index=True,
        )
    por_bloco = prever_horizonte(pipeline, bloco, minutos)[0]

    st.subheader("Saída")
    st.metric(f"Alertas previstos nos próximos {minutos} minutos", br(por_bloco.sum(), 0))
    st.caption(f"No bloco atual foram {br(int(bloco['n_alertas'].iloc[0]))} alertas.")
    if len(por_bloco) > 1:
        st.markdown("**Previsão por bloco de 10 minutos**")
        inicio = range(0, minutos, MINUTOS_POR_BLOCO)
        st.bar_chart(
            pd.DataFrame(
                {
                    "minutos à frente": [f"{m}–{m + MINUTOS_POR_BLOCO}" for m in inicio],
                    "alertas previstos": por_bloco,
                }
            ),
            x="minutos à frente",
            y="alertas previstos",
            sort=False,
        )
        st.caption(
            "Acima de 10 minutos, cada bloco previsto vira a entrada do bloco seguinte: "
            "a estimativa fica menos precisa quanto maior o prazo."
        )
