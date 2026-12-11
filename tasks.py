"""Tarefas do projeto executadas com o invoke.

Liste as tarefas disponíveis com `uv run invoke --list`.
"""

import re
import sys
import time
from pathlib import Path

from invoke import Exit, task

PASTA_NOTEBOOKS = Path("notebooks")
PASTA_EXECUTADOS = Path("reports/notebooks")
BASE_BRUTA = Path("data/raw/alertas.csv")
LINHA_RAPIDO = re.compile(r"^RAPIDO = (True|False)\b", re.MULTILINE)
COR_ANSI = re.compile(r"\x1b\[[0-9;]*m")


NUMERO_DO_NOTEBOOK = re.compile(r"\d\d(-\d+)?")


def ordem_dos_notebooks() -> list[Path]:
    """Notebooks de 00 a 06 na ordem do CRISP-DM: a ordem dos nomes (04-1 a 04-5 antes de 05)."""
    return sorted(PASTA_NOTEBOOKS.glob("[0-9][0-9]-*.ipynb"))


def _escolher(notebooks: list[Path], desde: str, ate: str) -> list[Path]:
    """Recorta a sequência do primeiro notebook que começa com `desde` até o último que começa
    com `ate` (`--ate 04` inclui o 04-5)."""
    nomes = [n.name for n in notebooks]

    def achados(prefixo: str) -> list[int]:
        posicoes = [i for i, nome in enumerate(nomes) if nome.startswith(prefixo)]
        if not posicoes:
            raise Exit(f"Nenhum notebook começa com '{prefixo}'. Opções: {', '.join(nomes)}")
        return posicoes

    primeiro = achados(desde)[0] if desde else 0
    ultimo = achados(ate)[-1] if ate else len(nomes) - 1
    if primeiro > ultimo:
        raise Exit(f"'{desde}' vem depois de '{ate}' na sequência.")
    return notebooks[primeiro : ultimo + 1]


@task
def lab(c):
    """Abre o JupyterLab."""
    c.run("jupyter lab")


@task(
    help={
        "rapido": "Roda no modo rápido (RAPIDO = True): confere que tudo funciona em poucos "
        "minutos, sem gravar modelos nem figuras. Sem a opção, roda a execução completa.",
        "desde": "Começa no notebook cujo nome começa com este prefixo (ex.: 04-1).",
        "ate": "Para no notebook cujo nome começa com este prefixo (ex.: 03).",
    }
)
def notebooks(c, rapido=False, desde="", ate=""):
    """Executa os notebooks de 00 a 06 na sequência do CRISP-DM.

    Cada notebook roda com a pasta `notebooks/` como diretório de trabalho e a variável RAPIDO
    trocada só na memória: os arquivos do repositório não mudam. As cópias executadas, com as
    saídas, vão para `reports/notebooks/`. A execução para no primeiro erro. Se a base bruta
    não existir, ela é baixada antes.
    """
    import nbformat
    from nbclient import NotebookClient
    from nbclient.exceptions import CellExecutionError

    if sys.platform == "win32":  # o zmq do kernel não funciona com o laço padrão do Windows
        import asyncio

        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    sequencia = _escolher(ordem_dos_notebooks(), desde, ate)
    if not BASE_BRUTA.exists():
        print(f"[..] {BASE_BRUTA} não existe: baixando a base")
        c.run("python -m src.data.download")

    PASTA_EXECUTADOS.mkdir(parents=True, exist_ok=True)
    modo = "rápido (RAPIDO = True)" if rapido else "completo (RAPIDO = False)"
    print(f"Modo {modo}: {len(sequencia)} notebooks, de {sequencia[0].name} a {sequencia[-1].name}")
    inicio_total = time.time()
    for i, arquivo in enumerate(sequencia, 1):
        nb = nbformat.read(arquivo, as_version=4)
        for celula in nb.cells:
            if celula.cell_type == "code":
                celula.source = LINHA_RAPIDO.sub(f"RAPIDO = {rapido}", celula.source)

        print(f"[{i}/{len(sequencia)}] {arquivo.name} ...", flush=True)
        inicio = time.time()
        cliente = NotebookClient(
            nb,
            timeout=None,
            kernel_name="python3",
            resources={"metadata": {"path": str(PASTA_NOTEBOOKS.resolve())}},
        )
        try:
            cliente.execute()
        except CellExecutionError as erro:
            nbformat.write(nb, PASTA_EXECUTADOS / arquivo.name)
            ultima_linha = COR_ANSI.sub("", str(erro)).strip().splitlines()[-1]
            raise Exit(
                f"[erro] {arquivo.name}: {ultima_linha}\n"
                f"Saídas até o erro em {PASTA_EXECUTADOS / arquivo.name}. Para continuar daqui: "
                f"uv run invoke notebooks --desde {NUMERO_DO_NOTEBOOK.match(arquivo.name).group()}"
                + (" --rapido" if rapido else "")
            ) from erro
        nbformat.write(nb, PASTA_EXECUTADOS / arquivo.name)
        print(f"[ok] {arquivo.name} em {(time.time() - inicio) / 60:.1f} min", flush=True)

    print(
        f"Pronto: {len(sequencia)} notebooks em {(time.time() - inicio_total) / 60:.1f} min; "
        f"cópias executadas em {PASTA_EXECUTADOS.as_posix()}/"
    )


@task
def app(c):
    """Executa a aplicação Streamlit com os quatro modelos (src/deployment/app.py)."""
    c.run("streamlit run src/deployment/app.py")


@task
def app_classificacao(c):
    """Executa só o app de classificação da fase (src/deployment/app_classificacao.py)."""
    c.run("streamlit run src/deployment/app_classificacao.py")


@task
def app_regressao(c):
    """Executa só o app de predição de alertas (src/deployment/app_regressao.py)."""
    c.run("streamlit run src/deployment/app_regressao.py")


@task
def app_agrupamento(c):
    """Executa só o app de agrupamento (src/deployment/app_agrupamento.py)."""
    c.run("streamlit run src/deployment/app_agrupamento.py")


@task
def app_anomalia(c):
    """Executa só o app de detecção de anomalia (src/deployment/app_anomalia.py)."""
    c.run("streamlit run src/deployment/app_anomalia.py")


@task
def docs(c):
    """Serve a documentação localmente em http://127.0.0.1:8000."""
    c.run("mkdocs serve")


@task
def build(c):
    """Gera o site estático da documentação no diretório site/."""
    c.run("mkdocs build")


@task
def lint(c):
    """Verifica o código com o ruff (lint e formatação)."""
    c.run("ruff check src tasks.py")
    c.run("ruff format --check src tasks.py")


@task
def fmt(c):
    """Formata o código e aplica correções automáticas do ruff."""
    c.run("ruff format src tasks.py")
    c.run("ruff check --fix src tasks.py")


@task
def test(c):
    """Executa a suíte de testes com o pytest."""
    c.run("pytest")
