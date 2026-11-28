"""

Generador de paginas imprimibles para autodefinidos (crucigramas sin numeros/letras).
Incluye funciones para validar la matriz, calcular la geometria de la cuadricula y obtener los inicios de respuestas.

Cada autodefinido se representa como una matriz (lista de listas) de booleanos:
    True  -> casilla de DEFINICION (se pinta mas oscura)
    False -> casilla de RESPUESTA   (se deja clara, para escribir la letra)

El programa genera un PDF en tamano A5 vertical, con una pagina por matriz,
cuadricula centrada con celdas cuadradas, bordes de contorno en cada celda,
margenes libres (para numero de pagina y logo) y numero de pagina automatico.

Opcionalmente:
  - `definiciones`: se escriben las definiciones dentro de sus casillas. Si una
    casilla tiene dos, se separan con una linea horizontal.
  - `letras`: se anaden al final paginas de soluciones, con varias cuadriculas
    pequenas por pagina y las letras de cada autodefinido.

Requiere: reportlab  (pip install reportlab)
"""

from __future__ import annotations

import math
import os
from typing import Dict, List, Sequence, Optional, Tuple
from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.lib.colors import Color

# Definiciones de un autodefinido:
#   (fila, columna de la primera letra de la respuesta, direccion) -> texto
#   direccion es "right" (la palabra va hacia la derecha) o "down" (hacia abajo)
Definiciones = Dict[Tuple[int, int, str], str]


# ----------------------------------------------------------------------------
# Configuracion visual (ajustable)
# ----------------------------------------------------------------------------

PAGE_WIDTH, PAGE_HEIGHT = A5  # A5 vertical: 148 x 210 mm

# Margenes de la pagina (dejan espacio libre para numero de pagina / logo)
MARGIN_TOP = 18 * mm
MARGIN_BOTTOM = 16 * mm   # un poco mayor para alojar el numero de pagina
MARGIN_LEFT = 12 * mm
MARGIN_RIGHT = 12 * mm

# Colores
COLOR_DEFINICION = Color(0.20, 0.20, 0.20)            # gris oscuro para casillas True sin texto
COLOR_DEFINICION_CON_TEXTO = Color(0.85, 0.85, 0.85)  # gris claro para casillas con definiciones
COLOR_TEXTO_DEFINICION = Color(0, 0, 0)
COLOR_RESPUESTA = Color(1, 1, 1)             # blanco para casillas False
COLOR_BORDE = Color(0, 0, 0)                 # negro para el contorno de celdas
COLOR_FLECHA = Color(0, 0, 0)
COLOR_LETRA = Color(0, 0, 0)

GROSOR_BORDE_CELDA = 0.6          # pt, borde de cada celda individual
GROSOR_BORDE_EXTERIOR = 1.3       # pt, borde exterior de toda la cuadricula
GROSOR_LINEA_SEPARACION = 0.4     # pt, linea entre dos definiciones de la misma casilla

MOSTRAR_NUMERO_PAGINA = True
NUMERO_PAGINA_TAMANO_FUENTE = 9
NUMERO_PAGINA_FUENTE = "Helvetica"

# Texto de las definiciones: se prueba del tamano maximo al minimo hasta que cabe
DEFINICION_FUENTE = "Helvetica"
DEFINICION_TAMANO_MAX = 6.5       # pt
DEFINICION_TAMANO_MIN = 3         # pt
DEFINICION_INTERLINEADO = 1.15    # separacion entre lineas respecto al tamano de letra

# Paginas de soluciones
SOLUCIONES_TITULO = "Solucions"
SOLUCIONES_TITULO_FUENTE = "Helvetica-Bold"
SOLUCIONES_TITULO_TAMANO = 12
SOLUCIONES_COLUMNAS = 4           # cuadriculas por fila de la pagina
SOLUCIONES_FILAS = 6              # filas de cuadriculas por pagina
SOLUCIONES_POR_PAGINA = SOLUCIONES_COLUMNAS * SOLUCIONES_FILAS
SOLUCIONES_SEPARACION = 3 * mm    # espacio entre cuadriculas
SOLUCIONES_ALTO_ETIQUETA = 3 * mm # espacio encima de cada cuadricula para su numero
SOLUCIONES_ETIQUETA_FUENTE = "Helvetica-Bold"
SOLUCIONES_ETIQUETA_TAMANO = 6    # pt
GROSOR_BORDE_SOLUCION = 0.2       # pt, borde de cada celda en las soluciones
GROSOR_BORDE_EXTERIOR_SOLUCION = 0.6

