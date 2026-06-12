# REPORT — PI5: Claudio - O Jogador Inteligente

## 1. Visão geral

Este projeto implementa o **Claudio, um jogador automático (bot)** para um jogo de tabuleiro de construção e promoção. Duas equipes de professores disputam quem leva um de seus alunos ao nível 3. A cada turno, um jogador move um professor e aumenta o nivel de um aluno; vence quem primeiro escala até a vitória, e perde quem fica sem jogadas legais.

A aplicação é uma API construída em **FastAPI** que recebe o estado do tabuleiro vindo de um servidor-árbitro e devolve a jogada escolhida. Toda a inteligência fica concentrada no módulo `logic.py`, que combina um **filtro de restrições (CSP)** para gerar apenas jogadas legais com uma **busca adversarial Minimax (formulação Negamax) com poda alpha-beta** para escolher a melhor delas.

---

## 2. Regras do jogo 

* Tabuleiro **5×5**; cada casa tem um **nível** de `0` a `4`.
* Cada equipe controla **2 professores**:
  * **Equipe 1 — Turing:** `CLARO`, `REY`
  * **Equipe 2 — Lovelace:** `KARIN`, `BEATRIZ`
* Um turno = **mover** um professor para uma casa adjacente (8 direções) **+ construir** um andar ("mentoria") numa casa adjacente ao destino.
* Restrições de movimento:
  * não entrar em casa ocupada;
  * não entrar em casa de nível `4` (cúpula);
  * subir **no máximo um nível** por movimento.
* **Vitória:** mover um professor para uma casa de **nível 3** (esse lance não exige construção).
* **Derrota:** ficar **sem jogadas legais** no próprio turno.

---

## 3. Estrutura da aplicação

A aplicação segue uma separação clara entre **contrato de dados**, **lógica de decisão** e **camada de serviço**:

### 3.1. Camada de dados — `schemas.py`

Define os modelos Pydantic que formam o **contrato** entre o servidor do jogo e o nosso bot, incluindo a validação do turno via `AITurnRequest` e as fases do turno em `TurnPhase`:

| Modelo | Campos | Papel |
|---|---|---|
| `Cell` | `level`, `professor` | Uma casa do tabuleiro |
| `Position` | `row`, `col` | Uma coordenada |
| `SetupResponse` | `row`, `col` | Resposta da fase de posicionamento |
| `PlayerTurnResponse` | `professor`, `move_to`, `mentor_at` | Resposta de um turno |

O uso de Pydantic garante **validação automática** dos dados recebidos e enviados, evitando que estados malformados cheguem à lógica.

### 3.2. Camada de decisão — `logic.py`

É o coração do projeto. Está organizado em camadas, das primitivas à interface pública:

| Camada | Funções | Responsabilidade |
|---|---|---|
| Utilitários | `adjacent_cells`, `find_professor`, `escanear_arena`, `obter_rival` | Navegação no tabuleiro |
| Filtro CSP | `mapear_movimentos_legais`, `calcular_fator_mobilidade`, `triagem_previa` | Gerar, contar e ordenar jogadas legais |
| Simulação | `prever_tabuleiro` | Aplicar uma jogada sem mutar o estado original |
| Avaliação | `analisar_cenario` | Atribuir nota numérica a um estado |
| Busca | `motor_negamax` | Negamax + poda alpha-beta |
| Interface | `choose_setup`, `choose_turn` | Pontos de entrada chamados pelo jogo |

### 3.3. Camada de serviço (API) — `main.py`

A camada de API expõe os *endpoints* consumidos pelo servidor-árbitro utilizando FastAPI. O fluxo de comunicação a cada rodada inclui:

* **Endpoint `/health`**: para verificar a disponibilidade do serviço.
* **Endpoint `/move`**: que processa o estado do tabuleiro de acordo com a fase do turno (`SETUP` ou jogo normal) e delega a decisão para `logic.py`.

Servidor-árbitro  ──(estado do tabuleiro)──►  POST /move  ──►  logic.choose_setup / choose_turn
◄──────(jogada escolhida)──  API  ◄──  SetupResponse / PlayerTurnResponse
A API é **fina de propósito** e, para manter a fidelidade durante os testes, adiciona um atraso intencional (`asyncio.sleep(0.2)`) simulando um tempo de resposta realista do bot.

---

## 4. Jogador Inteligente — Estratégia

Esta seção detalha **como construímos** o jogador, **quais algoritmos** usamos e **como o testamos**.

### 4.1. Filosofia geral

Encaramos o problema em duas etapas:
1. **O que é possível jogar?** — geramos apenas as jogadas que respeitam todas as regras.
2. **O que é melhor jogar?** — simulamos o jogo alguns lances à frente assumindo que o adversário também joga bem.

### 4.2. Geração de jogadas como CSP

A função `mapear_movimentos_legais` percorre cada professor da equipe e, para cada casa de destino adjacente, aplica as **restrições** do jogo como filtros sucessivos:

