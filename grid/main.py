"""
Punt d'entrada del projecte.

Genera les geometries de les graelles, les omple de paraules i crea el PDF
amb un autodefinit per pàgina i les pàgines de solucions al final.

S'executa des de l'arrel del projecte:
    python grid/main.py
"""

import os

from autodefinido_pdf import generar_pdf_autodefinidos
from create_grids import generate_geometry
from fill_grids import FilledGrid, fill_grids, read_data
from grid_config import MIN_LETTERS_PER_WORD, OUTPUTS_DIR
from print import _print_summary, print_filled_grid

N_GEOMETRIES = 500


def definitions_for_pdf(filled: FilledGrid, definitions_by_word: dict[str, str]) -> dict[tuple[int, int, str], str]:
    """
    Converteix les paraules d'una graella al format que espera el PDF:
    (fila, columna de la primera lletra, direcció) -> definició.
    La direcció és "right" per als slots horitzontals i "down" per als verticals.
    """
    pdf_definitions = {}
    for slot, word in filled.words:
        direction = "right" if slot.direction == "H" else "down"
        pdf_definitions[(slot.start_row, slot.start_col, direction)] = definitions_by_word.get(word, "")
    return pdf_definitions


def main():
    _print_summary()

    # 1. Geometries: on van les caselles de definició
    geometries = generate_geometry(max_candidates=N_GEOMETRIES)
    print(f"Generated unique candidate layouts: {len(geometries)}")

    # 2. Omplir les graelles amb paraules
    filled_grids = fill_grids(geometries)
    if not filled_grids:
        print("Cap graella s'ha pogut omplir: no es genera el PDF.")
        return

    # for filled in filled_grids:
    #     print()
    #     print_filled_grid(filled)

    # 3. Definició de cada paraula col·locada
    definicions = read_data()
    definitions_by_word = dict(zip(definicions["paraula"], definicions["definicio"]))

    # 4. PDF: autodefinits amb les definicions i, al final, les solucions
    os.makedirs(OUTPUTS_DIR, exist_ok=True)
    generar_pdf_autodefinidos(
        matrices=[filled.geometry for filled in filled_grids],
        definiciones=[definitions_for_pdf(filled, definitions_by_word) for filled in filled_grids],
        letras=[filled.letters for filled in filled_grids],
        ruta_salida=os.path.join(OUTPUTS_DIR, f"quadernet_min{MIN_LETTERS_PER_WORD}.pdf"),
        min_letters_per_word=MIN_LETTERS_PER_WORD,
    )


if __name__ == "__main__":
    print("Iniciant generació de graelles...")
    main()