# Letras de las soluciones
LETRA_FUENTE = "Helvetica-Bold"
LETRA_TAMANO_RELATIVO = 0.7   # tamano de la letra respecto al lado de la celda
LETRA_ALTURA_BASE = 0.22      # altura de la base de la letra dentro de la celda (0 = abajo, 1 = arriba)


# ----------------------------------------------------------------------------
# Logica de dibujo
# ----------------------------------------------------------------------------

def _validar_matriz(matriz: Sequence[Sequence[bool]]) -> None:
    if not matriz or not matriz[0]:
        raise ValueError("La matriz esta vacia.")
    n_cols = len(matriz[0])
    for i, fila in enumerate(matriz):
        if len(fila) != n_cols:
            raise ValueError(
                f"Todas las filas deben tener el mismo numero de columnas. "
                f"La fila {i} tiene {len(fila)} columnas, se esperaban {n_cols}."
            )


def _calcular_geometria_cuadricula(filas: int, columnas: int):
    """Calcula el tamano de celda (cuadrada) y el origen para centrar
    la cuadricula dentro del area util de la pagina (descontando margenes)."""
    ancho_util = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    alto_util = PAGE_HEIGHT - MARGIN_TOP - MARGIN_BOTTOM

    cell = min(ancho_util / columnas, alto_util / filas)

    ancho_grid = cell * columnas
    alto_grid = cell * filas

    # Centrado dentro del area util
    x0 = MARGIN_LEFT + (ancho_util - ancho_grid) / 2
    y0 = MARGIN_BOTTOM + (alto_util - alto_grid) / 2

    return cell, x0, y0, ancho_grid, alto_grid


def _obtener_inicios_respuestas(
    matriz: Sequence[Sequence[bool]],
    fila: int,
    columna: int,
    min_letters_per_word: int,
) -> List[tuple[int, int, str, str]]:
    filas = len(matriz)
    columnas = len(matriz[0])

    if fila == 0 and columna == 0:
        candidates = [
            (fila, columna + 1, "right", "down"),
            (fila + 1, columna, "below", "right"),
        ]
    elif fila == 0:
        if columna == columnas - 1:
            candidates = [(fila + 1, columna, "below", "down")]
        else:
            candidates = [
                (fila, columna + 1, "right", "down"),
                (fila + 1, columna, "below", "down"),
            ]
    elif columna == 0:
        if fila == filas - 1:
            candidates = [(fila, columna + 1, "right", "right")]
        else:
            candidates = [
                (fila, columna + 1, "right", "right"),
                (fila + 1, columna, "below", "right"),
            ]
    elif fila == filas - 1 and columna == columnas - 1:
        candidates = []
    elif fila == filas - 1:
        candidates = [(fila, columna + 1, "right", "right")]
    elif columna == columnas - 1:
        candidates = [(fila + 1, columna, "below", "down")]
    else:
        candidates = [
            (fila, columna + 1, "right", "right"),
            (fila + 1, columna, "below", "down"),
        ]

    return [
        (start_row, start_column, entry_side, direction)
        for start_row, start_column, entry_side, direction in candidates
        if start_row < filas
        and start_column < columnas
        and not matriz[start_row][start_column]
        and _tiene_longitud_minima(
            matriz, start_row, start_column, direction, min_letters_per_word
        )
    ]


def _tiene_longitud_minima(
    matriz: Sequence[Sequence[bool]],
    fila: int,
    columna: int,
    direction: str,
    min_letters_per_word: int,
) -> bool:
    delta_fila, delta_columna = (1, 0) if direction == "down" else (0, 1)
    longitud = 0

    while (
        fila < len(matriz)
        and columna < len(matriz[0])
        and not matriz[fila][columna]
    ):
        longitud += 1
        fila += delta_fila
        columna += delta_columna

    return longitud >= min_letters_per_word


