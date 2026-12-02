"""Serviço de classificação das janelas em produção (notebook 06).

Recebe alertas brutos, no formato de `data/raw/alertas.csv` e **sem rótulos**, e refaz o
caminho do treino, peça por peça:

1. tratamento dos alertas (notebook 02): tipo de host, linhas idênticas agrupadas em
   `n_alertas` e intervalo desde o alerta anterior do mesmo host;
2. janelas de 1 minuto por host (`montar_janelas`, notebook 03);
3. codificação das severidades pela escala ordinal e o pré-processador ajustado no treino
   (notebook 03);
4. o modelo de classificação (notebook 04-1), que devolve a fase provável e P(ataque).

O serviço guarda, entre um lote e outro, o último alerta de cada host (para o intervalo) e o
último minuto já classificado (para avisar de alertas atrasados), e registra um resumo de cada
lote para o monitoramento.

Uso pela linha de comando, a partir da raiz do repositório:

    uv run python -m src.deployment.classificador entrada.csv saida.csv
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import OneHotEncoder

from src.data.janelas import CHAVE_JANELA, FALSO_POSITIVO, SEM_ROTULO, montar_janelas
from src.model.classificacao import probabilidades

COLUNAS_OBRIGATORIAS = [
    "cenario",
    "tempo",
    "ids",
    "codigo",
    "host",
    "nivel_wazuh",
    "severidade_suricata",
]
ROTULOS = ["fase", "evento", "ataque"]
ESCALA_DA_COLUNA = {
    "nivel_wazuh_max": "nivel_wazuh",
    "severidade_suricata_mais_grave": "severidade_suricata",
}
TIPO_MAIL_NOMEADO = "mail_nomeado"
LIMIAR_PADRAO = 0.5


def tipo_do_host(host) -> str:
    """Papel da máquina, pela regra do notebook 02.

    Os servidores fixos viram o próprio nome (com `_` no lugar de `-`); as caixas de e-mail
    nomeadas (`<nome>_mail`) viram `mail_nomeado`.
    """
    host = str(host)
    return TIPO_MAIL_NOMEADO if host.endswith("_mail") else host.replace("-", "_")


def tratar_alertas(alertas: pd.DataFrame, ultimo_tempo: dict | None = None) -> pd.DataFrame:
    """Leva alertas brutos ao formato de `alertas_tratado.parquet` (notebook 02).

    Os rótulos (`fase`, `evento`, `ataque`), se vierem, são descartados: em produção ninguém
    os conhece. As colunas são recriadas com o valor neutro só porque `montar_janelas` as
    espera. `ultimo_tempo` ({(cenario, host): tempo}) dá o alerta anterior de cada host
    vindo de lotes passados, para o primeiro intervalo do lote não ficar vazio.
    """
    faltam = [c for c in COLUNAS_OBRIGATORIAS if c not in alertas.columns]
    if faltam:
        raise ValueError(f"Faltam colunas nos alertas: {faltam}")

    df = alertas.drop(columns=[c for c in ROTULOS if c in alertas.columns]).copy()
    texto = [c for c in df.columns if c not in ("tempo", "nivel_wazuh", "severidade_suricata")]
    df[texto] = df[texto].astype(str)
    df["tempo"] = pd.to_numeric(df["tempo"]).astype("int64")
    for coluna in ["nivel_wazuh", "severidade_suricata"]:
        df[coluna] = pd.to_numeric(df[coluna], errors="coerce").astype("Int64")

    # Linhas idênticas viram uma linha com a contagem (dropna mantém as severidades ausentes)
    df = df.groupby(list(df.columns), dropna=False, sort=False).size().reset_index(name="n_alertas")
    df = df.sort_values(["cenario", "tempo", "host", "codigo"], ignore_index=True)
    df["tipo_host"] = df["host"].map(tipo_do_host)

    anterior = df.groupby(["cenario", "host"])["tempo"].shift()
    if ultimo_tempo:
        de_lotes_passados = pd.Series(
            [ultimo_tempo.get(chave, np.nan) for chave in zip(df["cenario"], df["host"])],
            index=df.index,
            dtype=float,
        )
        anterior = anterior.fillna(de_lotes_passados)
    df["intervalo_anterior_s"] = df["tempo"] - anterior

    df["fase"] = FALSO_POSITIVO
    df["evento"] = SEM_ROTULO
    df["ataque"] = 0
    return df


def ler_escalas(pasta_dados: str | Path) -> dict[str, list[str]]:
    """Níveis de cada escala ordinal (`escala.csv`), na ordem."""
    escala = pd.read_csv(Path(pasta_dados) / "escala.csv", sep=";", dtype={"nivel": str})
    escala = escala.sort_values(["coluna", "ordem"])
    return escala.groupby("coluna")["nivel"].apply(list).to_dict()


def codificar_severidades(janelas: pd.DataFrame, escalas: dict) -> tuple[pd.DataFrame, int]:
    """Troca as severidades pelo código da escala (0 = ausente), como no notebook 03.

    Um valor fora da escala do treino vira 0 e é contado, em vez de derrubar o lote.
    """
    X = janelas.copy()
    fora_da_escala = 0
    for coluna, origem in ESCALA_DA_COLUNA.items():
        niveis = pd.to_numeric(pd.Series(escalas[origem])).tolist()
        codigo_do_nivel = {nivel: i + 1 for i, nivel in enumerate(niveis)}
        valores = pd.to_numeric(X[coluna]).astype("Float64")
        codigos = valores.map(codigo_do_nivel)
        fora_da_escala += int((valores.notna() & codigos.isna()).sum())
        X[coluna] = codigos.fillna(0).astype(int)
    return X, fora_da_escala


class ClassificadorJanelas:
    """Classifica lotes de alertas brutos em janelas de 1 minuto por host.

    - `preprocessador`: o `ColumnTransformer` do notebook 03, já ajustado;
    - `modelo`: o classificador do notebook 04-1; `atributos`: as colunas que ele espera;
    - `escalas`: os níveis de `escala.csv`; a da `fase` desempata a fase da janela;
    - `limiar`: P(ataque) a partir da qual a janela vira alarme (política do notebook 05).
    """

    def __init__(self, preprocessador, modelo, atributos, escalas, limiar=LIMIAR_PADRAO):
        self.preprocessador = preprocessador
        self.modelo = modelo
        self.atributos = list(atributos)
        self.escalas = escalas
        self.limiar = float(limiar)
        self.classes = np.asarray(modelo.classes_)
        self.entrada = list(preprocessador.feature_names_in_)
        self.ultimo_tempo_: dict = {}
        self.ultimo_minuto_: dict = {}
        self.historico_: list[dict] = []

    @classmethod
    def carregar(
        cls, pasta_modelos: str | Path = "models", pasta_dados: str | Path = "data/processed"
    ) -> ClassificadorJanelas:
        """Lê o pré-processador, o modelo e, se existir, a política de alarme do notebook 05."""
        pasta_modelos = Path(pasta_modelos)
        artefato = joblib.load(pasta_modelos / "classificacao_fase.joblib")
        politica = pasta_modelos / "politica_alarme.json"
        limiar = LIMIAR_PADRAO
        if politica.exists():
            limiar = json.loads(politica.read_text(encoding="utf-8"))["limiar_p_ataque"]
        return cls(
            preprocessador=joblib.load(pasta_modelos / "preprocessador_janelas.joblib"),
            modelo=artefato["modelo"],
            atributos=artefato["atributos"],
            escalas=ler_escalas(pasta_dados),
            limiar=limiar,
        )

    def _categorias_tipo_host(self) -> set:
        """Tipos de host que o codificador *one-hot* do pré-processador conhece."""
        for _, transformador, colunas in self.preprocessador.transformers_:
            passos = getattr(transformador, "named_steps", {"": transformador}).values()
            for passo in passos:
                if isinstance(passo, OneHotEncoder) and "tipo_host" in list(colunas):
                    return set(passo.categories_[list(colunas).index("tipo_host")])
        return set()

    def preparar(self, janelas: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
        """Atributos do modelo para cada janela, e os avisos do que fugiu do treino."""
        X, fora_da_escala = codificar_severidades(janelas, self.escalas)
        contagens = [c for c in X.columns if c.startswith("alertas_")]
        desconhecidas = sorted(set(contagens) - set(self.entrada))

        # Tipos de alerta e IDS que não apareceram no lote valem zero
        entrada = X.reindex(columns=self.entrada)
        ausentes = [c for c in self.entrada if c.startswith("alertas_") and c not in X.columns]
        entrada[ausentes] = 0
        atributos = self.preprocessador.transform(entrada)[self.atributos]

        avisos = {
            # tipos de alerta (ou IDS) que o treino não viu: ficam fora do modelo
            "contagens_desconhecidas": desconhecidas,
            "janelas_com_contagem_desconhecida": int((X[desconhecidas] > 0).any(axis=1).sum()),
            "tipos_host_desconhecidos": sorted(
                set(X["tipo_host"].astype(str)) - self._categorias_tipo_host()
            ),
            "severidades_fora_da_escala": fora_da_escala,
            "janelas_fora_da_faixa_do_treino": float(
                ((atributos > 1 + 1e-9) | (atributos < -1e-9)).any(axis=1).mean()
            )
            if len(atributos)
            else 0.0,
        }
        return atributos, avisos

    def _atrasados(self, tratados: pd.DataFrame) -> int:
        """Alertas de minutos já classificados em lotes anteriores (a janela já fechou)."""
        if not self.ultimo_minuto_:
            return 0
        fechado = pd.Series(
            [self.ultimo_minuto_.get(k, -1) for k in zip(tratados["cenario"], tratados["host"])],
            index=tratados.index,
        )
        return int(tratados.loc[tratados["tempo"] // 60 <= fechado, "n_alertas"].sum())

    def classificar(self, alertas: pd.DataFrame, lote=None) -> pd.DataFrame:
        """Classifica um lote de alertas: uma linha por janela, da mais suspeita para a menos.

        O lote deve fechar em minutos inteiros: um minuto dividido entre dois lotes vira duas
        janelas, e os alertas do segundo pedaço contam como atrasados no monitoramento.
        """
        inicio = time.perf_counter()
        tratados = tratar_alertas(alertas, self.ultimo_tempo_)
        atrasados = self._atrasados(tratados)
        janelas = montar_janelas(tratados, self.escalas["fase"])
        X, avisos = self.preparar(janelas)
        proba = probabilidades(self.modelo, X)
        coluna_fp = list(self.classes).index(FALSO_POSITIVO)

        saida = janelas[[*CHAVE_JANELA, "inicio", "tipo_host", "n_alertas", "tipos_alerta"]].copy()
        saida["fase_prevista"] = self.classes[proba.argmax(axis=1)]
        saida["confianca"] = proba.max(axis=1)
        saida["p_ataque"] = 1 - proba[:, coluna_fp]
        saida["alarme"] = saida["p_ataque"] >= self.limiar

        # Estado para o próximo lote
        por_host = tratados.groupby(["cenario", "host"])["tempo"].max()
        self.ultimo_tempo_.update(por_host.to_dict())
        self.ultimo_minuto_.update((por_host // 60).to_dict())

        self.historico_.append(
            {
                "lote": lote if lote is not None else len(self.historico_),
                "alertas": int(tratados["n_alertas"].sum()),
                "janelas": len(saida),
                "alarmes": int(saida["alarme"].sum()),
                "segundos": time.perf_counter() - inicio,
                "alertas_atrasados": atrasados,
                **avisos,
            }
        )
        return saida.sort_values("p_ataque", ascending=False, ignore_index=True)

    def monitoramento(self) -> pd.DataFrame:
        """Um resumo por lote classificado: volume, alarmes, tempo e avisos."""
        return pd.DataFrame(self.historico_)


def main(argv=None) -> None:
    """Classifica um CSV de alertas brutos e grava a fila de janelas em outro CSV."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("entrada", help="CSV de alertas, no formato de data/raw/alertas.csv")
    parser.add_argument("saida", help="CSV de saída: uma linha por janela classificada")
    parser.add_argument("--modelos", default="models", help="pasta dos modelos")
    parser.add_argument("--dados", default="data/processed", help="pasta do escala.csv")
    args = parser.parse_args(argv)

    servico = ClassificadorJanelas.carregar(args.modelos, args.dados)
    fila = servico.classificar(pd.read_csv(args.entrada))
    fila.to_csv(args.saida, index=False)
    print(f"{len(fila)} janelas, {int(fila['alarme'].sum())} em alarme -> {args.saida}")
    for aviso, valor in servico.historico_[-1].items():
        if aviso not in ("lote", "alertas", "janelas", "alarmes", "segundos") and valor:
            print(f"aviso: {aviso} = {valor}")


if __name__ == "__main__":
    main()
