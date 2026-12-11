# Alertas de intrusão com aprendizado de máquina

## Introdução

Um centro de operações de segurança (SOC) de uma pequena empresa recebe alertas de três
sistemas de detecção de intrusão (IDS): Wazuh, Suricata e AMiner. São milhares por dia, e
cerca de um terço são falsos positivos, disparados pela atividade normal dos usuários. O
analista precisa decidir rápido onde olhar.

!!! quote "Pergunta do SOC (enunciado da base integradora)"
    Em que fase do ataque estamos, quantos alertas virão na próxima hora, que alertas
    pertencem ao mesmo incidente, o que destoa do normal — e quando vale a pena isolar um
    servidor?

Este projeto responde às cinco perguntas com aprendizado de máquina, seguindo o
[CRISP-DM](metodologia.md). As quatro primeiras com aprendizado supervisionado e não
supervisionado; a quinta, com um ambiente de aprendizado por reforço construído sobre a base.

## Dados do projeto

A base é o **AIT Alert Data Set** (AIT-ADS), do AIT Austrian Institute of Technology,
publicada sob a licença CC BY 4.0. Ela tem **2.655.821 alertas** registrados em **8 redes
corporativas simuladas** (os cenários `fox`, `harrison`, `russellmitchell`, `santos`, `shaw`,
`wardbeck`, `wheeler` e `wilson`). Em cada uma, um atacante executa a mesma cadeia:
varreduras, exploração do WordPress, quebra de senha, *shell* reverso, escalada de privilégio e
exfiltração de dados por DNS. Cada alerta traz a fase do ataque em que caiu, ou
`falso_positivo`.

| IDS | Alertas |
|:---|---:|
| Wazuh | 2.293.628 |
| Suricata | 306.635 |
| AMiner | 55.558 |

A origem, o download e o dicionário estão em [Fonte dos dados](fonte-dados.md).

### Levantamento inicial

!!! info "Tipo do projeto"
    - [x] Análise exploratória
    - [x] Modelo preditivo (alertas nos próximos minutos)
    - [x] Modelo de classificação (fase do ataque)
    - [x] Modelo de agrupamento (comportamento das janelas)
    - [x] Detecção de anomalias
    - [x] Aprendizado por reforço (ambiente do SOC e agente)

### Nível de acesso

!!! warning "Confidencialidade"
    - [x] Público: a base é pública (CC BY 4.0) e não há dado pessoal real; os usuários e
      ataques são simulados.
    - [ ] Interno (toda a organização)
    - [ ] Restrito (apenas a área requisitante)

### Objetivos de negócio

!!! quote ""
    Reduzir o tempo que o analista do SOC gasta com falsos positivos e mostrar, para cada
    host e minuto, **em que fase do ataque a rede está**, **quanto volume de alertas vem pela
    frente**, **que janelas se parecem entre si** e **o que foge do normal**, de modo que a
    fila de investigação comece pelo que é ataque.

## Resultados em uma página

Todas as tarefas usam a janela de 1 minuto por host (a predição usa blocos de 10 minutos) e a
mesma divisão: treino em 6 cenários e teste em 2 (`wilson` e `harrison`). Os números são do
teste.

| Tarefa | Modelo vencedor | Resultado no teste |
|:---|:---|:---|
| Classificação da fase | Floresta aleatória | F1 macro de 0,38; recall de 0,96 no falso positivo e de 0,93 na exfiltração por DNS |
| Predição de alertas (10 min) | XGBoost com alvo em log | MAE de 42,5 alertas por bloco, 22% menor que o do ingênuo (54,8) |
| Agrupamento | K-means com 8 grupos | Silhueta de 0,70; ARI de 0,42 contra as fases |
| Detecção de anomalia | Autoencoder, limiar no percentil 99 | PR-AUC de 0,86, contra 0,41 do AMiner; precisão de 0,98 |
| Aprendizado por reforço | Bandit contextual (Q-learning tabular com γ = 0) | Retorno médio de −24,2, abaixo do classificador virado política (+15) e da regra do nível do Wazuh (−10) |

Como fila de alarmes para o SOC, a classificação usa o limiar P(ataque) ≥ 0,76, escolhido no
treino para caber em 50 alarmes falsos por rede por dia. No teste, ela gera 32,3 alarmes falsos
por rede por dia, avisa as 20 fases do ataque e acha 0,845 das janelas de ataque, abaixo da meta
de 0,90. Agrupados por host, esses alarmes formam 9,6 incidentes por rede por dia, cerca de
1,5 analista; as referências públicas tornam a capacidade plausível, mas ela ainda precisa ser
confirmada por um SOC. A [avaliação](avaliacao.md) atende 4 de 6 critérios e decide **iterar**
antes de implantar.

No reforço, o agente aprendido perde para as bases de comparação: isola pouco e deixa a
escalada de privilégio se completar no `harrison`. Para decidir quando isolar, a melhor opção
encontrada é o próprio classificador, com limiar de 0,9 (ver
[Modelagem](modelagem.md#tarefa-6-aprendizado-por-reforco)).

Os modelos estão disponíveis em [apps Streamlit](implementacao.md#aplicacoes-streamlit), um
por tarefa.

## Sobre o projeto

### Histórico do documento

| Data       | Versão | Descrição                                                 |
| :--------- | :----- | :-------------------------------------------------------- |
| 02/12/2026 | 1.0    | Estrutura inicial e etapas do CRISP-DM                    |
| 11/12/2026 | 1.1    | Documentação de todas as etapas, com os resultados finais |

### Solicitação

O projeto atende ao enunciado *Uma base, seis tarefas: AIT Alert Data Set*, a base integradora
da disciplina, guardado em `references/Base-integradora-AIT-ADS.pdf`. O cenário de negócio é o
de um SOC fictício de uma pequena empresa.

``` mermaid
flowchart TD
    id1[SOC da empresa] --o id2[Analistas de segurança]
    id2 --> id3[Fila de alertas dos IDS]
```

### Equipe técnica

| Nome | Papel |
| :--- | :--- |
| [Aislan Freitas](https://github.com/aislansf) | Desenvolvimento do projeto |