def _dibujar_flechas(c: canvas.Canvas, flechas: Sequence[tuple[str, str]],
                    x: float, y: float, cell: float) -> None:
    if not flechas:
        return

    c.setStrokeColor(COLOR_FLECHA)
    c.setFillColor(COLOR_FLECHA)
    c.setLineWidth(max(0.6, cell * 0.025))
    head_length = cell * 0.12
    head_half_width = cell * 0.08

    for entry_side, direction in flechas:
        center_x = x + cell * 0.5
        center_y = y + cell * 0.5
        arrow_head_length = head_length
        arrow_head_half_width = head_half_width

        if entry_side == "right" and direction == "down":
            arrow_head_length = cell * 0.06
            arrow_head_half_width = cell * 0.05
            bend_x = x + cell * 0.25
            bend_y = y + cell * (11 / 12)
            tip_x = bend_x
            tip_y = y + cell * (2 / 3)
            c.line(x, bend_y, bend_x, bend_y)
            c.line(bend_x, bend_y, tip_x, tip_y + arrow_head_length)
        elif entry_side == "below" and direction == "right":
            arrow_head_length = cell * 0.06
            arrow_head_half_width = cell * 0.05
            bend_x = x + cell * 0.125
            bend_y = y + cell * 0.75
            tip_x = x + cell * 0.375
            tip_y = bend_y
            c.line(bend_x, y + cell, bend_x, bend_y)
            c.line(bend_x, bend_y, tip_x - arrow_head_length, tip_y)
        elif direction == "right":
            arrow_head_length = cell * 0.06
            arrow_head_half_width = cell * 0.05
            tip_x = x + cell * 0.25
            tip_y = y + cell * (2 / 3)
            c.line(x, tip_y, tip_x - arrow_head_length, tip_y)
        else:
            arrow_head_length = cell * 0.06
            arrow_head_half_width = cell * 0.05
            tip_x = center_x
            tip_y = y + cell * 0.75
            c.line(center_x, y + cell, center_x, tip_y + arrow_head_length)

        path = c.beginPath()
        path.moveTo(tip_x, tip_y)
        if direction == "right":
            path.lineTo(tip_x - arrow_head_length, tip_y - arrow_head_half_width)
            path.lineTo(tip_x - arrow_head_length, tip_y + arrow_head_half_width)
        else:
            path.lineTo(tip_x - arrow_head_half_width, tip_y + arrow_head_length)
            path.lineTo(tip_x + arrow_head_half_width, tip_y + arrow_head_length)
        path.close()
        c.drawPath(path, stroke=0, fill=1)


def _escribir_texto_en_caja(c: canvas.Canvas, texto: str,
                            x: float, y: float, ancho: float, alto: float) -> None:
    """Escribe `texto` centrado dentro de la caja (x, y, ancho, alto), partido en lineas.

    Empieza con la letra mas grande y la va reduciendo hasta que el texto cabe,
    tanto de alto (todas las lineas) como de ancho (una palabra larga no se parte).
    """
    if not texto:
        return

    margen = ancho * 0.06
    ancho_util = ancho - 2 * margen
    alto_util = alto - 2 * margen

    tamano = DEFINICION_TAMANO_MAX
    while True:
        lineas = simpleSplit(texto, DEFINICION_FUENTE, tamano, ancho_util)
        alto_texto = len(lineas) * tamano * DEFINICION_INTERLINEADO
        ancho_texto = max(stringWidth(linea, DEFINICION_FUENTE, tamano) for linea in lineas)
        cabe = alto_texto <= alto_util and ancho_texto <= ancho_util
        if cabe or tamano <= DEFINICION_TAMANO_MIN:
            break
        tamano -= 0.25

    c.setFillColor(COLOR_TEXTO_DEFINICION)
    c.setFont(DEFINICION_FUENTE, tamano)

    # Centrado vertical: la primera linea va arriba del bloque de texto.
    interlineado = tamano * DEFINICION_INTERLINEADO
    y_linea = y + alto / 2 + alto_texto / 2 - tamano * 0.85
    for linea in lineas:
        c.drawCentredString(x + ancho / 2, y_linea, linea)
        y_linea -= interlineado


