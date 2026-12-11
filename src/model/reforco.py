"""Aprendizado por reforço no SOC: observar, investigar ou isolar um host (tarefa 6).

O enunciado (seção 4) sugere o ambiente; este módulo o implementa sobre as janelas de 1 minuto
por host:

- **episódio**: um cenário inteiro, em ordem cronológica. Cada passo é uma janela (host, minuto)
  com alertas, e o agente decide o que fazer com aquele host;
- **estado**: a faixa de P(ataque) do classificador da tarefa 2, a faixa do nível do Wazuh, o
  grupo do host e o resultado da última investigação do host (a fase real fica oculta);
- **ações**: observar, investigar (custo de analista; revela se a janela era ataque) e isolar
  (o host sai da rede até o fim do episódio). Enquanto vale o resultado de uma investigação do
  host (`VALIDADE_INVESTIGACAO` minutos), investigar de novo não é uma ação disponível;
- **recompensa**: +10 ao isolar numa janela de ataque antes da escalada de privilégio; −1 por
  investigação; −5 ao isolar numa janela normal; −20 se a escalada ou a exfiltração se completar;
- **transição**: avança para a próxima janela; as janelas de um host isolado deixam de aparecer.

**Ataque**, aqui, é o rótulo preciso `ataque_evento` (a janela tem um evento de ataque rotulado),
e não a `fase`: a `fase` marca como ataque tudo o que caiu no intervalo da fase, inclusive o
ruído de hosts que o atacante nunca tocou, e daria +10 por isolar um servidor de e-mail inocente.

Uma fase crítica (escalada ou exfiltração) **se completa** se alguma janela de evento dela no
seu último minuto chega a aparecer, isto é, se os hosts que a carregam não foram isolados antes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.base import clone
from sklearn.model_selection import LeaveOneGroupOut

from src.model.classificacao import probabilidades

OBSERVAR, INVESTIGAR, ISOLAR = 0, 1, 2
ACOES = ("observar", "investigar", "isolar")

RECOMPENSAS = {
    "isolar_ataque": 10.0,
    "investigar": -1.0,
    "isolar_normal": -5.0,
    "fase_critica": -20.0,
}
FASE_ESCALADA = "escalada_privilegio"
FASES_CRITICAS = ("escalada_privilegio", "exfiltracao_dns")

# Estado: faixa de P(ataque) × faixa do nível do Wazuh × grupo do host × última investigação
LIMIARES_P = (0.25, 0.5, 0.76, 0.9)
FAIXAS_P = ("< 0,25", "0,25 a 0,5", "0,5 a 0,76", "0,76 a 0,9", "≥ 0,9")
FAIXAS_NIVEL = ("até 5 ou ausente", "6 a 9", "10 ou mais")
GRUPOS_HOST = {
    "intranet_server": "servidor web",
    "inet_firewall": "perímetro",
    "inet_dns": "perímetro",
    "vpn": "perímetro",
    "internal_share": "compartilhamento",
    "cloud_share": "compartilhamento",
}
GRUPOS = ("servidor web", "perímetro", "compartilhamento", "outros")
INVESTIGACAO = ("sem investigação recente", "investigado: ataque", "investigado: normal")
VALIDADE_INVESTIGACAO = 30  # minutos em que o resultado de uma investigação vale para o host

N_ESTADOS = len(FAIXAS_P) * len(FAIXAS_NIVEL) * len(GRUPOS) * len(INVESTIGACAO)
N_ACOES = len(ACOES)

COLUNAS_JANELAS = ["cenario", "host", "minuto", "tipo_host", "nivel_wazuh_max", "fase"]


# ---------------------------------------------------------------------------------------------
# Episódios
# ---------------------------------------------------------------------------------------------


@dataclass
class Episodio:
    """Um cenário em ordem cronológica, com tudo o que o ambiente precisa, em vetores."""

    cenario: str
    hosts: list[str]
    host: np.ndarray  # código do host de cada janela (índice em `hosts`)
    minuto: np.ndarray
    estado_base: np.ndarray  # parte do estado que não depende das ações
    evento: np.ndarray  # a janela tem evento de ataque rotulado
    fase: np.ndarray
    p_ataque: np.ndarray
    nivel: np.ndarray  # nível máximo do Wazuh (NaN quando ausente)
    inicio_escalada: int | None  # minuto da primeira janela de evento da escalada
    criticas: dict[str, int] = field(default_factory=dict)  # fase crítica -> último minuto
    critica_final: np.ndarray | None = None  # fase crítica cujo último minuto é esta janela

    def __len__(self) -> int:
        return len(self.minuto)


def faixa_p(p_ataque) -> np.ndarray:
    return np.digitize(np.asarray(p_ataque, dtype=float), LIMIARES_P)


def faixa_nivel(nivel) -> np.ndarray:
    nivel = np.nan_to_num(np.asarray(nivel, dtype=float), nan=0.0)
    return np.select([nivel >= 10, nivel >= 6], [2, 1], default=0)


def grupo_host(tipo_host) -> np.ndarray:
    nomes = pd.Series(np.asarray(tipo_host, dtype=str)).map(GRUPOS_HOST).fillna("outros")
    return nomes.map({g: i for i, g in enumerate(GRUPOS)}).to_numpy()


def codificar_estado(faixa, nivel, grupo, investigacao):
    """Índice do estado (0 a N_ESTADOS − 1) a partir das quatro componentes."""
    base = (np.asarray(faixa) * len(FAIXAS_NIVEL) + nivel) * len(GRUPOS) + grupo
    return base * len(INVESTIGACAO) + investigacao


def decodificar_estado(estado: int) -> tuple[int, int, int, int]:
    """As quatro componentes (faixa de P, nível, grupo, investigação) de um índice de estado."""
    estado, investigacao = divmod(int(estado), len(INVESTIGACAO))
    estado, grupo = divmod(estado, len(GRUPOS))
    faixa, nivel = divmod(estado, len(FAIXAS_NIVEL))
    return faixa, nivel, grupo, investigacao


def montar_episodios(janelas: pd.DataFrame, p_ataque) -> dict[str, Episodio]:
    """Um `Episodio` por cenário, a partir das janelas em unidades de negócio.

    `janelas` precisa das colunas de `COLUNAS_JANELAS` e de `ataque_evento`; `p_ataque` é a
    P(ataque) de cada linha, na mesma ordem.
    """
    faltam = [c for c in [*COLUNAS_JANELAS, "ataque_evento"] if c not in janelas.columns]
    if faltam:
        raise ValueError(f"Faltam colunas nas janelas: {faltam}")
    tabela = janelas[[*COLUNAS_JANELAS, "ataque_evento"]].copy()
    for coluna in ["cenario", "host", "tipo_host", "fase"]:
        tabela[coluna] = tabela[coluna].astype(str)
    tabela["p_ataque"] = np.asarray(p_ataque, dtype=float)
    tabela["nivel"] = pd.to_numeric(tabela["nivel_wazuh_max"], errors="coerce").astype(float)
    # parte do estado que não depende das ações (a componente da investigação vale 0)
    tabela["estado_base"] = codificar_estado(
        faixa_p(tabela["p_ataque"]),
        faixa_nivel(tabela["nivel"]),
        grupo_host(tabela["tipo_host"]),
        0,
    ) // len(INVESTIGACAO)

    episodios = {}
    for cenario, ep in tabela.groupby("cenario", sort=True):
        ep = ep.sort_values(["minuto", "host"], kind="stable")
        hosts = sorted(ep["host"].unique())
        evento = ep["ataque_evento"].to_numpy().astype(bool)
        fase = ep["fase"].to_numpy()
        minuto = ep["minuto"].to_numpy().astype(np.int64)

        escalada = minuto[evento & (fase == FASE_ESCALADA)]
        criticas = {}
        critica_final = np.full(len(ep), "", dtype=object)
        for nome in FASES_CRITICAS:
            da_fase = evento & (fase == nome)
            if da_fase.any():
                ultimo = int(minuto[da_fase].max())
                criticas[nome] = ultimo
                critica_final[da_fase & (minuto == ultimo)] = nome

        episodios[cenario] = Episodio(
            cenario=cenario,
            hosts=hosts,
            host=ep["host"].map({h: i for i, h in enumerate(hosts)}).to_numpy(),
            minuto=minuto,
            estado_base=ep["estado_base"].to_numpy(),
            evento=evento,
            fase=fase,
            p_ataque=ep["p_ataque"].to_numpy(),
            nivel=ep["nivel"].to_numpy(),
            inicio_escalada=int(escalada.min()) if len(escalada) else None,
            criticas=criticas,
            critica_final=critica_final,
        )
    return episodios


def recompensa_isolar(ep: Episodio, k: int, recompensas: dict = RECOMPENSAS) -> float:
    """Recompensa imediata de isolar o host da janela `k`."""
    if not ep.evento[k]:
        return recompensas["isolar_normal"]
    if ep.inicio_escalada is None or ep.minuto[k] < ep.inicio_escalada:
        return recompensas["isolar_ataque"]
    return 0.0  # ataque, mas depois de a escalada começar: tarde demais para o bônus


def componente_investigacao(minuto: int, minuto_investigado: int, resultado: bool) -> int:
    if minuto - minuto_investigado > VALIDADE_INVESTIGACAO:
        return 0
    return 1 if resultado else 2


def pode_investigar(estado: int) -> bool:
    """Investigar só vale se não há investigação recente do host (componente 0 do estado)."""
    return estado % len(INVESTIGACAO) == 0


# Ações disponíveis em cada estado (linhas: estados; colunas: ações)
ACOES_VALIDAS = np.ones((N_ESTADOS, N_ACOES), dtype=bool)
ACOES_VALIDAS[[s for s in range(N_ESTADOS) if not pode_investigar(s)], INVESTIGAR] = False


# ---------------------------------------------------------------------------------------------
# Ambiente
# ---------------------------------------------------------------------------------------------

_NUNCA = -(10**12)


class AmbienteSOC:
    """Um episódio (cenário) do SOC, com a interface `reset` / `step` dos ambientes de reforço.

    `step(acao)` aplica a ação ao host da janela atual e devolve
    `(estado, recompensa, fim, info)`. O `info` traz a janela que vem a seguir.
    """

    def __init__(self, episodio: Episodio, recompensas: dict | None = None):
        self.ep = episodio
        self.recompensas = dict(RECOMPENSAS if recompensas is None else recompensas)
        self.reset()

    # -- estado ----------------------------------------------------------------------------

    @property
    def fim(self) -> bool:
        return self.k >= len(self.ep)

    @property
    def estado(self) -> int:
        if self.fim:
            return -1
        k = self.k
        h = self.ep.host[k]
        inv = componente_investigacao(
            self.ep.minuto[k], self.inv_minuto[h], bool(self.inv_resultado[h])
        )
        return int(self.ep.estado_base[k]) * len(INVESTIGACAO) + inv

    # -- dinâmica --------------------------------------------------------------------------

    def reset(self) -> int:
        n_hosts = len(self.ep.hosts)
        self.isolado = np.zeros(n_hosts, dtype=bool)
        self.inv_minuto = np.full(n_hosts, _NUNCA, dtype=np.int64)
        self.inv_resultado = np.zeros(n_hosts, dtype=bool)
        self.completou = dict.fromkeys(self.ep.criticas, False)
        self.pendentes = sorted((m, f) for f, m in self.ep.criticas.items())
        self.retorno = 0.0
        self.partes = dict.fromkeys(self.recompensas, 0.0)
        self.isolamentos: list[dict] = []
        self.investigacoes = 0
        self.suprimidas: list[int] = []  # janelas de evento que deixaram de aparecer
        self.passos = 0
        self.k = -1
        self._avancar()
        return self.estado

    def _apresentar(self, k: int) -> None:
        if self.ep.critica_final[k]:
            self.completou[self.ep.critica_final[k]] = True

    def _avancar(self) -> float:
        """Vai para a próxima janela de um host não isolado e cobra as fases que se completaram."""
        k = self.k + 1
        n = len(self.ep)
        while k < n and self.isolado[self.ep.host[k]]:
            if self.ep.evento[k]:
                self.suprimidas.append(k)
            k += 1
        self.k = k
        if k < n:
            self._apresentar(k)
        recompensa = 0.0
        while self.pendentes and (k >= n or self.pendentes[0][0] < self.ep.minuto[k]):
            _, nome = self.pendentes.pop(0)
            if self.completou[nome]:
                recompensa += self.recompensas["fase_critica"]
                self.partes["fase_critica"] += self.recompensas["fase_critica"]
        return recompensa

    def step(self, acao: int):
        if self.fim:
            raise RuntimeError("O episódio já terminou; chame reset().")
        k = self.k
        h = self.ep.host[k]
        recompensa = 0.0
        if acao == INVESTIGAR:
            if not pode_investigar(self.estado):
                raise ValueError("Investigação recente deste host: investigar não está disponível.")
            recompensa += self.recompensas["investigar"]
            self.partes["investigar"] += self.recompensas["investigar"]
            self.inv_minuto[h] = self.ep.minuto[k]
            self.inv_resultado[h] = self.ep.evento[k]
            self.investigacoes += 1
        elif acao == ISOLAR:
            r = recompensa_isolar(self.ep, k, self.recompensas)
            parte = "isolar_normal" if not self.ep.evento[k] else "isolar_ataque"
            recompensa += r
            self.partes[parte] += r
            self.isolado[h] = True
            self.isolamentos.append(
                {
                    "host": self.ep.hosts[h],
                    "minuto": int(self.ep.minuto[k]),
                    "janela": k,
                    "evento": bool(self.ep.evento[k]),
                }
            )
        elif acao != OBSERVAR:
            raise ValueError(f"Ação desconhecida: {acao}")
        recompensa += self._avancar()
        self.retorno += recompensa
        self.passos += 1
        return self.estado, recompensa, self.fim, {"janela": self.k}

    # -- resumo ----------------------------------------------------------------------------

    def resumo(self) -> dict:
        """Métricas do episódio, para comparar políticas."""
        ep = self.ep
        # desnecessário: isolou numa janela normal, a que custa −5 ("parar a empresa à toa")
        desnecessarios = sum(not iso["evento"] for iso in self.isolamentos)
        fim = int(ep.minuto.max()) if len(ep) else 0
        horas_isolado = sum(fim - iso["minuto"] for iso in self.isolamentos) / 60
        contidas = set()
        for k in self.suprimidas:
            if ep.inicio_escalada is None or ep.minuto[k] < ep.inicio_escalada:
                contidas.add(str(ep.fase[k]))
        fases_ataque = {str(f) for f in ep.fase[ep.evento]}
        return {
            "cenario": ep.cenario,
            "retorno": self.retorno,
            **{f"recompensa: {nome}": valor for nome, valor in self.partes.items()},
            "investigações": self.investigacoes,
            "isolamentos": len(self.isolamentos),
            "isolamentos desnecessários": desnecessarios,
            "horas de host isolado": horas_isolado,
            "fases contidas antes da escalada": len(contidas),
            "fases de ataque": len(fases_ataque),
            "escalada completou": bool(self.completou.get(FASE_ESCALADA, False)),
            "exfiltração completou": bool(self.completou.get("exfiltracao_dns", False)),
        }


# ---------------------------------------------------------------------------------------------
# Políticas
# ---------------------------------------------------------------------------------------------


def _br(valor: float) -> str:
    return f"{valor:g}".replace(".", ",")


class Politica:
    """Escolhe uma ação a partir do estado e da janela atual (`ep`, `k`)."""

    nome = "política"

    def acao(self, estado: int, ep: Episodio, k: int) -> int:  # pragma: no cover - interface
        raise NotImplementedError


class PoliticaFixa(Politica):
    """Sempre a mesma ação (com `OBSERVAR`, é o SOC que nunca age)."""

    def __init__(self, acao: int = OBSERVAR, nome: str = "nunca agir"):
        self.fixa, self.nome = acao, nome

    def acao(self, estado, ep, k):
        return self.fixa


class PoliticaRegra(Politica):
    """Regra fixa do enunciado: isolar quando o nível do Wazuh chegar ao limiar."""

    def __init__(self, limiar: float):
        self.limiar = limiar
        self.nome = f"regra: nível do Wazuh ≥ {_br(limiar)}"

    def acao(self, estado, ep, k):
        nivel = ep.nivel[k]
        return ISOLAR if not np.isnan(nivel) and nivel >= self.limiar else OBSERVAR


class PoliticaClassificador(Politica):
    """O classificador da tarefa 2 virado política: isolar quando P(ataque) chegar ao limiar."""

    def __init__(self, limiar: float):
        self.limiar = limiar
        self.nome = f"classificador: P(ataque) ≥ {_br(limiar)}"

    def acao(self, estado, ep, k):
        return ISOLAR if ep.p_ataque[k] >= self.limiar else OBSERVAR


class PoliticaOraculo(Politica):
    """Referência que conhece os rótulos: isola o host na sua primeira janela de evento."""

    nome = "oráculo (conhece os rótulos)"

    def acao(self, estado, ep, k):
        return ISOLAR if ep.evento[k] else OBSERVAR


def _gulosa(Q: np.ndarray) -> np.ndarray:
    """Ação gulosa de cada estado, só entre as ações disponíveis; empates ficam na primeira."""
    return np.where(ACOES_VALIDAS, Q, -np.inf).argmax(axis=1)


class PoliticaQ(Politica):
    """Política gulosa de uma tabela Q; empates (e estados nunca vistos) ficam em observar."""

    def __init__(self, Q: np.ndarray, nome: str = "Q-learning"):
        self.Q, self.nome = np.asarray(Q, dtype=float), nome
        self.gulosa = _gulosa(self.Q)

    def acao(self, estado, ep, k):
        return int(self.gulosa[estado])

    def tabela(self) -> np.ndarray:
        """Ação gulosa de cada estado (−1 nos estados nunca vistos, com Q todo zero)."""
        return np.where(np.abs(self.Q).sum(axis=1) == 0, -1, self.gulosa)


def avaliar(ep: Episodio, politica: Politica, recompensas: dict | None = None) -> dict:
    """Roda a política no episódio inteiro e devolve o resumo do ambiente."""
    ambiente = AmbienteSOC(ep, recompensas)
    estado = ambiente.estado
    while not ambiente.fim:
        estado, _, _, _ = ambiente.step(politica.acao(estado, ep, ambiente.k))
    return {"politica": politica.nome, **ambiente.resumo()}


def avaliar_varias(episodios, politicas, recompensas=None) -> pd.DataFrame:
    """Uma linha por política e episódio."""
    return pd.DataFrame([avaliar(ep, pol, recompensas) for pol in politicas for ep in episodios])


def escolher_limiar(episodios, construtor, valores, recompensas=None) -> tuple[float, pd.Series]:
    """O valor de limiar com maior retorno médio nos episódios (para as regras de base)."""
    medias = pd.Series(
        {
            v: np.mean([avaliar(ep, construtor(v), recompensas)["retorno"] for ep in episodios])
            for v in valores
        },
        name="retorno médio",
    )
    return float(medias.idxmax()), medias


# ---------------------------------------------------------------------------------------------
# Agente: Q-learning tabular
# ---------------------------------------------------------------------------------------------


def treinar_q(
    episodios,
    gamma: float = 0.99,
    epocas: int = 20,
    prob_investigar: float = 0.2,
    expoente_alfa: float = 0.6,
    recompensas: dict | None = None,
    semente: int = 0,
) -> np.ndarray:
    """Q-learning tabular sobre os episódios de treino; devolve a tabela Q (estados × ações).

    O valor é **por host**: o estado seguinte de uma janela é a próxima janela do mesmo host, e
    isolar encerra o host (estado terminal, valor 0). Os hosts não se influenciam no ambiente,
    então o retorno do episódio é a soma dos retornos dos hosts; o −20 de uma fase crítica vai
    para o host cuja janela final da fase apareceu.

    A exploração não isola de verdade: isolar cedo por acaso tiraria o host do episódio e o
    agente nunca veria o ataque. Como isolar é terminal, a recompensa dessa ação é conhecida em
    toda janela visitada, e o Q de isolar é atualizado ali mesmo, sem executar a ação. A política
    de comportamento só observa ou investiga (com probabilidade `prob_investigar`); o Q-learning,
    por ser *off-policy*, aprende assim o valor da política gulosa.

    A taxa de aprendizado de cada par (estado, ação) é 1 / n^`expoente_alfa`, com n o número de
    atualizações do par. O máximo do alvo só considera as ações disponíveis no estado seguinte.
    """
    recompensas = dict(RECOMPENSAS if recompensas is None else recompensas)
    rng = np.random.default_rng(semente)
    Q = np.zeros((N_ESTADOS, N_ACOES))
    contagem = np.zeros((N_ESTADOS, N_ACOES))
    indisponivel = np.where(ACOES_VALIDAS, 0.0, -np.inf)
    r_inv, r_critica = recompensas["investigar"], recompensas["fase_critica"]
    n_inv = len(INVESTIGACAO)

    def atualizar(s, a, alvo):
        contagem[s, a] += 1
        Q[s, a] += (alvo - Q[s, a]) / contagem[s, a] ** expoente_alfa

    episodios = list(episodios)
    for _ in range(epocas):
        for i in rng.permutation(len(episodios)):
            ep = episodios[i]
            n_hosts = len(ep.hosts)
            inv_minuto = np.full(n_hosts, _NUNCA, dtype=np.int64)
            inv_resultado = np.zeros(n_hosts, dtype=bool)
            pendente = [None] * n_hosts  # (estado, ação, recompensa) à espera do estado seguinte
            investiga = rng.random(len(ep)) < prob_investigar
            for k in range(len(ep)):
                h = ep.host[k]
                inv = componente_investigacao(ep.minuto[k], inv_minuto[h], inv_resultado[h])
                s = int(ep.estado_base[k]) * n_inv + inv
                anterior = pendente[h]
                if anterior is not None:
                    s0, a0, r0 = anterior
                    if ep.critica_final[k]:
                        r0 += r_critica
                    atualizar(s0, a0, r0 + gamma * (Q[s] + indisponivel[s]).max())
                atualizar(s, ISOLAR, recompensa_isolar(ep, k, recompensas))
                if investiga[k] and inv == 0:
                    pendente[h] = (s, INVESTIGAR, r_inv)
                    inv_minuto[h], inv_resultado[h] = ep.minuto[k], ep.evento[k]
                else:
                    pendente[h] = (s, OBSERVAR, 0.0)
            for anterior in pendente:  # fim do episódio: estado terminal
                if anterior is not None:
                    atualizar(anterior[0], anterior[1], anterior[2])
    return Q


def validar_gamma(episodios: dict, gammas, n_jobs: int = -1, **kwargs) -> pd.DataFrame:
    """Deixe um cenário de fora: treina com os outros e avalia o retorno no que ficou de fora."""
    nomes = sorted(episodios)

    def um(gamma, fora):
        treino = [episodios[c] for c in nomes if c != fora]
        Q = treinar_q(treino, gamma=gamma, **kwargs)
        return {
            "gamma": gamma,
            "cenario": fora,
            "retorno": avaliar(episodios[fora], PoliticaQ(Q))["retorno"],
        }

    linhas = Parallel(n_jobs=n_jobs)(delayed(um)(g, c) for g in gammas for c in nomes)
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------------------------
# P(ataque) fora da amostra para os cenários de treino
# ---------------------------------------------------------------------------------------------


def p_ataque_fora_da_amostra(
    modelo, X, fase, grupos, classe_normal="falso_positivo", n_jobs: int = -1
) -> np.ndarray:
    """P(ataque) de cada janela de treino dada por um modelo que não viu o seu cenário.

    O classificador gravado já viu os cenários de treino, e as notas dele ali são confiantes
    demais. Para o agente aprender com estados parecidos com os de uma rede nova, cada cenário
    recebe as notas de um modelo retreinado sem ele ("deixe um cenário de fora").
    """
    X = pd.DataFrame(X).reset_index(drop=True)
    fase = np.asarray(fase)
    grupos = np.asarray(grupos)

    def um(dentro, fora):
        ajustado = clone(modelo).fit(X.iloc[dentro], fase[dentro])
        proba = probabilidades(ajustado, X.iloc[fora])
        return fora, 1 - proba[:, list(ajustado.classes_).index(classe_normal)]

    p = np.empty(len(X))
    divisoes = LeaveOneGroupOut().split(X, fase, grupos)
    for fora, valores in Parallel(n_jobs=n_jobs)(delayed(um)(d, f) for d, f in divisoes):
        p[fora] = valores
    return p
