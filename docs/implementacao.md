# Implementação

Um resultado só é útil quando quem decide consegue acessá-lo. Esta página descreve **como a
entrega chega ao usuário**, como ela é mantida em funcionamento e como o projeto é encerrado.
A implantação está no notebook `notebooks/06-implantacao.ipynb` e no código de
`src/deployment/`.

## Plano de implantação

Quem decide é o **analista do SOC** (*Security Operations Center*, centro de operações de
segurança). Ele não precisa de um relatório mensal: precisa saber, a cada poucos minutos, por
onde começar. Por isso a entrega principal é uma **fila**: as janelas de 1 minuto de cada
host que acabaram de fechar, da mais suspeita para a menos, com a fase provável do ataque, a
P(ataque) e um aviso de **alarme** quando a P(ataque) passa do limiar. Os apps Streamlit
completam a entrega para a consulta caso a caso, com os quatro modelos vencedores.

| Entrega | Consumidor | Meio | Frequência |
|:---|:---|:---|:---|
| fila de janelas com fase prevista, confiança, P(ataque) e alarme | analistas do SOC | serviço Python em lote (`src/deployment/classificador.py`), pela linha de comando; grava um CSV | a cada lote de alertas (na simulação do notebook 06, 15 minutos) |
| resumo de monitoramento de cada lote | quem mantém o modelo | método `monitoramento()` do serviço; avisos impressos na linha de comando | a cada lote, revisado por dia |
| apps dos quatro modelos (fase, alertas previstos, grupo, anomalia) | analistas do SOC | Streamlit no navegador (`uv run invoke app`) | sob demanda |

O serviço refaz, com os alertas brutos e **sem rótulos**, o mesmo caminho do treino:

```mermaid
flowchart LR
    A["lote de alertas brutos<br/>formato de data/raw/alertas.csv"] --> B["tratar_alertas<br/>tipo de host, intervalo"]
    B --> C["montar_janelas<br/>1 min por host"]
    C --> E["classificacao_fase.joblib<br/>escalas, pré-processador do treino,<br/>atributos e modelo: fase e P(ataque)"]
    E --> F["limiar de alarme<br/>politica_alarme.json: 0,76"]
    F --> G["fila em CSV<br/>analista do SOC"]
    E -.-> H["monitoramento()<br/>avisos por lote"]
```

Para usar fora do Jupyter, a partir da raiz do repositório:

```bash
uv run python -m src.deployment.classificador entrada.csv saida.csv
```

A entrada é um CSV no formato de `data/raw/alertas.csv`, com as colunas `cenario`, `tempo`,
`ids`, `codigo`, `host`, `nivel_wazuh` e `severidade_suricata` (os rótulos, se vierem, são
descartados). A saída tem uma linha por janela, ordenada pela P(ataque). A opção `--modelos`
aponta para outra pasta de modelos. O serviço só precisa de dois arquivos: o
`classificacao_fase.joblib`, que leva dentro as escalas ordinais, o pré-processador ajustado no
treino, a lista de atributos e o modelo, e o `politica_alarme.json`, com o limiar.

O serviço guarda estado entre os lotes: o último alerta de cada host (para o intervalo entre
alertas não recomeçar a cada lote) e o último minuto já classificado (para contar alertas
atrasados). O lote precisa fechar em minutos inteiros; um minuto dividido entre dois lotes
vira duas janelas.

**Produção = treino.** O notebook 06 entrega o cenário de teste `wilson` ao serviço em lotes
de 15 minutos, como se chegasse ao vivo, e confere (com um `assert`) que o serviço chega às
mesmas janelas e à mesma P(ataque) da base preparada do notebook 03, com diferença menor que
10⁻⁹. O notebook também classifica alguns minutos de alertas digitados de uma rede que não
está na base, com um tipo de alerta que nunca existiu no treino, para mostrar que o serviço
não quebra e registra o aviso.

![Alarmes por hora no cenário wilson, com as fases do ataque ao fundo](imagens/implantacao/alarmes_por_hora.png)