def _dibujar_definiciones(c: canvas.Canvas, textos: Sequence[str],
                          x: float, y: float, cell: float) -> None:
    """Escribe las definiciones de una casilla de definicion.

    Con una sola definicion, ocupa toda la casilla. Con dos, la de arriba es la
    de la respuesta que empieza a la derecha y la de abajo la de la respuesta
    que empieza debajo (el mismo orden que devuelve _obtener_inicios_respuestas),
    separadas por una linea horizontal.
    """
    if len(textos) == 1:
        _escribir_texto_en_caja(c, textos[0], x, y, cell, cell)
        return

    mitad = cell / 2
    _escribir_texto_en_caja(c, textos[0], x, y + mitad, cell, mitad)
    _escribir_texto_en_caja(c, textos[1], x, y, cell, mitad)

    c.setStrokeColor(COLOR_BORDE)
    c.setLineWidth(GROSOR_LINEA_SEPARACION)
    c.line(x, y + mitad, x + cell, y + mitad)


def _dibujar_numero_pagina(c: canvas.Canvas, numero_pagina: Optional[int],
                           total_paginas: Optional[int]) -> None:
    if not MOSTRAR_NUMERO_PAGINA or numero_pagina is None:
        return
    c.setFillColor(COLOR_BORDE)
    c.setFont(NUMERO_PAGINA_FUENTE, NUMERO_PAGINA_TAMANO_FUENTE)
    texto = str(numero_pagina)
    if total_paginas:
        texto = f"{numero_pagina} / {total_paginas}"
    c.drawCentredString(PAGE_WIDTH / 2, MARGIN_BOTTOM / 2, texto)


def _dibujar_pagina(c: canvas.Canvas, matriz: Sequence[Sequence[bool]],
                     numero_pagina: Optional[int], total_paginas: Optional[int],
                     min_letters_per_word: int,
                     definiciones: Optional[Definiciones] = None) -> None:
    """Dibuja la pagina de un autodefinido: cuadricula, definiciones y flechas."""
    _validar_matriz(matriz)
    filas = len(matriz)
    columnas = len(matriz[0])

    cell, x0, y0, ancho_grid, alto_grid = _calcular_geometria_cuadricula(filas, columnas)

    # 1. Para cada casilla de definicion: las respuestas que salen de ella
    #    (para las flechas) y, si se han pasado, los textos de sus definiciones.
    flechas_por_casilla = {}
    textos_por_definicion = {}
    for fila_idx, fila in enumerate(matriz):
        for col_idx, es_definicion in enumerate(fila):
            if not es_definicion:
                continue
            inicios = _obtener_inicios_respuestas(
                matriz, fila_idx, col_idx, min_letters_per_word
            )
            textos = []
            for start_row, start_column, entry_side, direction in inicios:
                posiciones = flechas_por_casilla.setdefault(
                    (start_row, start_column), []
                )
                flecha = (entry_side, direction)
                if flecha not in posiciones:
                    posiciones.append(flecha)

                if definiciones is not None:
                    textos.append(definiciones.get((start_row, start_column, direction), ""))

            if textos:
                textos_por_definicion[(fila_idx, col_idx)] = textos

    # 2. Celdas. y0 es el borde inferior de la cuadricula; dibujamos la fila 0
    #    (la superior de la matriz) arriba del todo, por eso invertimos el indice.
    #    Las casillas de definicion con texto van en gris claro para poder leerlo.
    for fila_idx, fila in enumerate(matriz):
        y_celda = y0 + alto_grid - (fila_idx + 1) * cell
        for col_idx, es_definicion in enumerate(fila):
            x_celda = x0 + col_idx * cell

            if not es_definicion:
                color_relleno = COLOR_RESPUESTA
            elif (fila_idx, col_idx) in textos_por_definicion:
                color_relleno = COLOR_DEFINICION_CON_TEXTO
            else:
                color_relleno = COLOR_DEFINICION

            c.setFillColor(color_relleno)
            c.setStrokeColor(COLOR_BORDE)
            c.setLineWidth(GROSOR_BORDE_CELDA)
            c.rect(x_celda, y_celda, cell, cell, fill=1, stroke=1)

    # 3. Textos de las definiciones
    for (fila, columna), textos in textos_por_definicion.items():
        x_celda = x0 + columna * cell
        y_celda = y0 + alto_grid - (fila + 1) * cell
        _dibujar_definiciones(c, textos, x_celda, y_celda, cell)

    # 4. Flechas en la primera casilla de cada respuesta
    for (fila, columna), flechas in flechas_por_casilla.items():
        x_flecha = x0 + columna*cell
        y_flecha = y0 + alto_grid - (fila + 1)*cell
        _dibujar_flechas(c, flechas, x_flecha, y_flecha, cell)

    # Borde exterior mas grueso para que la cuadricula destaque como bloque
    c.setStrokeColor(COLOR_BORDE)
    c.setLineWidth(GROSOR_BORDE_EXTERIOR)
    c.setFillColor(Color(0, 0, 0, alpha=0))
    c.rect(x0, y0, ancho_grid, alto_grid, fill=0, stroke=1)

    _dibujar_numero_pagina(c, numero_pagina, total_paginas)

    # Espacio reservado arriba (MARGIN_TOP) y esquinas queda libre para logo;
    # si se quiere anadir un logo, ver `dibujar_logo` mas abajo.


