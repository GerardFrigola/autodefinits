"""
Omple les graelles d'autodefinits amb paraules.

Idea general (backtracking amb MRV i forward checking):
  1. La graella (True = definició, False = resposta) es divideix en slots:
     trams horitzontals o verticals de caselles de resposta on va una paraula.
  2. Cada slot té un domini: el conjunt de paraules que encara hi poden anar.
  3. A cada pas s'escull el slot amb menys candidats (MRV), s'hi prova una
     paraula i es filtren els dominis dels slots que el creuen (forward
     checking). Si algun es queda sense candidats, es descarta la paraula i
     es prova la següent. Si cap paraula funciona, es fa un pas enrere.
"""

import os
import random
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from grid_config import SEED, COLS, MIN_LETTERS_PER_WORD, PROJECT_ROOT, ROWS

DATA_PATH = os.path.join(PROJECT_ROOT, "data", "definicions.csv")

random.seed(SEED)  # For reproducibility of the generated grids
# ---------------------------------------------------------------------------
# Estructures de dades
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Slot:
    """Espai de la graella on va una paraula. No canvia durant la cerca."""
    idx: int
    start_row: int
    start_col: int
    length: int
    direction: Literal["H", "V"]
    cells: tuple[int, ...]  # ids plans de les cel·les: row * COLS + col


@dataclass
class State:
    """
    Estat d'una branca de la cerca.
    Cada branca treballa amb la seva pròpia còpia, així en fer un pas enrere
    l'estat anterior continua intacte i no cal desfer res.
    """
    letters: list[str | None]   # llista plana de ROWS * COLS posicions. lletra de cada cel·la (None si encara és buida)
    domains: list[set[str]]     # paraules possibles per a cada slot (per slot.idx)
    assignment: dict[int, str]  # slot.idx -> paraula col·locada
    used: set[str]              # paraules ja col·locades (no es poden repetir)


@dataclass
class FilledGrid:
    """Resultat d'omplir una graella."""
    geometry: list[list[bool]]          # graella original (True = definició)
    letters: list[list[str | None]]     # lletres (None a les caselles de definició)
    words: list[tuple[Slot, str]]       # cada slot amb la paraula que hi va


# ---------------------------------------------------------------------------
# Paraules
# ---------------------------------------------------------------------------

def read_data() -> pd.DataFrame:
    """
    Llegeix el CSV de paraules i definicions.
    """
    df = pd.read_csv(DATA_PATH)
    df = df[["paraula", "definicio"]].dropna(subset=["paraula", "definicio"])
    df = df.drop_duplicates(subset=["paraula"])
    return df


def build_lexicon(words: list[str]) -> tuple[dict[int, set[str]], dict[tuple[int, int, str], set[str]]]:
    """
    Prepara les paraules per poder-les filtrar ràpidament.

    Retorna:
      - words_by_length: longitud -> paraules d'aquesta longitud
      - index: (longitud, posició, lletra) -> paraules d'aquesta longitud que
               tenen aquesta lletra en aquesta posició.
               Ex: index[(5, 0, 'c')] són les paraules de 5 lletres que comencen per 'c'.
    """
    words_by_length: dict[int, set[str]] = {}
    index: dict[tuple[int, int, str], set[str]] = {}

    for word in words:
        length = len(word)
        words_by_length.setdefault(length, set()).add(word)
        for pos, letter in enumerate(word):
            index.setdefault((length, pos, letter), set()).add(word)

    return words_by_length, index


# ---------------------------------------------------------------------------
# Geometria
# ---------------------------------------------------------------------------

def extract_slots(grid: list[list[bool]]) -> tuple[list[Slot], list[tuple[int, int]]]:
    """
    Extreu els slots de la graella on es poden posar paraules.

    Retorna els slots i la llista de cel·les òrfenes: caselles de resposta que
    no pertanyen a cap slot i que, per tant, no es poden omplir.
    """
    slots: list[Slot] = []

    for direction in ('H', 'V'):
        n_lines, line_length = (ROWS, COLS) if direction == 'H' else (COLS, ROWS)
        for line in range(n_lines):
            run: list[int] = []
            for pos in range(line_length + 1):
                r, c = (line, pos) if direction == 'H' else (pos, line)

                # Si no hem arribat al final de la fila o col i la cel·la no es una definició, afegim la cel·la a la carrera
                if pos < line_length and not grid[r][c]:
                    run.append(r * COLS + c)
                    continue

                # La carrera s'ha acabat (definició o final de línia). Afegim el slot si és prou llarg.
                if len(run) >= MIN_LETTERS_PER_WORD:
                    first = run[0]
                    slots.append(Slot(
                        idx=len(slots),
                        start_row=first // COLS,
                        start_col=first % COLS,
                        length=len(run),
                        direction=direction,
                        cells=tuple(run),
                    ))

                # Es buida sempre, tant si la carrera era llarga com curta.
                # Si no, una carrera curta s'enganxaria a la següent saltant-se la definició.
                run = []

    # Guardem un registre de les cel·les orfes (que no pertanyen a cap slot)
    covered = {cell for slot in slots for cell in slot.cells}
    orphans = [
        (r, c) for r in range(ROWS) for c in range(COLS)
        if not grid[r][c] and (r * COLS + c) not in covered
    ]

    return slots, orphans


