"""App Streamlit: agrupamento das janelas de 1 minuto por host pelo comportamento.

Usa o modelo vencedor do notebook 04-3 (`models/agrupamento_janelas.joblib`).
Execute com `uv run invoke app-agrupamento`.
"""

import streamlit as st

from src.deployment.entradas import ler_json
from src.deployment.interface import cabecalho, exigir, formulario_janela, modelo

ARQUIVO = "agrupamento_janelas.joblib"

cabecalho(
    "Agrupamento de janelas por comportamento",
    "Dada uma janela de 1 minuto de alertas de um host, o modelo diz a qual grupo de "
    "comportamento parecido ela pertence. Os grupos foram achados sem usar os rótulos.",
)
pipeline = exigir(modelo(ARQUIVO), ARQUIVO, "04-3-modelagem-clusterizacao.ipynb")
nomes = ler_json("metricas_agrupamento.json").get("nomes_dos_grupos", {})
st.caption(f"Modelo: `{type(pipeline[-1]).__name__}` com {pipeline[-1].n_clusters} grupos")

resultado = formulario_janela("Realizar predição")
if resultado is not None:
    _, atributos = resultado
    grupo = int(pipeline.predict(atributos.reindex(columns=pipeline.feature_names_in_))[0])

    st.subheader("Saída")
    descricao = nomes.get(str(grupo))
    st.info(
        f"Esta janela pertence ao **grupo {grupo}**" + (f": {descricao}." if descricao else ".")
    )
    if nomes:
        with st.expander("Todos os grupos (tipos de alerta mais frequentes e volume médio)"):
            st.table({f"grupo {k}": v for k, v in nomes.items()})