# ----------------------------------------------------------------------------
# Paginas de soluciones
# ----------------------------------------------------------------------------

def _dibujar_letras(c: canvas.Canvas, letras: Sequence[Sequence[Optional[str]]],
                    x0: float, y0: float, alto_grid: float, cell: float) -> None:
    """Escribe en mayusculas la letra de cada casilla de respuesta, centrada.
    Las casillas con None (definiciones) se dejan tal cual.
    """
    c.setFillColor(COLOR_LETRA)
    c.setFont(LETRA_FUENTE, cell * LETRA_TAMANO_RELATIVO)

    for fila_idx, fila in enumerate(letras):
        # Igual que con las celdas: la fila 0 de la matriz va arriba del todo.
        y_celda = y0 + alto_grid - (fila_idx + 1) * cell
        for col_idx, letra in enumerate(fila):
            if not letra:
                continue
            x_centro = x0 + (col_idx + 0.5) * cell
            y_base = y_celda + cell * LETRA_ALTURA_BASE
            c.drawCentredString(x_centro, y_base, letra.upper())


def _dibujar_solucion(c: canvas.Canvas, matriz: Sequence[Sequence[bool]],
                      letras: Sequence[Sequence[Optional[str]]],
                      x0: float, y0: float, cell: float, etiqueta: str) -> None:
    """Dibuja una cuadricula pequena con las letras de la solucion, sin
    definiciones ni flechas, y su numero encima. (x0, y0) es la esquina
    inferior izquierda de la cuadricula."""
    filas = len(matriz)
    columnas = len(matriz[0])
    ancho_grid = columnas * cell
    alto_grid = filas * cell

    for fila_idx, fila in enumerate(matriz):
        y_celda = y0 + alto_grid - (fila_idx + 1) * cell
        for col_idx, es_definicion in enumerate(fila):
            x_celda = x0 + col_idx * cell
            c.setFillColor(COLOR_DEFINICION if es_definicion else COLOR_RESPUESTA)
            c.setStrokeColor(COLOR_BORDE)
            c.setLineWidth(GROSOR_BORDE_SOLUCION)
            c.rect(x_celda, y_celda, cell, cell, fill=1, stroke=1)

    _dibujar_letras(c, letras, x0, y0, alto_grid, cell)

    c.setStrokeColor(COLOR_BORDE)
    c.setLineWidth(GROSOR_BORDE_EXTERIOR_SOLUCION)
    c.rect(x0, y0, ancho_grid, alto_grid, fill=0, stroke=1)

    c.setFillColor(COLOR_BORDE)
    c.setFont(SOLUCIONES_ETIQUETA_FUENTE, SOLUCIONES_ETIQUETA_TAMANO)
    c.drawCentredString(x0 + ancho_grid / 2, y0 + alto_grid + 1 * mm, etiqueta)


