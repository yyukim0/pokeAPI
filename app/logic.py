# app/logic.py
import math
import random
from typing import Optional

from app.schemas import Cell, Position, SetupResponse, PlayerTurnResponse

BOARD_SIZE = 5
LEVEL_WIN = 3   
LEVEL_MAX = 4    

METRICAS_PESO = {
    "vitoria_imediata": 10_000.0,
    "ganho_altura": 22.0,
    "bloqueio_inimigo": -28.0,
    "dominio_central": 11.0,
    "taxa_mobilidade": 1.0,
    "chance_escalada": 4.0,   
}

TEAM_PROFESSORS = {
    1: ["CLARO", "REY"],       # Turing 
    2: ["KARIN", "BEATRIZ"],   # Lovelace
}

def obter_rival(time_id: int) -> int:
    return 2 if time_id == 1 else 1


def adjacent_cells(row: int, col: int):
     """
    Retorna todas as casas vizinhas (incluindo diagonais).

    O tabuleiro e 5x5, entao filtra coordenadas fora dos limites.
    """ 
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            nr, nc = row + dr, col + dc
            if 0 <= nr < BOARD_SIZE and 0 <= nc < BOARD_SIZE:
                yield nr, nc


def find_professor(board: list[list[Cell]], name: str) -> Optional[tuple[int, int]]:
    """Encontra a posição (row, col) de um professor no tabuleiro."""
    for r in range(BOARD_SIZE):
        for c in range(BOARD_SIZE):
            if board[r][c].professor == name:
                return (r, c)
    return None


def escanear_arena(board: list[list[Cell]]) -> dict[str, tuple[int, int]]:
    localizacoes: dict[str, tuple[int, int]] = {}
    for r in range(BOARD_SIZE):
        for c in range(BOARD_SIZE):
            alvo = board[r][c].professor
            if alvo is not None:
                localizacoes[alvo] = (r, c)
    return localizacoes



def mapear_movimentos_legais(
    board: list[list[Cell]],
    time_id: int,
    posicoes_atuais: Optional[dict[str, tuple[int, int]]] = None,
) -> list[PlayerTurnResponse]:
    """Descobre todas as ações estritamente válidas do jogo."""
    if posicoes_atuais is None:
        posicoes_atuais = escanear_arena(board)

    acoes_possiveis: list[PlayerTurnResponse] = []
    for docente in TEAM_PROFESSORS[time_id]:
        ponto_origem = posicoes_atuais.get(docente)
        if ponto_origem is None:
            continue
        orow, ocol = ponto_origem
        nivel_base = board[orow][ocol].level

        for drow, dcol in adjacent_cells(orow, ocol):
            alvo_destino = board[drow][dcol]

            if alvo_destino.professor is not None or alvo_destino.level >= LEVEL_MAX or alvo_destino.level > nivel_base + 1:
                continue

            if alvo_destino.level == LEVEL_WIN:
                acoes_possiveis.append(PlayerTurnResponse(
                    professor=docente,
                    move_to=Position(row=drow, col=dcol),
                ))
                continue

            for mrow, mcol in adjacent_cells(drow, dcol):
                alvo_mentoria = board[mrow][mcol]
                retorna_ao_ponto = (mrow, mcol) == (orow, ocol)
                if (alvo_mentoria.professor is None or retorna_ao_ponto) and alvo_mentoria.level < LEVEL_MAX:
                    acoes_possiveis.append(PlayerTurnResponse(
                        professor=docente,
                        move_to=Position(row=drow, col=dcol),
                        mentor_at=Position(row=mrow, col=mcol),
                    ))
    return acoes_possiveis


def calcular_fator_mobilidade(
    board: list[list[Cell]],
    time_id: int,
    posicoes_atuais: Optional[dict[str, tuple[int, int]]] = None,
) -> int:
    if posicoes_atuais is None:
        posicoes_atuais = escanear_arena(board)

    peso_mobilidade = 0
    for docente in TEAM_PROFESSORS[time_id]:
        ponto_origem = posicoes_atuais.get(docente)
        if ponto_origem is None:
            continue
        orow, ocol = ponto_origem
        nivel_base = board[orow][ocol].level

        for drow, dcol in adjacent_cells(orow, ocol):
            alvo_destino = board[drow][dcol]
            if alvo_destino.professor is not None or alvo_destino.level >= LEVEL_MAX or alvo_destino.level > nivel_base + 1:
                continue
            if alvo_destino.level == LEVEL_WIN:
                peso_mobilidade += 1
                continue
            for mrow, mcol in adjacent_cells(drow, dcol):
                alvo_mentoria = board[mrow][mcol]
                retorna_ao_ponto = (mrow, mcol) == (orow, ocol)
                if (alvo_mentoria.professor is None or retorna_ao_ponto) and alvo_mentoria.level < LEVEL_MAX:
                    peso_mobilidade += 1
    return peso_mobilidade


def triagem_previa(board: list[list[Cell]], jogadas: list[PlayerTurnResponse]) -> list[PlayerTurnResponse]:
    """Ordenação de movimentos para otimização extrema dos cortes Alpha-Beta."""
    def peso_prioridade(j: PlayerTurnResponse):
        ponto_chegada = board[j.move_to.row][j.move_to.col]
        return (j.mentor_at is None, ponto_chegada.level)

    return sorted(jogadas, key=peso_prioridade, reverse=True)

