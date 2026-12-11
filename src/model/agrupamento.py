"""Ferramentas para comparar algoritmos de agrupamento no padrão do scikit-learn.

O `GridSearchCV` e o `cross_validate` foram feitos para modelos supervisionados: precisam de
uma divisão em treino e teste e de uma nota calculada no teste. No agrupamento não há
resposta certa, então:

- `BaseInteira` é uma "divisão" única em que a amostra toda é treino e teste ao mesmo tempo
  (usada pelo `GridSearchCV` para escolher os parâmetros);
- `Subamostras` sorteia várias subamostras, cada uma treino e teste de si mesma (usada pelo
  `cross_validate` para medir a estabilidade);
- os *scorers* recebem o modelo ajustado e calculam as medidas de forma (silhueta,
  Calinski-Harabasz, Davies-Bouldin) sobre os grupos que ele achou. O rótulo `y`, quando
  existe, só entra nas medidas externas (ARI e AMI): os algoritmos nunca o veem.

O ruído (rótulo -1 do DBSCAN, HDBSCAN e OPTICS) fica de fora das medidas de forma e entra
como um grupo à parte nas medidas externas.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClusterMixin, clone
from sklearn.cluster import kmeans_plusplus
from sklearn.metrics import (
    adjusted_mutual_info_score,
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    pairwise_distances,
    silhouette_score,
)
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline

from src.model.base import como_no_treino, pipeline_de_janela

RUIDO = -1
#: Máximo de pontos usados na silhueta (ela custa n² distâncias)
AMOSTRA_SILHUETA = 5000


class BaseInteira:
    """Uma única "divisão": a base toda serve de treino e de teste."""

    def split(self, X, y=None, groups=None):
        todos = np.arange(len(X))
        yield todos, todos

    def get_n_splits(self, X=None, y=None, groups=None):
        return 1


class Subamostras:
    """`n_splits` sorteios de `frac` das linhas, sem repetição; cada sorteio é treino e teste."""

    def __init__(self, n_splits=10, frac=0.8, random_state=None):
        self.n_splits = n_splits
        self.frac = frac
        self.random_state = random_state

    def split(self, X, y=None, groups=None):
        rng = np.random.RandomState(self.random_state)
        tamanho = int(self.frac * len(X))
        for _ in range(self.n_splits):
            escolhidos = np.sort(rng.choice(len(X), tamanho, replace=False))
            yield escolhidos, escolhidos

    def get_n_splits(self, X=None, y=None, groups=None):
        return self.n_splits


def rotulos(estimador, X):
    """Dados já transformados e o grupo de cada linha, para modelo, pipeline ou GridSearchCV.

    Usa `labels_` quando o modelo foi ajustado nessas mesmas linhas (o caso de `BaseInteira`
    e `Subamostras`); senão, `predict`. Modelos sem `labels_` (mistura gaussiana) usam
    `predict`.
    """
    if isinstance(estimador, Pipeline):
        X = estimador[:-1].transform(X)
        estimador = estimador[-1]
    X = np.asarray(X, dtype=float)
    if isinstance(estimador, GridSearchCV):
        estimador = estimador.best_estimator_
    grupos = getattr(estimador, "labels_", None)
    if grupos is None or len(grupos) != len(X):
        grupos = estimador.predict(X)
    return X, np.asarray(grupos)


def _sem_ruido(X, grupos):
    dentro = grupos != RUIDO
    return X[dentro], grupos[dentro]


def _validos(grupos) -> bool:
    """As medidas de forma exigem de 2 a n − 1 grupos."""
    return 2 <= len(np.unique(grupos)) < len(grupos)


def silhueta(estimador, X, y=None):
    """Silhueta média (de −1 a 1, maior é melhor), sem o ruído. −1 se não houver 2 grupos."""
    X, grupos = _sem_ruido(*rotulos(estimador, X))
    if not _validos(grupos):
        return -1.0
    amostra = min(AMOSTRA_SILHUETA, len(X))
    return float(silhouette_score(X, grupos, sample_size=amostra, random_state=42))


def calinski_harabasz(estimador, X, y=None):
    """Dispersão entre grupos ÷ dispersão dentro deles (maior é melhor), sem o ruído."""
    X, grupos = _sem_ruido(*rotulos(estimador, X))
    return float(calinski_harabasz_score(X, grupos)) if _validos(grupos) else 0.0


def neg_davies_bouldin(estimador, X, y=None):
    """Davies-Bouldin com sinal trocado (o scikit-learn maximiza), sem o ruído."""
    X, grupos = _sem_ruido(*rotulos(estimador, X))
    return -float(davies_bouldin_score(X, grupos)) if _validos(grupos) else -10.0


def n_grupos(estimador, X, y=None):
    """Quantos grupos o algoritmo achou (o ruído não conta)."""
    _, grupos = rotulos(estimador, X)
    return int(len(np.unique(grupos[grupos != RUIDO])))


def ruido(estimador, X, y=None):
    """Fração das linhas marcadas como ruído (−1)."""
    _, grupos = rotulos(estimador, X)
    return float(np.mean(grupos == RUIDO))


def maior_grupo(estimador, X, y=None):
    """Fração das linhas no maior grupo (o ruído não conta): perto de 1 = a base inteira num
    grupo só e um punhado de exceções, uma divisão que infla a silhueta sem separar nada."""
    _, grupos = rotulos(estimador, X)
    grupos = grupos[grupos != RUIDO]
    if len(grupos) == 0:
        return 0.0
    return float(pd.Series(grupos).value_counts().max() / len(grupos))


def ari(estimador, X, y):
    """ARI (*Adjusted Rand Index*) entre os grupos e o rótulo: 0 = acaso, 1 = idênticos."""
    _, grupos = rotulos(estimador, X)
    return float(adjusted_rand_score(np.asarray(y), grupos))


def ami(estimador, X, y):
    """AMI (*Adjusted Mutual Information*) entre os grupos e o rótulo: 0 = acaso, 1 = idênticos."""
    _, grupos = rotulos(estimador, X)
    return float(adjusted_mutual_info_score(np.asarray(y), grupos))


#: Medidas para o `cross_validate` (nome -> scorer)
METRICAS = {
    "silhueta": silhueta,
    "calinski_harabasz": calinski_harabasz,
    "neg_davies_bouldin": neg_davies_bouldin,
    "n_grupos": n_grupos,
    "ruido": ruido,
    "maior_grupo": maior_grupo,
    "ari": ari,
    "ami": ami,
}


def ranking(tabela: pd.DataFrame) -> pd.DataFrame:
    """Uma vitória por medida de forma (maior silhueta e Calinski-Harabasz, menor
    Davies-Bouldin); ordena por vitórias e desempata pela silhueta."""
    vitorias = (
        (tabela["silhueta"] == tabela["silhueta"].max()).astype(int)
        + (tabela["Calinski-Harabasz"] == tabela["Calinski-Harabasz"].max()).astype(int)
        + (tabela["Davies-Bouldin"] == tabela["Davies-Bouldin"].min()).astype(int)
    )
    return tabela.assign(vitórias=vitorias).sort_values(["vitórias", "silhueta"], ascending=False)


def concordancia(grupos_a, grupos_b) -> float:
    """Fração das linhas em que cada grupo de `a` cai no grupo de `b` com que mais divide
    linhas. O ruído de `a` conta como desacordo."""
    grupos_a, grupos_b = np.asarray(grupos_a), np.asarray(grupos_b)
    com_grupo = grupos_a != RUIDO
    if not com_grupo.any():
        return 0.0
    cruzada = pd.crosstab(grupos_a[com_grupo], grupos_b[com_grupo])
    return float(cruzada.max(axis=1).sum() / len(grupos_a))


def nomear_grupos(
    presenca: pd.DataFrame,
    volume: pd.Series,
    ignorar=(),
    minimo: float = 0.5,
    max_tipos: int = 2,
) -> dict:
    """Nome de cada grupo pela regra: os tipos de alerta presentes em pelo menos `minimo` das
    janelas do grupo (no máximo `max_tipos`, do mais para o menos presente), mais o volume
    mediano de alertas por minuto. Os tipos escolhidos aparecem em ordem alfabética, para que
    grupos com os mesmos tipos tenham o mesmo rótulo e só o volume os diferencie.

    - `presenca`: uma linha por grupo, uma coluna por tipo de alerta, com a fração das
      janelas do grupo em que o tipo aparece;
    - `volume`: alertas por janela (mediana) de cada grupo;
    - `ignorar`: tipos genéricos que aparecem em quase tudo e não distinguem grupos.

    Sem tipo acima do mínimo, o grupo leva o tipo mais presente e "e outros". Nomes repetidos
    ganham o número do grupo.
    """
    nomes = {}
    for grupo, linha in presenca.iterrows():
        linha = linha.drop(labels=list(ignorar), errors="ignore").sort_values(ascending=False)
        tipos = sorted(linha[linha >= minimo].index[:max_tipos])
        rotulo = " + ".join(tipos) if tipos else f"{linha.index[0]} e outros"
        alertas = int(round(volume.loc[grupo]))
        nomes[grupo] = f"{rotulo} · {alertas} {'alerta' if alertas == 1 else 'alertas'}/min"
    repetidos = pd.Series(nomes).duplicated(keep=False)
    return {g: f"{n} (grupo {g})" if repetidos[g] else n for g, n in nomes.items()}


# ---------------------------------------------------------------------------
# Três algoritmos que o scikit-learn não traz, no padrão dele (fit, labels_, predict)
# ---------------------------------------------------------------------------


class KMedoids(ClusterMixin, BaseEstimator):
    """K-medoids pelo método alternado: o centro de cada grupo é uma janela real (o medoide).

    1. sorteia k medoides com a regra do k-means++ (longe uns dos outros);
    2. cada ponto vai para o medoide mais perto;
    3. em cada grupo, o novo medoide é o ponto com a menor soma de distâncias aos outros;
    4. repete 2 e 3 até os medoides pararem.

    Aceita qualquer distância de `pairwise_distances` (ex.: `"manhattan"`). Guarda a matriz de
    distâncias inteira (n² números): use em amostras de alguns milhares de pontos.
    """

    def __init__(self, n_clusters=3, metric="euclidean", max_iter=100, random_state=None):
        self.n_clusters = n_clusters
        self.metric = metric
        self.max_iter = max_iter
        self.random_state = random_state

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        rng = np.random.RandomState(self.random_state)
        distancias = pairwise_distances(X, metric=self.metric)
        medoides = [rng.randint(len(X))]
        for _ in range(1, self.n_clusters):
            mais_perto = distancias[:, medoides].min(axis=1) ** 2
            if mais_perto.sum() == 0:
                medoides.append(rng.randint(len(X)))
            else:
                medoides.append(rng.choice(len(X), p=mais_perto / mais_perto.sum()))
        medoides = np.array(medoides)
        for self.n_iter_ in range(1, self.max_iter + 1):
            grupos = distancias[:, medoides].argmin(axis=1)
            novos = medoides.copy()
            for k in range(self.n_clusters):
                membros = np.flatnonzero(grupos == k)
                if len(membros):
                    custo = distancias[np.ix_(membros, membros)].sum(axis=1)
                    novos[k] = membros[custo.argmin()]
            if np.array_equal(novos, medoides):
                break
            medoides = novos
        self.medoid_indices_ = medoides
        self.cluster_centers_ = X[medoides]
        self.labels_ = distancias[:, medoides].argmin(axis=1)
        self.inertia_ = float(distancias[np.arange(len(X)), medoides[self.labels_]].sum())
        return self

    def predict(self, X):
        distancias = pairwise_distances(
            np.asarray(X, dtype=float), self.cluster_centers_, metric=self.metric
        )
        return distancias.argmin(axis=1)


class FuzzyCMeans(ClusterMixin, BaseEstimator):
    """Fuzzy C-Means: cada ponto pertence a todos os grupos, com graus que somam 1.

    O fuzzificador `m` (maior que 1) diz o quanto os grupos se misturam: perto de 1, vira o
    K-means; quanto maior, mais difusa a fronteira. `pertinencia_` guarda o grau de cada ponto
    em cada grupo, e `labels_` é o grupo de maior pertinência.
    """

    def __init__(self, n_clusters=3, m=2.0, max_iter=150, tol=1e-5, random_state=None):
        self.n_clusters = n_clusters
        self.m = m
        self.max_iter = max_iter
        self.tol = tol
        self.random_state = random_state

    def _pertinencia(self, X, centros):
        distancias = pairwise_distances(X, centros) + 1e-12
        inverso = distancias ** (-2 / (self.m - 1))
        return inverso / inverso.sum(axis=1, keepdims=True)

    def fit(self, X, y=None):
        if self.m <= 1:
            raise ValueError("O fuzzificador m precisa ser maior que 1.")
        X = np.asarray(X, dtype=float)
        centros, _ = kmeans_plusplus(X, self.n_clusters, random_state=self.random_state)
        for self.n_iter_ in range(1, self.max_iter + 1):
            pesos = self._pertinencia(X, centros) ** self.m
            novos = pesos.T @ X / pesos.sum(axis=0)[:, None]
            mudanca = np.abs(novos - centros).max()
            centros = novos
            if mudanca < self.tol:
                break
        self.cluster_centers_ = centros
        self.pertinencia_ = self._pertinencia(X, centros)
        self.labels_ = self.pertinencia_.argmax(axis=1)
        return self

    def predict(self, X):
        return self._pertinencia(np.asarray(X, dtype=float), self.cluster_centers_).argmax(axis=1)


class SOM(ClusterMixin, BaseEstimator):
    """Mapa auto-organizável (SOM, *Self-Organizing Map*): uma grade de neurônios.

    A cada passo, um ponto sorteado puxa para si o neurônio mais perto (o vencedor) e, com
    menos força, os vizinhos dele na grade. O raio da vizinhança (`sigma`) e a taxa de
    aprendizado (`taxa`) diminuem ao longo do treino. No fim, cada ponto vai para o neurônio
    mais perto: uma grade de `linhas` × `colunas` dá esse número de grupos.
    """

    def __init__(self, linhas=2, colunas=2, sigma=1.0, taxa=0.5, n_iter=5000, random_state=None):
        self.linhas = linhas
        self.colunas = colunas
        self.sigma = sigma
        self.taxa = taxa
        self.n_iter = n_iter
        self.random_state = random_state

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        rng = np.random.RandomState(self.random_state)
        n_neuronios = self.linhas * self.colunas
        pesos = X[rng.choice(len(X), n_neuronios, replace=len(X) < n_neuronios)].copy()
        grade = np.array(
            [(i, j) for i in range(self.linhas) for j in range(self.colunas)], dtype=float
        )
        for t in range(self.n_iter):
            fracao = 1 - t / self.n_iter
            x = X[rng.randint(len(X))]
            vencedor = ((pesos - x) ** 2).sum(axis=1).argmin()
            raio = self.sigma * fracao + 1e-3
            vizinhanca = np.exp(-((grade - grade[vencedor]) ** 2).sum(axis=1) / (2 * raio**2))
            pesos += self.taxa * fracao * vizinhanca[:, None] * (x - pesos)
        self.cluster_centers_ = pesos
        self.labels_ = self.predict(X)
        return self

    def predict(self, X):
        return pairwise_distances(np.asarray(X, dtype=float), self.cluster_centers_).argmin(axis=1)


# ---------------------------------------------------------------------------------------------
# Arquivo do modelo: da janela crua ao grupo, com o nome de cada grupo
# ---------------------------------------------------------------------------------------------


class GruposNomeados(ClusterMixin, BaseEstimator):
    """Um algoritmo de agrupamento que guarda junto o nome de cada grupo.

    `nomes` ({grupo: nome}) vem de `nomear_grupos`, na linguagem do SOC. `ja_ajustado` envolve
    um modelo já treinado; `fit` treina uma cópia de `estimador`.
    """

    def __init__(self, estimador, nomes: dict | None = None):
        self.estimador = estimador
        self.nomes = nomes

    def fit(self, X, y=None):
        self.estimador_ = clone(self.estimador).fit(np.asarray(X))
        self.labels_ = self.estimador_.labels_
        return self

    @classmethod
    def ja_ajustado(cls, estimador, nomes: dict | None = None) -> GruposNomeados:
        envoltorio = cls(estimador, nomes)
        envoltorio.estimador_ = estimador
        return envoltorio

    def predict(self, X) -> np.ndarray:
        return self.estimador_.predict(como_no_treino(self.estimador_, X))

    def nome(self, grupo: int) -> str | None:
        """Nome do grupo, ou `None` se ele não tiver nome."""
        return (self.nomes or {}).get(int(grupo))


def montar_artefato(
    modelo, atributos: list[str], preprocessador, escalas: dict, nomes: dict
) -> Pipeline:
    """O arquivo `models/agrupamento_janelas.joblib`: da janela crua ao grupo.

    Junta, já ajustados, tudo o que uma janela nova precisa (`pipeline_de_janela`): as escalas
    ordinais, o pré-processador do notebook 03, as colunas de comportamento e, no passo
    `modelo`, o algoritmo vencedor com o nome de cada grupo (`GruposNomeados`).

    `predict` recebe janelas no formato de `janelas_1min_host.parquet` e devolve o grupo;
    `artefato[-1].nome(grupo)` dá o nome dele.
    """
    nomes = {int(g): str(n) for g, n in nomes.items()}
    final = ("modelo", GruposNomeados.ja_ajustado(modelo, nomes))
    return pipeline_de_janela(preprocessador, escalas, atributos, final)