def _dibujar_pagina_soluciones(c: canvas.Canvas,
                               matrices: Sequence[Sequence[Sequence[bool]]],
                               letras: Sequence[Sequence[Sequence[Optional[str]]]],
                               etiquetas: Sequence[str],
                               numero_pagina: Optional[int],
                               total_paginas: Optional[int]) -> None:
    """Dibuja una pagina con hasta SOLUCIONES_COLUMNAS x SOLUCIONES_FILAS soluciones."""
    # Todas las soluciones se dibujan con el mismo tamano de celda, calculado
    # para la cuadricula mas grande.
    filas = max(len(matriz) for matriz in matrices)
    columnas = max(len(matriz[0]) for matriz in matrices)

    ancho_util = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    alto_util = PAGE_HEIGHT - MARGIN_TOP - MARGIN_BOTTOM

    # Tamano de celda maximo para que quepan todas las cuadriculas (con su
    # etiqueta encima y la separacion entre ellas).
    cell = min(
        (ancho_util - (SOLUCIONES_COLUMNAS - 1) * SOLUCIONES_SEPARACION)
        / (SOLUCIONES_COLUMNAS * columnas),
        (alto_util - SOLUCIONES_FILAS * SOLUCIONES_ALTO_ETIQUETA
         - (SOLUCIONES_FILAS - 1) * SOLUCIONES_SEPARACION)
        / (SOLUCIONES_FILAS * filas),
    )

    # Hueco que ocupa cada solucion: cuadricula + etiqueta encima
    ancho_hueco = columnas * cell
    alto_hueco = filas * cell + SOLUCIONES_ALTO_ETIQUETA

    # El bloque de todas las soluciones se centra en el area util
    ancho_bloque = SOLUCIONES_COLUMNAS * ancho_hueco + (SOLUCIONES_COLUMNAS - 1) * SOLUCIONES_SEPARACION
    alto_bloque = SOLUCIONES_FILAS * alto_hueco + (SOLUCIONES_FILAS - 1) * SOLUCIONES_SEPARACION
    x_bloque = MARGIN_LEFT + (ancho_util - ancho_bloque) / 2
    y_arriba_bloque = MARGIN_BOTTOM + alto_util - (alto_util - alto_bloque) / 2

    c.setFillColor(COLOR_BORDE)
    c.setFont(SOLUCIONES_TITULO_FUENTE, SOLUCIONES_TITULO_TAMANO)
    c.drawCentredString(PAGE_WIDTH / 2, PAGE_HEIGHT - MARGIN_TOP / 2, SOLUCIONES_TITULO)

    for i, (matriz, letras_matriz, etiqueta) in enumerate(zip(matrices, letras, etiquetas)):
        fila_hueco, columna_hueco = divmod(i, SOLUCIONES_COLUMNAS)
        x = x_bloque + columna_hueco * (ancho_hueco + SOLUCIONES_SEPARACION)
        y_arriba_hueco = y_arriba_bloque - fila_hueco * (alto_hueco + SOLUCIONES_SEPARACION)
        y_cuadricula = y_arriba_hueco - alto_hueco  # la etiqueta queda encima
        _dibujar_solucion(c, matriz, letras_matriz, x, y_cuadricula, cell, etiqueta)

    _dibujar_numero_pagina(c, numero_pagina, total_paginas)


def dibujar_logo(c: canvas.Canvas, ruta_imagen: str, ancho: float = 16 * mm,
                  esquina: str = "top-left") -> None:
    """Dibuja un logo en una esquina dentro del margen superior.
    Llamar ANTES de c.showPage() en la pagina deseada, o pasar
    `logo_path` a generar_pdf_autodefinidos para aplicarlo a todas."""
    from reportlab.lib.utils import ImageReader

    img = ImageReader(ruta_imagen)
    iw, ih = img.getSize()
    alto = ancho * ih / iw

    y = PAGE_HEIGHT - MARGIN_TOP / 2 - alto / 2
    if esquina == "top-left":
        x = MARGIN_LEFT
    else:  # top-right
        x = PAGE_WIDTH - MARGIN_RIGHT - ancho

    c.drawImage(img, x, y, width=ancho, height=alto, mask="auto")


# ----------------------------------------------------------------------------
# Funcion principal
# ----------------------------------------------------------------------------

