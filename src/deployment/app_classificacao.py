"""App Streamlit: classificação da fase do ataque numa janela de 1 minuto por host.

Usa o modelo vencedor do notebook 04-1 (`models/classificacao_fase.joblib`), um `Pipeline` que
recebe a janela crua e leva dentro o próprio pré-processamento.
Execute com `uv run invoke app-classificacao`.
"""

import pandas as pd
import streamlit as st

from src.deployment.interface import cabecalho, exigir, formulario_janela, modelo
from src.formatacao import br_pct

ARQUIVO = "classificacao_fase.joblib"

cabecalho(
    "Classificação da fase do ataque",
    "Dada uma janela de 1 minuto de alertas de um host, o modelo diz em que fase do ataque "
    "ela está, ou se é só ruído normal (falso_positivo).",
)
classificador = exigir(modelo(ARQUIVO), ARQUIVO, "04-1-modelagem-classificacao.ipynb")
st.caption(f"Modelo: `{type(classificador.named_steps['modelo'].estimador_).__name__}`")

janela = formulario_janela("Realizar predição", classificador)
if janela is not None:
    proba = classificador.predict_proba(janela)[0]
    classes = pd.Series(proba, index=classificador.classes_).sort_values(ascending=False)
    fase = classes.index[0]

    st.subheader("Saída")
    texto = (
        f"Esta janela pertence à classe **{fase}** (probabilidade de {br_pct(classes.iloc[0], 0)})."
    )
    if fase == "falso_positivo":
        st.success(texto)
    else:
        st.error(texto)
    grafico = classes.rename_axis("fase").reset_index(name="probabilidade")
    st.bar_chart(grafico, x="fase", y="probabilidade", horizontal=True, sort="-probabilidade")