def prever_tabuleiro(board: list[list[Cell]], jogada: PlayerTurnResponse) -> list[list[Cell]]:
    """Gera uma ramificação rasa do estado futuro do tabuleiro."""
    clone_arena = [row[:] for row in board]

    origem = find_professor(board, jogada.professor)
    if origem:
        orow, ocol = origem
        clone_arena[orow][ocol] = Cell(level=board[orow][ocol].level, professor=None)

    drow, dcol = jogada.move_to.row, jogada.move_to.col
    clone_arena[drow][dcol] = Cell(level=board[drow][dcol].level, professor=jogada.professor)

    if jogada.mentor_at:
        mrow, mcol = jogada.mentor_at.row, jogada.mentor_at.col
        ocupante = clone_arena[mrow][mcol].professor
        clone_arena[mrow][mcol] = Cell(level=board[mrow][mcol].level + 1, professor=ocupante)

    return clone_arena


def analisar_cenario(board: list[list[Cell]], time_id: int) -> float:
    """Calcula a pontuação de dominância"""
    rival_id = obter_rival(time_id)
    meus_profs = TEAM_PROFESSORS[time_id]
    profs_rivais = TEAM_PROFESSORS[rival_id]

    posicoes_mapeadas = escanear_arena(board)
    score_geral = 0.0

    for mestre, (r, c) in posicoes_mapeadas.items():
        nivel_atual = board[r][c].level

        if nivel_atual == LEVEL_WIN:
            return METRICAS_PESO["vitoria_imediata"] if mestre in meus_profs else -METRICAS_PESO["vitoria_imediata"]

        if mestre in meus_profs:
            score_geral += nivel_atual * METRICAS_PESO["ganho_altura"]
            afastamento_centro = abs(r - 2) + abs(c - 2)
            score_geral += (4 - afastamento_centro) * METRICAS_PESO["dominio_central"]
            
            for vr, vc in adjacent_cells(r, c):
                bloco_vizinho = board[vr][vc]
                if bloco_vizinho.professor is None and bloco_vizinho.level == nivel_atual + 1 and bloco_vizinho.level < LEVEL_MAX:
                    score_geral += METRICAS_PESO["chance_escalada"]
        elif mestre in profs_rivais:
            score_geral += nivel_atual * METRICAS_PESO["bloqueio_inimigo"]

    score_geral += (
        calcular_fator_mobilidade(board, time_id, posicoes_mapeadas)
        - calcular_fator_mobilidade(board, rival_id, posicoes_mapeadas)
    ) * METRICAS_PESO["taxa_mobilidade"]

    return score_geral


def motor_negamax(board: list[list[Cell]], profundidade: int, alpha: float, beta: float, time_id: int) -> float:
    opcoes_turno = mapear_movimentos_legais(board, time_id)

    if not opcoes_turno:
        return -METRICAS_PESO["vitoria_imediata"]

    for acao in opcoes_turno:
        if acao.mentor_at is None:
            return METRICAS_PESO["vitoria_imediata"]

    if profundidade == 0:
        return analisar_cenario(board, time_id)

    rival_id = obter_rival(time_id)
    teto_maximo = -math.inf
    
    for acao in triagem_previa(board, opcoes_turno):
        cenario_futuro = prever_tabuleiro(board, acao)
        valor_ramo = -motor_negamax(cenario_futuro, profundidade - 1, -beta, -alpha, rival_id)
        if valor_ramo > teto_maximo:
            teto_maximo = valor_ramo
        if teto_maximo > alpha:
            alpha = teto_maximo
        if alpha >= beta:
            break
    return teto_maximo



def choose_setup(board: list[list[Cell]]) -> SetupResponse:
    casas_vazias = [
        (r, c)
        for r in range(BOARD_SIZE)
        for c in range(BOARD_SIZE)
        if board[r][c].level == 0 and board[r][c].professor is None
    ]
    quadrante_central = [(r, c) for r, c in casas_vazias if 1 <= r <= 3 and 1 <= c <= 3]
    linha, coluna = random.choice(quadrante_central or casas_vazias)
    return SetupResponse(row=linha, col=coluna)


def choose_turn(board: list[list[Cell]], team_id: int) -> Optional[PlayerTurnResponse]:
    """Analisa os estados futuros e escolhe o movimento ideal para o Claudio."""
    opcoes_disponiveis = mapear_movimentos_legais(board, team_id)
    if not opcoes_disponiveis:
        return None

    for acao in opcoes_disponiveis:
        if acao.mentor_at is None:
            return acao

    PROFUNDIDADE = 2
    rival_id = obter_rival(team_id)

    melhor_jogada: Optional[PlayerTurnResponse] = None
    melhor_score = -math.inf
    alpha, beta = -math.inf, math.inf

    for acao in triagem_previa(board, opcoes_disponiveis):
        cenario_simulado = prever_tabuleiro(board, acao)
        score_ramo = -motor_negamax(cenario_simulado, PROFUNDIDADE - 1, -beta, -alpha, rival_id)
        if score_ramo > melhor_score:
            melhor_score = score_ramo
            melhor_jogada = acao
        if melhor_score > alpha:
            alpha = melhor_score

    return melhor_jogada or random.choice(opcoes_disponiveis)