def generar_pdf_autodefinidos(
    matrices: List[List[List[bool]]],
    ruta_salida: str,
    logo_path: Optional[str] = None,
    numeracion_inicial: int = 1,
    min_letters_per_word: int = 2,
    definiciones: Optional[List[Definiciones]] = None,
    letras: Optional[List[List[List[Optional[str]]]]] = None,
) -> None:
    """Genera un PDF con una pagina A5 vertical por cada matriz de la lista
    y, si se pasan las letras, las paginas de soluciones al final.

    Args:
        matrices: lista de autodefinidos; cada uno es una lista de listas de
                   bool (True = casilla de definicion, False = casilla de respuesta).
                   El numero de filas/columnas puede variar entre matrices.
        ruta_salida: ruta del archivo .pdf a generar.
        logo_path: ruta opcional a una imagen (PNG/JPG) para incluir en la
                   esquina superior de cada pagina.
        numeracion_inicial: numero desde el que empieza la numeracion de paginas.
        min_letters_per_word: longitud minima para que una respuesta tenga flecha.
        definiciones: opcional. Un diccionario por cada matriz con el texto de
                   cada definicion (ver `Definiciones` al principio del fichero).
                   Si no se pasa, las casillas de definicion salen vacias.
        letras: opcional. Una matriz de letras por cada matriz de `matrices`,
                con las mismas dimensiones (por ejemplo `FilledGrid.letters`
                de fill_grids), con None en las casillas de definicion. Si se
                pasa, se anaden al final las paginas de soluciones, con
                SOLUCIONES_POR_PAGINA cuadriculas por pagina.
    """
    if not matrices:
        raise ValueError("Debes proporcionar al menos una matriz.")
    if min_letters_per_word < 1:
        raise ValueError("min_letters_per_word debe ser al menos 1.")
    if definiciones is not None and len(definiciones) != len(matrices):
        raise ValueError(
            f"Hay {len(matrices)} matrices pero {len(definiciones)} diccionarios de definiciones."
        )
    if letras is not None and len(letras) != len(matrices):
        raise ValueError(
            f"Hay {len(matrices)} matrices pero {len(letras)} matrices de letras."
        )

    n_autodefinidos = len(matrices)
    n_paginas_soluciones = 0
    if letras is not None:
        n_paginas_soluciones = math.ceil(n_autodefinidos / SOLUCIONES_POR_PAGINA)
    total_paginas = n_autodefinidos + n_paginas_soluciones

    c = canvas.Canvas(ruta_salida, pagesize=A5)

    # Una pagina por autodefinido
    for i, matriz in enumerate(matrices):
        numero_pagina = numeracion_inicial + i
        definiciones_pagina = definiciones[i] if definiciones is not None else None
        _dibujar_pagina(
            c, matriz, numero_pagina, total_paginas, min_letters_per_word,
            definiciones_pagina,
        )
        if logo_path:
            dibujar_logo(c, logo_path)
        c.showPage()

    # Paginas de soluciones al final. Cada solucion lleva el numero de pagina
    # de su autodefinido.
    if letras is not None:
        etiquetas = [str(numeracion_inicial + i) for i in range(n_autodefinidos)]
        for pagina in range(n_paginas_soluciones):
            inicio = pagina * SOLUCIONES_POR_PAGINA
            fin = inicio + SOLUCIONES_POR_PAGINA
            numero_pagina = numeracion_inicial + n_autodefinidos + pagina
            _dibujar_pagina_soluciones(
                c, matrices[inicio:fin], letras[inicio:fin], etiquetas[inicio:fin],
                numero_pagina, total_paginas,
            )
            if logo_path:
                dibujar_logo(c, logo_path)
            c.showPage()

    c.save()


# ----------------------------------------------------------------------------
# Ejemplo de uso
# ----------------------------------------------------------------------------

if __name__ == "__main__":
    import random

    def generar_matriz_ejemplo(filas: int, columnas: int) -> List[List[bool]]:
        """Genera una matriz aleatoria solo para poder ver el resultado visual.
        Sustituye esto por tus matrices reales."""
        random.seed(42)
        return [[random.random() < 0.35 for _ in range(columnas)] for _ in range(filas)]

    matriz_ejemplo_1 = generar_matriz_ejemplo(11, 17)

    matriz_ejemplo_2 = [
        [True, False, False, True, False, False, True, False],
        [False, False, True, False, False, True, False, False],
        [True, False, False, False, True, False, False, True],
        [False, True, False, False, False, False, True, False],
        [False, False, True, False, True, False, False, False],
        [True, False, False, False, False, True, False, True],
    ]

    outputs_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs"
    )
    os.makedirs(outputs_dir, exist_ok=True)
    generar_pdf_autodefinidos(
        matrices=[matriz_ejemplo_1, matriz_ejemplo_2],
        ruta_salida=os.path.join(outputs_dir, "autodefinidos_ejemplo.pdf"),
    )
    print("PDF generado correctamente.")