def compute_crossings(slots: list[Slot]) -> list[list[tuple[int, int, int]]]:
    """
    Per a cada slot, llista dels seus encreuaments amb altres slots.
    Cada encreuament és: (posició dins del slot, idx de l'altre slot, posició dins de l'altre slot).
    """
    # Per a cada cel·la, quins slots hi passen i en quina posició.
    cell_slots: dict[int, list[tuple[int, int]]] = {}
    for slot in slots:
        for pos, cell in enumerate(slot.cells):
            cell_slots.setdefault(cell, []).append((slot.idx, pos))

    crossings: list[list[tuple[int, int, int]]] = [[] for _ in slots]
    for slots_in_cell in cell_slots.values():
        # Una cel·la només pot tenir com a màxim un slot horitzontal i un de vertical.
        if len(slots_in_cell) == 2:
            (a, pos_a), (b, pos_b) = slots_in_cell
            crossings[a].append((pos_a, b, pos_b))
            crossings[b].append((pos_b, a, pos_a))

    return crossings


# ---------------------------------------------------------------------------
# Cerca (backtracking)
# ---------------------------------------------------------------------------

def initial_state(slots: list[Slot], words_by_length: dict[int, set[str]]) -> State:
    """
    Estat inicial: graella buida i cada slot amb totes les paraules de la seva longitud.

    NOTA: diversos slots comparteixen el mateix conjunt de words_by_length.
    És segur perquè mai modifiquem un conjunt de dominis: sempre en creem un de nou.
    """
    return State(
        letters=[None] * (ROWS * COLS),
        domains=[words_by_length.get(slot.length, set()) for slot in slots],
        assignment={},
        used=set(),
    )


def select_slot(state: State, slots: list[Slot]) -> Slot | None:
    """
    Retorna el slot sense paraula amb menys candidats (MRV).
    En cas d'empat, el més llarg. Retorna None si ja estan tots plens.
    """
    free_slots = [slot for slot in slots if slot.idx not in state.assignment]
    if not free_slots:
        return None

    return min(free_slots, key=lambda slot: (len(state.domains[slot.idx]), -slot.length))


def place_word(
    state: State,
    slot: Slot,
    word: str,
    slots: list[Slot],
    crossings: list[list[tuple[int, int, int]]],
    index: dict[tuple[int, int, str], set[str]],
) -> State | None:
    """
    Col·loca `word` a `slot` i filtra els dominis dels slots que el creuen.

    Retorna un estat nou, o None si algun slot creuat es queda sense candidats
    (aquesta paraula porta a un carreró sense sortida). L'estat original no es modifica.
    """
    new_state = State(
        letters=state.letters.copy(),
        domains=state.domains.copy(),  # còpia de la llista; els conjunts no es modifiquen mai
        assignment=state.assignment.copy(),
        used=state.used | {word},
    )

    # Escriu la paraula a la graella
    for pos, cell in enumerate(slot.cells):
        new_state.letters[cell] = word[pos]
    new_state.assignment[slot.idx] = word
    new_state.domains[slot.idx] = {word}

    # Forward checking: els slots que creuen aquest només poden tenir paraules
    # amb la mateixa lletra a la cel·la compartida.
    for pos, other_idx, other_pos in crossings[slot.idx]:
        if other_idx in new_state.assignment:
            continue  # ja té paraula i és compatible (el seu domini ja s'havia filtrat)

        other: Slot = slots[other_idx]
        matching_words = index.get((other.length, other_pos, word[pos]), set())
        new_domain = new_state.domains[other_idx] & matching_words  # crea un domini nou
        new_domain.discard(word)  # una paraula no es pot repetir

        if not new_domain:
            return None

        new_state.domains[other_idx] = new_domain

    return new_state


