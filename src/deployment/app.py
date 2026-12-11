"""Aplicação Streamlit com os quatro modelos vencedores, um por página.

Execute com `uv run invoke app` ou `uv run streamlit run src/deployment/app.py`. Cada página
também roda sozinha (`uv run invoke app-classificacao`, `app-regressao`, `app-agrupamento`,
`app-anomalia`).
"""

from pathlib import Path

import streamlit as st

PASTA = Path(__file__).parent
PAGINAS = [
    ("app_classificacao.py", "Classificação", ":material/category:"),
    ("app_regressao.py", "Regressão", ":material/trending_up:"),
    ("app_agrupamento.py", "Agrupamento", ":material/bubble_chart:"),
    ("app_anomalia.py", "Detecção de anomalia", ":material/warning:"),
]


def main() -> None:
    """Menu lateral com uma página por modelo."""
    paginas = [
        st.Page(PASTA / arquivo, title=titulo, icon=icone) for arquivo, titulo, icone in PAGINAS
    ]
    st.navigation(paginas).run()


if __name__ == "__main__":
    main()
