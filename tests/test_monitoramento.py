import numpy as np

from src.deployment.monitoramento import (
    indice_estabilidade,
    indice_estabilidade_categorias,
    situacao_psi,
)


def test_psi_perto_de_zero_para_a_mesma_distribuicao():
    rng = np.random.default_rng(0)
    assert indice_estabilidade(rng.normal(size=5000), rng.normal(size=5000)) < 0.02


def test_psi_alto_quando_a_distribuicao_anda():
    rng = np.random.default_rng(0)
    valor = indice_estabilidade(rng.normal(size=5000), rng.normal(loc=1.5, size=5000))
    assert valor > 0.25
    assert situacao_psi(valor) == "mudança"


def test_psi_com_referencia_constante_e_contagens_com_muito_zero():
    assert indice_estabilidade(np.zeros(100), np.zeros(50)) == 0
    assert indice_estabilidade(np.zeros(100), np.ones(50)) > 0.25
    contagens = np.r_[np.zeros(900), np.arange(1, 101)]
    assert indice_estabilidade(contagens, contagens) == 0


def test_psi_de_categorias_conta_categoria_nova():
    referencia = ["mail"] * 50 + ["vpn"] * 50
    assert indice_estabilidade_categorias(referencia, referencia) == 0
    assert indice_estabilidade_categorias(referencia, ["mail"] * 50 + ["nova"] * 50) > 0.25
    assert situacao_psi(0.05) == "estável"
    assert situacao_psi(0.15) == "atenção"