A figura mostra o que o SOC veria no `wilson`: os alarmes por hora e, ao fundo, os intervalos
das fases do ataque (que o serviço não conhece), com o limiar da política, P(ataque) ≥ 0,76.
Os 634.246 alertas do cenário viram 13.801 janelas em 524 lotes de 15 minutos, e 259 delas
entram em alarme. Os alarmes aparecem todos os dias, em blocos de poucas horas no meio do dia,
e não só dentro das fases: 218 dos 259 são alarmes falsos da rotina da rede. Com os rótulos,
o notebook mede recall de 0,109 e precisão de 0,158 no cenário inteiro. Por dia, os alarmes
falsos ficam entre 28 e 49, abaixo da capacidade de 50, mas as janelas de ataque quase não
são avisadas (recall de 0,016 em 06/02 e de 0,204 em 07/02, os dois dias do ataque).

**O que dispara a atualização hoje.** A execução é **manual**: alguém roda o comando acima
com um CSV de alertas, e a fila é gravada no caminho indicado. Ainda faltam:

- **agendamento** ou integração com o coletor de alertas dos IDS, para que cada lote seja
  classificado sozinho;
- um **local de publicação** da fila para os analistas (hoje é um arquivo CSV local);
- uma **decisão de implantar**: o serviço já lê o limiar de 0,76 de
  `models/politica_alarme.json` e cabe na capacidade de alarmes falsos, mas a avaliação
  decidiu **iterar**, porque o recall de ataque fica abaixo da meta (0,845 no teste e 0,109
  no `wilson`). A fila serve como protótipo, não como substituta da triagem atual (ver
  [Avaliação](avaliacao.md)).

### Aplicações Streamlit

Cada modelo vencedor tem um app simples em `src/deployment/`: o título do problema, os
campos que o modelo usa, o botão **Realizar predição** e a saída. Uma caixa opcional preenche
os campos com um caso real dos cenários de teste.

| App | Modelo (`models/`) | Entrada | Saída |
|:---|:---|:---|:---|
| `app_classificacao.py` | `classificacao_fase.joblib` (floresta aleatória) | janela de 1 min por host | fase do ataque e probabilidade de cada fase |
| `app_regressao.py` | `regressao_alertas_10min.joblib` (XGBoost, alvo em log) | bloco de 10 min por host, os 5 anteriores e o horizonte (10 a 120 min) | alertas previstos no horizonte escolhido |
| `app_agrupamento.py` | `agrupamento_janelas.joblib` (K-means, 8 grupos) | janela de 1 min por host | grupo de comportamento |
| `app_anomalia.py` | `anomalia_janelas.joblib` (autoencoder + limiar) | janela de 1 min por host | normal ou anomalia, score ÷ limiar |

Nos apps de janela, o formulário pede a contagem de cada tipo de alerta, o tipo de host, a
hora, as severidades e o intervalo médio. Total de alertas, tipos distintos, entropia e
contagem por IDS são calculados a partir das contagens (`src/deployment/entradas.py`), e a
janela vai crua para o modelo: cada arquivo leva dentro as escalas, o mesmo pré-processador do
treino e a lista de atributos, e o app não lê mais nenhum outro arquivo.

O modelo de regressão prevê só os próximos 10 minutos. Para horizontes maiores, a previsão
de cada bloco vira a entrada do bloco seguinte (`prever_horizonte`). Nos 2 cenários de teste,
esse encadeamento erra menos do que multiplicar a previsão de 10 minutos e do que repetir o
bloco atual:

| Horizonte | MAE encadeado | MAE da previsão de 10 min × k | MAE do ingênuo | Alertas reais (média) |
|---:|---:|---:|---:|---:|
| 10 min | 43 | 43 | 56 | 72 |
| 30 min | 161 | 205 | 263 | 215 |
| 60 min | 350 | 475 | 594 | 429 |
| 120 min | 737 | 1.015 | 1.258 | 858 |

Os quatro rodam juntos, um por página, com `uv run invoke app`. Para rodar só um, use
`uv run invoke app-classificacao`, `app-regressao`, `app-agrupamento` ou `app-anomalia`.
Se faltar um modelo em `models/`, o app indica qual notebook gera o arquivo.

## Monitoramento e manutenção

Um modelo em produção **degrada**: a rede muda, os IDS ganham regras novas, o ataque muda de
jeito. O notebook 06 organiza o monitoramento em três camadas, da mais imediata à mais lenta.

