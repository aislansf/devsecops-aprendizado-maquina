"""App Streamlit: agrupamento das janelas de 1 minuto por host pelo comportamento.

Usa o modelo vencedor do notebook 04-3 (`models/agrupamento_janelas.joblib`), um `Pipeline` que
recebe a janela crua e leva dentro o próprio pré-processamento e o nome de cada grupo.
Execute com `uv run invoke app-agrupamento`.
"""

import streamlit as st

from src.deployment.interface import cabecalho, exigir, formulario_janela, modelo

ARQUIVO = "agrupamento_janelas.joblib"

cabecalho(
    "Agrupamento de janelas por comportamento",
    "Dada uma janela de 1 minuto de alertas de um host, o modelo diz a qual grupo de "
    "comportamento parecido ela pertence. Os grupos foram achados sem usar os rótulos.",
)
agrupador = exigir(modelo(ARQUIVO), ARQUIVO, "04-3-modelagem-clusterizacao.ipynb")
grupos = agrupador.named_steps["modelo"]
nomes = grupos.nomes or {}
algoritmo = grupos.estimador_
k = getattr(algoritmo, "n_clusters", len(nomes))
st.caption(f"Modelo: `{type(algoritmo).__name__}` com {k} grupos")

janela = formulario_janela("Realizar predição", agrupador)
if janela is not None:
    grupo = int(agrupador.predict(janela)[0])

    st.subheader("Saída")
    descricao = grupos.nome(grupo)
    st.info(
        f"Esta janela pertence ao **grupo {grupo}**" + (f": {descricao}." if descricao else ".")
    )
    if nomes:
        with st.expander("Todos os grupos (tipos de alerta mais frequentes e volume médio)"):
            st.table({f"grupo {g}": n for g, n in sorted(nomes.items())})