def solve(
    slots: list[Slot],
    crossings: list[list[tuple[int, int, int]]],
    words_by_length: dict[int, set[str]],
    index: dict[tuple[int, int, str], set[str]],
    max_nodes: int,
) -> tuple[State | None, int]:
    """
    Busca una manera d'omplir tots els slots.
    Retorna l'estat final (o None si no en troba) i el nombre de nodes visitats.
    La cerca s'atura si arriba a `max_nodes`.
    """
    nodes = 0

    def backtrack(state: State) -> State | None:
        nonlocal nodes
        nodes += 1

        slot = select_slot(state, slots)

        # Si tots els slots tenen paraula, hem acabat.
        if slot is None:
            return state

        # Candidats en ordre aleatori, així cada execució dona un autodefinit diferent.
        candidates = list(state.domains[slot.idx] - state.used)
        random.shuffle(candidates)

        for word in candidates:
            if nodes >= max_nodes:
                return None

            new_state = place_word(state, slot, word, slots, crossings, index)
            if new_state is None:
                continue  # aquesta paraula deixa algun slot sense candidats

            result = backtrack(new_state)
            if result is not None:
                return result

        # Cap paraula funciona per a aquest slot: pas enrere.
        return None

    result = backtrack(initial_state(slots, words_by_length))
    return result, nodes


# ---------------------------------------------------------------------------
# Funcions principals
# ---------------------------------------------------------------------------

def fill_grid(
    grid: list[list[bool]],
    words_by_length: dict[int, set[str]],
    index: dict[tuple[int, int, str], set[str]],
    max_attempts: int = 30,
    max_nodes: int = 2_000,
) -> FilledGrid | None:
    """
    Intenta omplir una graella. Retorna el resultat o None si no ho aconsegueix.
    Si un intent arriba al límit de nodes, en fa un altre amb un ordre aleatori diferent.

    Molts intents curts funcionen millor que pocs de llargs: quan la graella té
    solució, sol trobar-se en uns centenars de nodes; si un intent s'allarga és
    que s'ha encallat en una mala elecció dels primers slots i val més tornar a començar.
    """
    slots, orphans = extract_slots(grid)

    if orphans:
        print(f"  Descartada: cel·les òrfenes {orphans}")
        return None

    # Si algun slot no té cap paraula de la seva longitud, no cal ni buscar.
    for slot in slots:
        if not words_by_length.get(slot.length):
            print(f"  Descartada: no hi ha paraules de {slot.length} lletres")
            return None

    crossings = compute_crossings(slots)

    for attempt in range(1, max_attempts + 1):
        state, nodes = solve(slots, crossings, words_by_length, index, max_nodes)

        if state is not None:
            print(f"  Omplerta a l'intent {attempt} ({nodes} nodes)")
            letters = [
                [None if grid[r][c] else state.letters[r * COLS + c] for c in range(COLS)]
                for r in range(ROWS)
            ]
            words = [(slot, state.assignment[slot.idx]) for slot in slots]
            return FilledGrid(geometry=grid, letters=letters, words=words)

        print(f"  Intent {attempt}: sense solució ({nodes} nodes)")

        # Si no s'ha arribat al límit, s'han provat totes les opcions: no té solució.
        if nodes < max_nodes:
            break

    return None


def fill_grids(
    grids: list[list[list[bool]]],
    max_attempts: int = 50,
    max_nodes: int = 3_500,
) -> list[FilledGrid]:
    """
    Omple les graelles donades. Retorna només les que s'han pogut omplir.
    """
    definicions = read_data()
    words_by_length, index = build_lexicon(definicions["paraula"].tolist())

    filled_grids: list[FilledGrid] = []
    for i, grid in enumerate(grids, start=1):
        print(f"Graella {i}/{len(grids)}")
        filled = fill_grid(grid, words_by_length, index, max_attempts, max_nodes)
        if filled is not None:
            filled_grids.append(filled)

    print(f"Graelles omplertes: {len(filled_grids)}/{len(grids)}")
    return filled_grids


def print_filled_grid(filled: FilledGrid) -> None:
    """Mostra la graella per consola: '#' per a les definicions."""
    for row in filled.letters:
        print(" ".join("#" if letter is None else letter.upper() for letter in row))


if __name__ == "__main__":
    from create_grids import generate_geometry

    geometries = generate_geometry(max_candidates=5)
    filled_grids = fill_grids(geometries)

    # for filled in filled_grids:
    #     print()
    #     print_filled_grid(filled)