* destino livre (`professor is None`);
* destino abaixo da cúpula (`level < 4`);
* subida de no máximo um nível (`level <= nivel_base + 1`).

Para cada destino válido, geramos:
* uma **jogada de vitória** (sem construção), se o destino for nível 3; ou
* uma jogada para **cada casa de construção legal** adjacente ao destino, incluindo a casa de origem (que fica livre após o movimento).

Tratar a geração como CSP garante, por construção, que **nenhuma jogada ilegal entra na árvore de busca** — o que simplifica o restante do código e elimina uma classe inteira de bugs.

### 4.3. Avaliação heurística do estado

Como não é viável buscar até o fim do jogo, usamos a função de avaliação `analisar_cenario` que estima a qualidade de um estado intermediário calculando uma pontuação de dominância. Ela combina seis fatores ponderados definidos no dicionário `METRICAS_PESO`:

| Fator | Peso | Intuição estratégica |
|---|---|---|
| `vitoria_imediata` | `10000.0` | Estados terminais dominam qualquer outra consideração |
| `ganho_altura` | `+22.0` | Subir os próprios professores aproxima da vitória |
| `bloqueio_inimigo` | `-28.0` | Conter a subida do oponente (peso maior → postura defensiva) |
| `dominio_central` | `+11.0` | O centro oferece mais mobilidade (medido pelo afastamento do centro `r-2` e `c-2`) |
| `chance_escalada` | `+4.0` | Estar ao lado de uma casa vazia de um nível acima é "ameaça de subida" |
| `taxa_mobilidade` | `+1.0` | Ter mais jogadas que o oponente é vantagem posicional (calculado por `calcular_fator_mobilidade`) |

A escolha de `bloqueio_inimigo` (−28.0) **maior em módulo** que `ganho_altura` (+22.0) torna o bot levemente **defensivo**: ele dá mais valor a impedir a escalada do oponente do que à própria.

### 4.4. Algoritmo de busca: Minimax / Negamax com poda alpha-beta

O motor de decisão (`motor_negamax`) é um **Minimax** implementado na forma **Negamax**: em vez de duplicar a lógica de "maximizar" e "minimizar", avaliamos sempre do ponto de vista de quem joga e **invertemos o sinal** a cada nível de recursão (`valor = -motor_negamax(...)`). Isso reduz o código pela metade sem mudar o resultado.

Sobre o Minimax aplicamos **poda alpha-beta**, que descarta ramos comprovadamente piores que uma alternativa já encontrada. 

Cada nó da busca trata, em ordem, os casos terminais e o caso recursivo:
1. **sem jogadas** → a equipe da vez perde (`-vitoria_imediata`);
2. **vitória imediata disponível** → vence (`+vitoria_imediata`);
3. **profundidade zero** → retorna `analisar_cenario(...)`;
4. **caso geral** → expande os lances, projeta o tabuleiro com `prever_tabuleiro`, e aplica alpha-beta.

### 4.5. Otimizações de desempenho

* **Ordenação de jogadas** (`triagem_previa`): testamos primeiro as vitórias (onde `mentor_at is None`) e as subidas mais altas baseadas no `ponto_chegada.level`. A poda alpha-beta é dramaticamente mais eficaz quando as melhores jogadas vêm primeiro.
* **Atalho de vitória imediata** em `choose_turn`: se existe um lance que vence na hora, jogamos sem nem abrir a árvore de busca.
* **Cópia rasa em vez de `deepcopy`** (`prever_tabuleiro`): recriamos apenas as referências das casas alteradas iterando sobre as cópias via `row[:]`, em vez de copiar todo o tabuleiro a cada simulação.
* **Cache de posições** (`escanear_arena`): varremos o tabuleiro e criamos um dicionário (`dict[str, tuple[int, int]]`) mapeando os professores às coordenadas uma única vez por estado em vez de procurar cada professor repetidamente.
* **Profundidade Fixa:** Em `choose_turn`, limitamos a árvore estritamente a `PROFUNDIDADE = 2` para balancear força e performance na resposta.

### 4.6. Fase de posicionamento (`choose_setup`)

No setup inicial, escolhemos uma casa **livre e de nível 0**, priorizando o **miolo do tabuleiro** (linhas/colunas 1–3). A motivação é estratégica: posições centrais maximizam a mobilidade futura e o número de alvos de construção, fatores que a própria função de avaliação valoriza.

## 5. Conclusão

O jogador Claudio combina duas técnicas clássicas de IA de forma complementar: um **filtro CSP** que garante legalidade por construção e um **Minimax com poda alpha-beta** que escolhe a jogada com melhor perspectiva de algumas rodadas à frente, guiado por uma função de avaliação ponderada e levemente defensiva. As otimizações (ordenação de jogadas, atalho de vitória, cópia rasa, e cache via dicionário de posições) com a profundidade fixa da busca equilibram **força de jogo** e **tempo de resposta**, deixando o bot competitivo e com caminho claro de evolução.