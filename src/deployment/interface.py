"""Peças de tela compartilhadas pelos apps Streamlit dos modelos.

O formulário da janela de 1 minuto é o mesmo nos apps de classificação, agrupamento e
anomalia: só muda o modelo que recebe a janela e a frase do resultado. Os três modelos levam
dentro o próprio pré-processamento (escalas, pré-processador do notebook 03 e atributos) e
recebem a janela crua; o formulário tira deles os tipos de host e de alerta que oferece.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.deployment.entradas import (
    carregar_modelo,
    codigo_da_coluna,
    colunas_codigo,
    colunas_por_ids,
    exemplos_janelas,
    montar_janela,
    tipos_host,
)

AUSENTE = "ausente"


@st.cache_resource
def modelo(nome: str):
    """Artefato de `models/`, carregado uma vez por sessão do servidor."""
    return carregar_modelo(nome)


@st.cache_data
def _exemplos_janelas() -> pd.DataFrame:
    return exemplos_janelas()


def exigir(artefato, nome: str, notebook: str):
    """Para o app com uma mensagem clara se o modelo ainda não foi gerado."""
    if artefato is None:
        st.error(
            f"O arquivo `models/{nome}` não existe. Execute o notebook `{notebook}` "
            "para treinar e gravar o modelo."
        )
        st.stop()
    return artefato


def cabecalho(titulo: str, descricao: str) -> None:
    """Título do problema e uma linha explicando o que o modelo faz."""
    st.set_page_config(page_title=titulo, layout="wide")
    st.title(titulo)
    st.caption(descricao)


def seletor_de_exemplo(exemplos: pd.DataFrame, preencher) -> None:
    """Caixa para preencher o formulário com um caso real dos cenários de teste."""
    if exemplos.empty:
        return
    opcoes = ["(preencher à mão)", *exemplos["rotulo"]]

    def ao_mudar():
        escolha = st.session_state["exemplo"]
        if escolha != opcoes[0]:
            preencher(exemplos.loc[exemplos["rotulo"] == escolha].iloc[0])

    st.selectbox(
        "Exemplo real dos cenários de teste (opcional)",
        opcoes,
        key="exemplo",
        on_change=ao_mudar,
        help="Preenche os campos com uma janela da base. A fase serve só de referência: "
        "o modelo não a vê.",
    )


def _valor_ou_ausente(valor):
    return AUSENTE if pd.isna(valor) else int(valor)


def formulario_janela(botao: str, artefato) -> pd.DataFrame | None:
    """Formulário da janela de 1 minuto por host.

    `artefato` é o modelo do app, um `Pipeline` que recebe a janela crua (`pipeline_de_janela`):
    dele vêm o pré-processador e as escalas que definem os campos. Devolve a janela crua, no
    formato de `janelas_1min_host.parquet`, quando o botão é apertado, ou `None` enquanto não
    for.
    """
    pre = artefato.named_steps["preprocessador"]
    escalas = artefato.named_steps["entrada"].escalas
    codigos = colunas_codigo(list(pre.feature_names_in_))
    hosts = tipos_host(pre)
    niveis_wazuh = [AUSENTE, *[int(n) for n in escalas["nivel_wazuh"]]]
    severidades = [AUSENTE, *sorted(int(n) for n in escalas["severidade_suricata"])]

    def preencher(linha):
        st.session_state["tipo_host"] = str(linha["tipo_host"])
        st.session_state["hora"] = int(linha["hora"])
        st.session_state["nivel_wazuh_max"] = _valor_ou_ausente(linha["nivel_wazuh_max"])
        st.session_state["severidade"] = _valor_ou_ausente(linha["severidade_suricata_mais_grave"])
        intervalo = linha["intervalo_medio_s"]
        st.session_state["intervalo"] = None if pd.isna(intervalo) else float(intervalo)
        for coluna in codigos:
            st.session_state[coluna] = int(linha[coluna])

    # Valores iniciais pela Session State (e não pelo `value` dos campos), para o exemplo
    # escolhido poder sobrescrevê-los sem aviso do Streamlit
    padroes = {
        "tipo_host": hosts[0],
        "hora": 12,
        "nivel_wazuh_max": AUSENTE,
        "severidade": AUSENTE,
        "intervalo": None,
    }
    for chave, valor in {**padroes, **dict.fromkeys(codigos, 0)}.items():
        st.session_state.setdefault(chave, valor)

    seletor_de_exemplo(_exemplos_janelas(), preencher)

    with st.form("janela"):
        st.subheader("Campos que o modelo usa")
        st.markdown("**Contexto da janela** (1 minuto de alertas de um host)")
        c1, c2, c3, c4, c5 = st.columns(5)
        tipo_host = c1.selectbox("Tipo de host", hosts, key="tipo_host")
        hora = c2.number_input("Hora (UTC)", min_value=0, max_value=23, step=1, key="hora")
        nivel = c3.selectbox(
            "Nível Wazuh máximo",
            niveis_wazuh,
            key="nivel_wazuh_max",
            help="0 a 15, maior = mais grave. Ausente: nenhum alerta do Wazuh/Suricata.",
        )
        severidade = c4.selectbox(
            "Severidade Suricata mais grave",
            severidades,
            key="severidade",
            help="1 a 3, 1 = mais grave. Ausente: nenhum alerta do Suricata.",
        )
        intervalo = c5.number_input(
            "Intervalo médio entre alertas (s)",
            min_value=0.0,
            key="intervalo",
            help="Deixe vazio se a janela tem um único alerta sem anterior conhecido.",
        )

        st.markdown("**Quantidade de alertas de cada tipo no minuto**")
        contagens = {}
        for ids, colunas in colunas_por_ids(codigos).items():
            with st.expander(f"{ids} ({len(colunas)} tipos)", expanded=ids == "Wazuh"):
                grade = st.columns(6)
                for i, coluna in enumerate(colunas):
                    contagens[coluna] = grade[i % 6].number_input(
                        codigo_da_coluna(coluna), min_value=0, step=1, key=coluna
                    )
        enviado = st.form_submit_button(botao, type="primary")

    if not enviado:
        return None
    janela = montar_janela(
        contagens,
        tipo_host,
        hora,
        None if nivel == AUSENTE else nivel,
        None if severidade == AUSENTE else severidade,
        intervalo,
    )
    if janela["n_alertas"].iloc[0] == 0:
        st.warning("A janela não tem nenhum alerta: informe pelo menos uma contagem.")
        return None
    with st.expander("Campos calculados a partir das contagens"):
        st.dataframe(
            janela[
                [
                    "n_alertas",
                    "tipos_alerta",
                    "entropia_tipos",
                    "alertas_wazuh",
                    "alertas_suricata",
                    "alertas_aminer",
                ]
            ],
            hide_index=True,
        )
    return janela
