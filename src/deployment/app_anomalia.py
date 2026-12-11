"""App Streamlit: detecção de anomalia numa janela de 1 minuto por host.

Usa o detector vencedor do notebook 04-4 (`models/anomalia_janelas.joblib`), treinado só com
janelas normais: um `Pipeline` que recebe a janela crua e leva dentro o próprio
pré-processamento e o limiar do alarme.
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
detector = exigir(modelo(ARQUIVO), ARQUIVO, "04-4-modelagem-deteccao-anomalia.ipynb")
com_limiar = detector.named_steps["detector"]
limiar = com_limiar.limiar_
st.caption(
    f"Modelo: {com_limiar.nome} · limiar = percentil {com_limiar.percentil} do erro "
    "nas janelas normais do treino"
)

janela = formulario_janela("Realizar predição", detector)
if janela is not None:
    score = float(score_anomalia(detector, janela)[0])
    razao = score / limiar

    st.subheader("Saída")
    if detector.predict(janela)[0] == -1:
        st.error(f"Esta janela é uma **anomalia**: o score é {br(razao, 1)} vezes o limiar.")
    else:
        st.success(f"Esta janela é **normal**: o score é {br(razao, 2)} vezes o limiar.")
    st.caption(f"Score (erro de reconstrução) = {br(score, 5)} · limiar = {br(limiar, 5)}")
