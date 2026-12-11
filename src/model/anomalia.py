"""Detecção de anomalias nas janelas de 1 minuto por host (tarefa 5).

Os detectores aprendem só com janelas **normais** (sem ataque) e pontuam janelas novas. Todos
seguem a convenção do scikit-learn para detectores de anomalia:

- `score_samples`: maior = mais normal;
- `decision_function`: negativo = anomalia;
- `predict`: -1 = anomalia, 1 = normal.

O **score de anomalia** usado nas métricas é `-score_samples` (maior = mais suspeito).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, OutlierMixin, clone
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline

from src.model.base import como_no_treino, pipeline_de_janela

# ---------------------------------------------------------------------------------------------
# Detectores no padrão do scikit-learn
# ---------------------------------------------------------------------------------------------


def _escala_segura(escala: np.ndarray, reserva: np.ndarray, minima: float) -> np.ndarray:
    """Troca escalas nulas pela reserva e, se ainda nula, pelo piso `minima`."""
    escala = np.where(escala > 0, escala, reserva)
    return np.where(escala > minima, escala, minima)


class ZScoreDetector(BaseEstimator, OutlierMixin):
    """Anomalia se alguma coluna tiver |z| acima do limiar.

    - `robust=False`: z = (x - média) / desvio, limiar 3;
    - `robust=True`: z modificado = (x - mediana) / (1,4826 · MAD), limiar 3,5.

    Colunas sem variação no treino (um tipo de alerta que nunca aparece no normal) recebem
    a escala `escala_minima`: qualquer valor diferente do visto no treino fica muito longe.
    """

    def __init__(self, robust=False, threshold=None, escala_minima=0.01):
        self.robust = robust
        self.threshold = threshold
        self.escala_minima = escala_minima

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        desvio = X.std(axis=0)
        if self.robust:
            self.center_ = np.median(X, axis=0)
            escala = 1.4826 * np.median(np.abs(X - self.center_), axis=0)
        else:
            self.center_ = X.mean(axis=0)
            escala = desvio
        self.scale_ = _escala_segura(escala, desvio, self.escala_minima)
        limiar = self.threshold if self.threshold is not None else (3.5 if self.robust else 3.0)
        self.offset_ = -limiar
        return self

    def score_samples(self, X):
        z = np.abs((np.asarray(X, dtype=float) - self.center_) / self.scale_)
        return -z.max(axis=1)

    def decision_function(self, X):
        return self.score_samples(X) - self.offset_

    def predict(self, X):
        return np.where(self.decision_function(X) < 0, -1, 1)


class IQRDetector(BaseEstimator, OutlierMixin):
    """Cercas de Tukey por coluna: fora de [Q1 - k·IQR, Q3 + k·IQR] é anomalia.

    O score é o excesso além da cerca, medido em IQRs: `aggregation="max"` usa a coluna mais
    distante; `"sum"` soma o excesso de todas. Anomalia se o excesso for maior que zero.
    """

    def __init__(self, k=1.5, aggregation="max", escala_minima=0.01):
        self.k = k
        self.aggregation = aggregation
        self.escala_minima = escala_minima

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        q1, q3 = np.percentile(X, [25, 75], axis=0)
        self.scale_ = _escala_segura(q3 - q1, X.std(axis=0), self.escala_minima)
        self.lower_ = q1 - self.k * (q3 - q1)
        self.upper_ = q3 + self.k * (q3 - q1)
        self.offset_ = 0.0
        return self

    def _excesso(self, X):
        X = np.asarray(X, dtype=float)
        acima = np.maximum(X - self.upper_, 0)
        abaixo = np.maximum(self.lower_ - X, 0)
        return (acima + abaixo) / self.scale_

    def score_samples(self, X):
        excesso = self._excesso(X)
        if self.aggregation == "sum":
            return -excesso.sum(axis=1)
        return -excesso.max(axis=1)

    def decision_function(self, X):
        return self.score_samples(X) - self.offset_ + 1e-12

    def predict(self, X):
        return np.where(self.score_samples(X) < 0, -1, 1)


class AutoencoderDetector(BaseEstimator, OutlierMixin):
    """Rede neural treinada para reconstruir a própria entrada passando por um gargalo.

    O score de anomalia é o erro quadrático médio de reconstrução da janela. O limiar é o
    percentil `1 - contamination` desse erro nas janelas de treino.
    """

    def __init__(
        self,
        hidden_layer_sizes=(32, 8, 32),
        activation="relu",
        alpha=1e-4,
        max_iter=60,
        contamination=0.01,
        random_state=None,
    ):
        self.hidden_layer_sizes = hidden_layer_sizes
        self.activation = activation
        self.alpha = alpha
        self.max_iter = max_iter
        self.contamination = contamination
        self.random_state = random_state

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.rede_ = MLPRegressor(
            hidden_layer_sizes=self.hidden_layer_sizes,
            activation=self.activation,
            alpha=self.alpha,
            max_iter=self.max_iter,
            early_stopping=True,
            random_state=self.random_state,
        ).fit(X, X)
        erro = self._erro(X)
        self.offset_ = -np.quantile(erro, 1 - self.contamination)
        return self

    def _erro(self, X):
        X = np.asarray(X, dtype=float)
        return ((self.rede_.predict(X) - X) ** 2).mean(axis=1)

    def score_samples(self, X):
        return -self._erro(X)

    def decision_function(self, X):
        return self.score_samples(X) - self.offset_

    def predict(self, X):
        return np.where(self.decision_function(X) < 0, -1, 1)


# ---------------------------------------------------------------------------------------------
# Validação por cenário
# ---------------------------------------------------------------------------------------------


class NormaisPorCenario:
    """Deixe um cenário de fora, treinando só com o normal.

    Em cada dobra, um cenário fica de fora: o treino são as janelas **normais** (`y == 0`)
    dos outros cenários, e o teste são **todas** as janelas do cenário deixado de fora. Precisa
    de `y` (o rótulo de ataque) e de `groups` (o cenário de cada janela).
    """

    def split(self, X, y=None, groups=None):
        if y is None or groups is None:
            raise ValueError("NormaisPorCenario precisa de y (ataque) e groups (cenário).")
        y = np.asarray(y)
        groups = np.asarray(groups)
        for cenario in pd.unique(groups):
            fora = groups == cenario
            yield np.flatnonzero(~fora & (y == 0)), np.flatnonzero(fora)

    def get_n_splits(self, X=None, y=None, groups=None):
        if groups is None:
            raise ValueError("NormaisPorCenario precisa de groups (cenário).")
        return len(pd.unique(np.asarray(groups)))


def score_anomalia(detector, X) -> np.ndarray:
    """Score de anomalia: maior = mais suspeito (o oposto de `score_samples`)."""
    return -np.asarray(detector.score_samples(X), dtype=float)


def _marcadas(detector, X) -> np.ndarray:
    return (np.asarray(detector.predict(X)) == -1).astype(int)


def metricas_detector() -> dict:
    """Scorers para `GridSearchCV`/`cross_validate`: o rótulo `y` só entra aqui."""
    return {
        "average_precision": lambda est, X, y: average_precision_score(y, score_anomalia(est, X)),
        "roc_auc": lambda est, X, y: roc_auc_score(y, score_anomalia(est, X)),
        "f1": lambda est, X, y: f1_score(y, _marcadas(est, X), zero_division=0),
        "precisao": lambda est, X, y: precision_score(y, _marcadas(est, X), zero_division=0),
        "revocacao": lambda est, X, y: recall_score(y, _marcadas(est, X), zero_division=0),
        "marcadas": lambda est, X, y: _marcadas(est, X).mean(),
    }


# ---------------------------------------------------------------------------------------------
# Tempo até o primeiro alarme
# ---------------------------------------------------------------------------------------------


def tempo_ate_primeiro_alarme(
    janelas: pd.DataFrame, alarme: np.ndarray, fases: pd.DataFrame
) -> pd.DataFrame:
    """Atraso, em minutos, entre o início de cada fase e a primeira janela em alarme nela.

    - `janelas`: uma linha por janela, com `cenario` e `minuto` (epoch em minutos);
    - `alarme`: booleano por janela (score acima do limiar);
    - `fases`: `cenario`, `fase`, `inicio` e `fim` (epoch em segundos).

    A fase conta as janelas de qualquer host cujo minuto cai em [inicio // 60, fim // 60].
    Devolve uma linha por fase, com `atraso_min` vazio quando nenhuma janela da fase disparou.
    """
    marcadas = janelas.loc[np.asarray(alarme, dtype=bool), ["cenario", "minuto"]]
    marcadas = marcadas.assign(cenario=marcadas["cenario"].astype(str))
    linhas = []
    for fase in fases.itertuples(index=False):
        inicio, fim = int(fase.inicio) // 60, int(fase.fim) // 60
        minutos = marcadas.loc[
            marcadas["cenario"].eq(str(fase.cenario)) & marcadas["minuto"].between(inicio, fim),
            "minuto",
        ]
        primeiro = minutos.min() if len(minutos) else np.nan
        linhas.append(
            {
                "cenario": fase.cenario,
                "fase": fase.fase,
                "duracao_min": fim - inicio + 1,
                "atraso_min": primeiro - inicio if len(minutos) else np.nan,
                "janelas_em_alarme": len(minutos),
            }
        )
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------------------------
# Arquivo do modelo: da janela crua ao alarme, com o limiar
# ---------------------------------------------------------------------------------------------


class DetectorComLimiar(OutlierMixin, BaseEstimator):
    """Um detector que guarda junto o limiar do alarme.

    O limiar é o `percentil` do score de anomalia nas janelas normais do treino. `fit` treina
    uma cópia de `detector` e calcula o limiar nas mesmas janelas; `ja_ajustado` envolve um
    detector já treinado com um limiar já calculado. Segue a convenção do scikit-learn:
    `score_samples` (maior = mais normal), `decision_function` (negativo = anomalia, o score
    passou do limiar) e `predict` (-1 = anomalia, 1 = normal).
    """

    def __init__(self, detector, percentil: float = 99, nome: str | None = None):
        self.detector = detector
        self.percentil = percentil
        self.nome = nome

    def fit(self, X, y=None):
        X = np.asarray(X)
        self.detector_ = clone(self.detector).fit(X)
        self.limiar_ = float(np.percentile(score_anomalia(self.detector_, X), self.percentil))
        return self

    @classmethod
    def ja_ajustado(
        cls, detector, limiar: float, percentil: float = 99, nome: str | None = None
    ) -> DetectorComLimiar:
        envoltorio = cls(detector, percentil, nome)
        envoltorio.detector_ = detector
        envoltorio.limiar_ = float(limiar)
        return envoltorio

    def score_samples(self, X) -> np.ndarray:
        return np.asarray(self.detector_.score_samples(como_no_treino(self.detector_, X)))

    def decision_function(self, X) -> np.ndarray:
        return self.score_samples(X) + self.limiar_

    def predict(self, X) -> np.ndarray:
        return np.where(self.decision_function(X) < 0, -1, 1)


def montar_artefato(
    detector,
    atributos: list[str],
    preprocessador,
    escalas: dict,
    limiar: float,
    percentil: float = 99,
    nome: str | None = None,
) -> Pipeline:
    """O arquivo `models/anomalia_janelas.joblib`: da janela crua ao score e ao alarme.

    Junta, já ajustados, tudo o que uma janela nova precisa (`pipeline_de_janela`): as escalas
    ordinais, o pré-processador do notebook 03, os atributos e, no passo `detector`, o
    vencedor com o limiar (`DetectorComLimiar`).

    Recebe janelas no formato de `janelas_1min_host.parquet`: `score_anomalia(artefato, X)`
    dá o score (maior = mais suspeito), `predict` dá -1 para alarme e `artefato[-1].limiar_`
    é o limiar.
    """
    final = ("detector", DetectorComLimiar.ja_ajustado(detector, limiar, percentil, nome))
    return pipeline_de_janela(preprocessador, escalas, atributos, final)