**1. O serviço: cada lote rodou bem?** A cada lote, o serviço registra em `historico_` (e
devolve em `monitoramento()`): alertas, janelas, alarmes, tempo do lote e os avisos do que
fugiu do treino:

- `alertas_atrasados`: alertas de minutos que já tinham sido classificados;
- `contagens_desconhecidas` e `janelas_com_contagem_desconhecida`: tipos de alerta que o
  treino não viu; a contagem deles fica fora do modelo, e o lote segue;
- `tipos_host_desconhecidos`: papéis de máquina novos;
- `severidades_fora_da_escala`: valores fora da escala do treino, que viram 0 e são contados;
- `janelas_fora_da_faixa_do_treino`: fração das janelas com algum atributo fora da faixa vista
  no treino.

![Volume de alertas por lote e tempo de cada lote no cenário wilson](imagens/implantacao/monitoramento_servico.png)

Na simulação do `wilson`, o volume segue o ciclo diário da rede, com um pico de mais de
100 mil alertas num lote durante o ataque. O tempo por lote tem mediana de 87 ms e máximo de
277 ms, sem crescer com o volume, muito menos que os 15 minutos entre lotes. Nenhum alerta
chegou atrasado e nenhuma severidade ficou fora da escala.

**2. Os dados de entrada: a rede ainda se parece com a do treino?** O PSI (*Population
Stability Index*, índice de estabilidade da população, em `src/deployment/monitoramento.py`)
compara a distribuição de cada variável em produção com a do treino: abaixo de 0,10 está
estável; de 0,10 a 0,25 pede atenção; acima de 0,25 a rede mudou. Para o `wilson` contra os
6 cenários de treino (notebook 06, execução de 11/12/2026):

| Variável | PSI | Situação |
|:---|---:|:---|
| `n_alertas` | 0,193 | atenção |
| `tipos_alerta` | 0,352 | mudança |
| `alertas_wazuh` | 0,204 | atenção |
| `alertas_suricata` | 0,126 | atenção |
| `alertas_aminer` | 0,000 | estável |
| `entropia_tipos` | 0,594 | mudança |
| `tipo_host` | 0,584 | mudança |
| P(ataque) do modelo | 0,489 | mudança |

Parte dessa diferença é esperada: o `wilson` traz um ataque inteiro, e o treino é avaliado
pelo próprio modelo que aprendeu com ele (notas mais extremas). Mesmo assim, a tabela mostra
que uma rede nova já começa com a distribuição deslocada, o que reforça escolher o limiar e
acompanhar os alarmes por dia desde o primeiro dia.

**3. O modelo: quando os rótulos chegam.** O desempenho só pode ser medido depois que o SOC
investiga e confirma o que era ataque. O notebook 06 simula essa volta dos rótulos e calcula,
por dia, janelas, janelas de ataque, alarmes, alarmes falsos, recall e precisão.

| O que monitorar | Como | Periodicidade | Ação se desviar |
|:---|:---|:---|:---|
| o lote rodou, e a tempo | `monitoramento()`: lotes e tempo por lote | a cada lote | avisar quem mantém o serviço; os alertas do lote ficam guardados para reprocessar |
| volume de alertas | alertas por lote contra a média da mesma hora | a cada lote | zero alertas: checar o coletor antes de concluir que a rede está calma |
| tipos de alerta e de host novos | `contagens_desconhecidas`, `tipos_host_desconhecidos` | diária | regra nova nos IDS ou máquina nova: registrar; se persistirem, retreinar com eles |
| desvio de distribuição | PSI das variáveis de volume, IDS, tipo de host e P(ataque) | semanal | "atenção": acompanhar; "mudança": rever o limiar e planejar retreino |
| alarmes por dia | alarmes falsos confirmados pelo SOC | diária | acima da capacidade: subir o limiar (notebook 05) |
| desempenho | recall e precisão com os rótulos da investigação | mensal | queda frente ao notebook 05: retreinar |

