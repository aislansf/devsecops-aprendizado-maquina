import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.formatacao import br, br_cientifico, br_pct, exibir_br, formatar_eixos_br  # noqa: E402


def test_br():
    assert br(2655821) == "2.655.821"
    assert br(1234.5, 1) == "1.234,5"
    assert br(0.333, 2) == "0,33"
    assert br(-0.08, 2) == "-0,08"
    assert br(12.0) == "12"
    assert br(np.int64(381458)) == "381.458"
    assert br(None) == ""
    assert br(np.nan) == ""
    assert br(pd.NA) == ""


def test_br_pct_e_cientifico():
    assert br_pct(0.336) == "33,6%"
    assert br_pct(0.0225, 2) == "2,25%"
    assert br_cientifico(2.98e-69) == "2,98e-69"


def test_formatar_eixos_br():
    fig, ax = plt.subplots()
    ax.plot([0, 1_500_000], [0, 0.25])
    formatar_eixos_br(fig)
    fig.canvas.draw()
    rotulos_x = [t.get_text() for t in ax.get_xticklabels()]
    rotulos_y = [t.get_text() for t in ax.get_yticklabels()]
    assert "1.000.000" in rotulos_x
    assert any("," in r for r in rotulos_y)
    plt.close(fig)


def test_exibir_br():
    df = pd.DataFrame({"tempo": [1642204801], "alertas": [2655821], "pct": [33.6]})
    html = exibir_br(df, casas=1, sem_milhar=["tempo"]).to_html()
    assert "1642204801" in html
    assert "2.655.821" in html
    assert "33,6" in html
