"""App Streamlit: detecção de anomalia numa janela de 1 minuto por host.

Usa o detector vencedor do notebook 04-4 (`models/anomalia_janelas.joblib`), treinado só com
janelas normais, e o limiar gravado com ele.
Execute com `uv run invoke app-anomalia`.
"""

import streamlit as st

from src.deployment.interface import cabecalho, exigir, formulario_janela, modelo
from src.formatacao import br
from src.model.anomalia import score_anomalia

ARQUIVO = "anomalia_janelas.joblib"

cabecalho(
    "Detecção de anomalia",
    "Dada uma janela de 1 minuto de alertas de um host, o detector diz se ela foge do "
    "comportamento normal visto no treino.",
)
artefato = exigir(modelo(ARQUIVO), ARQUIVO, "04-4-modelagem-deteccao-anomalia.ipynb")
limiar = artefato["limiar"]
st.caption(
    f"Modelo: {artefato['nome']} · limiar = percentil {artefato['percentil_limiar']} do erro "
    "nas janelas normais do treino"
)

resultado = formulario_janela("Realizar predição")
if resultado is not None:
    _, atributos = resultado
    X = atributos[artefato["atributos"]].to_numpy()
    score = float(score_anomalia(artefato["detector"], X)[0])
    razao = score / limiar

    st.subheader("Saída")
    if score > limiar:
        st.error(f"Esta janela é uma **anomalia**: o score é {br(razao, 1)} vezes o limiar.")
    else:
        st.success(f"Esta janela é **normal**: o score é {br(razao, 2)} vezes o limiar.")
    st.caption(f"Score (erro de reconstrução) = {br(score, 5)} · limiar = {br(limiar, 5)}")