**Quando algo falha.** O serviço foi escrito para não parar por dado estranho: tipos de alerta
novos, tipos de host novos e severidades fora da escala geram aviso, e o lote é classificado
mesmo assim. Só um lote sem as colunas obrigatórias é recusado (erro com a lista das colunas
que faltam). Pelo plano do notebook 06, quem é acionado é **quem mantém o serviço**, e os
alertas do lote ficam guardados para reprocessar. Hoje, porém, os avisos só são impressos
na linha de comando e guardados na memória do serviço: falta gravar o histórico de
monitoramento em disco e enviar o aviso a alguém automaticamente.

### Retreinamento

O plano do notebook 06 retreina por dois gatilhos: **quando um novo cenário rotulado estiver
disponível**, ou **quando o desempenho cair** (queda de recall ou aumento de alarmes falsos,
com o PSI em "mudança"). Para reproduzir o treino:

1. gerar a base com `uv run python -m src.data.download` (ou um coletor equivalente);
2. rodar os notebooks 02 (tratamento), 03 (janelas, divisão por cenário e pré-processador),
   04-1 (classificação) e 05 (avaliação e política de alarme), na ordem, mantendo a divisão
   por cenário. Os outros modelos dos apps saem dos notebooks 04-2, 04-3 e 04-4;
3. o serviço só troca de modelo quando o notebook 05 aprovar a nova versão; os arquivos
   antigos de `models/` ficam guardados para voltar atrás.

Não há retreino automático nem agendado. Como `models/` e `data/` estão no `.gitignore`, o
versionamento dos modelos depende de guardar uma cópia dos arquivos antigos à mão.

## Relatório final

O relatório que consolida todas as fases é **esta documentação MkDocs**, uma página por etapa
do CRISP-DM. Ela é servida localmente com `uv run invoke docs` e gerada como site estático
(pasta `site/`) com `uv run invoke build`; o plugin `print-site` monta uma versão para
impressão com todas as páginas.

| Artefato | Local |
|:---|:---|
| Relatório final | `docs/` (site MkDocs), da [Descrição do projeto](index.md) à [Implementação](implementacao.md) |
| Notebooks de cada etapa | `notebooks/00-dicionario-dados.ipynb` a `notebooks/06-implantacao.ipynb` |
| Métricas dos modelos | `models/metricas_classificacao.json`, `metricas_regressao.json`, `metricas_agrupamento.json`, `metricas_anomalia.json` |
| Apresentação | ainda não existe (`docs/apresentacoes/` está vazia) |

## Revisão do projeto

Retrospectiva de fechamento: o que levar para o próximo projeto.

- **O que deu certo**: a mesma tabela de janelas de 1 minuto por host serviu às tarefas 2, 4
  e 5, e a divisão por cenário valeu em todas. A lógica ficou em `src/`, com testes, e o
  serviço de produção reusa as mesmas funções do treino (`montar_janelas`, o pré-processador
  gravado), o que permitiu provar que produção = treino. Cada app indica o notebook que gera
  o modelo que falta.
- **O que poderia ter sido melhor**: as metas de sucesso só foram escritas na avaliação, e a
  execução completa do notebook 05 ficou para o fim. Sem ela, a implantação não tem o limiar
  de alarme, e o serviço roda com um corte que gera alarmes falsos demais. A tarefa 6
  (aprendizado por reforço) ficou por último e não virou serviço nem app: o agente aprendido
  perde para as regras.
- **O que fazer diferente**: escrever as metas numéricas com o cliente antes da modelagem;
  rodar as etapas caras (retreino para o limiar) assim que o modelo vencedor sair; tratar a
  política de alarme como parte do modelo, gravada junto com ele; deixar o agendamento e o
  registro do monitoramento previstos desde o início da implantação.

**Depois do encerramento.** Ainda não há responsáveis definidos. O que precisa de dono:

- **manutenção do serviço e do monitoramento**: quem mantém o modelo, que revisa os avisos
  por lote, o PSI e os alarmes por dia, e decide o retreino;
- **acesso aos dados**: a base é pública (CC BY 4.0) e é refeita por script
  (`src/data/download.py`), então não há dado sob guarda; os modelos precisam ser gerados de
  novo pelos notebooks ou copiados de quem os tem;
- **ponto de contato**: o repositório do projeto, pelas *issues*.
