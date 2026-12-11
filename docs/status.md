# Status do projeto

Situação em 11/12/2026. Itens marcados estão no repositório; os demais estão pendentes.

???+ abstract "Fase 1: Preparação do ambiente"
    - [x] Criar o repositório no GitHub
    - [x] Instalar as ferramentas do projeto (uv, pre-commit com ruff e nbstripout, invoke, MkDocs)
    - [x] Baixar e traduzir a base (`src/data/download.py`)

???+ abstract "Fase 2: Entendimento de negócio"
    - [x] Elaborar o projeto inicial ([Entendimento de negócio](entendimento-negocio.md))
    - [x] Definir os critérios de sucesso ([Critérios de sucesso](criterios-sucesso.md))

???+ abstract "Fase 3: Entendimento dos dados"
    - [x] Gerar o conjunto de dados (`data/raw/alertas.csv` e `fases.csv`)
    - [x] Produzir o dicionário de dados (notebook 00)
    - [x] Avaliar a qualidade dos dados
    - [x] Realizar a análise exploratória (notebook 01, tarefa 1)
    - [x] Produzir o relatório do entendimento dos dados ([Análise exploratória](analise-exploratoria.md))

???+ abstract "Fase 4: Preparação dos dados"
    - [x] Gerar o tratamento dos alertas (notebook 02)
    - [x] Gerar as janelas de 1 minuto por host, a divisão por cenário e o pré-processador (notebook 03)
    - [x] Gerar os blocos de 10 minutos por host para a predição (`src/data/blocos.py`)
    - [x] Produzir o relatório da preparação ([Preparação dos dados](preparacao.md))

???+ abstract "Fase 5: Modelagem"
    - [x] Tarefa 2: classificação da fase (notebook 04-1)
    - [x] Tarefa 3: predição de alertas (notebook 04-2)
    - [x] Tarefa 4: agrupamento (notebook 04-3)
    - [x] Tarefa 5: detecção de anomalia (notebook 04-4)
    - [x] Tarefa 6: aprendizado por reforço (ambiente do SOC e agente, notebook 04-5)
    - [x] Produzir o relatório com os resultados ([Modelagem](modelagem.md))

???+ abstract "Fase 6: Avaliação"
    - [x] Escrever a avaliação final (notebook 05)
    - [x] Executar o notebook 05 completo, gravando as figuras em `docs/imagens/avaliacao/` e a política de alarme em `models/politica_alarme.json` (limiar 0,76, decisão: iterar)
    - [x] Validar as metas e a capacidade de 50 alarmes falsos por rede por dia com referências públicas e a fila em incidentes (notebook 05, seção 5)
    - [ ] Confirmar as metas e a capacidade com um SOC real ([roteiro](criterios-sucesso.md#roteiro-para-o-soc))
    - [x] Produzir o relatório da avaliação e das próximas etapas ([Avaliação](avaliacao.md))

???+ abstract "Fase 7: Implementação"
    - [x] Desenvolver o classificador em lote e o monitoramento (notebook 06, `src/deployment/`)
    - [x] Desenvolver os apps Streamlit dos quatro modelos vencedores
    - [ ] Agendar a execução automática e o retreinamento
    - [x] Produzir o relatório de implantação e monitoramento ([Implementação](implementacao.md))
