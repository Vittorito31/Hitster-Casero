"""Genera el PDF A4 a doble cara con las tarjetas y lo comprueba antes de darlo por bueno.

    py herramientas/tarjetas.py                 tarjetas pendientes
    py herramientas/tarjetas.py --ahorro        cara A en blanco, solo con el QR
    py herramientas/tarjetas.py --codigos A B   solo esas tarjetas
    py herramientas/tarjetas.py --calibracion   hoja para medir el desfase de la impresora
    py herramientas/tarjetas.py --ajuste X Y    guarda el desplazamiento de la cara B en mm

Se imprime a tamaño real (100 %), a doble cara y con volteo por el borde largo.
"""
import argparse
import json
import random
import sys
from collections import Counter
from datetime import datetime

import cv2
import numpy as np
import pymupdf
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

import comun
from qr import MARGEN, leer_imagen, matriz_qr

LOCAL = comun.RAIZ / "local"
AJUSTES = comun.RAIZ / "ajustes.json"
FUENTES = comun.RAIZ / "herramientas" / "fuentes"

# Medidas en mm
ANCHO, ALTO = 210, 297
LADO = 65
COLUMNAS, FILAS = 3, 4
POR_HOJA = COLUMNAS * FILAS
X0, Y0 = (ANCHO - COLUMNAS * LADO) / 2, (ALTO - FILAS * LADO) / 2
SANGRE = 1.5            # El color sobresale por el borde exterior para que el corte no deje blanco
MARCA = (2, 5)          # Inicio y fin de las marcas de corte, desde la rejilla
LADO_QR = 26            # Solo el código, sin contar el margen blanco
LADO_QR_MINIMO = 25
AIRE = 5                # Margen interior del texto de la cara B

NEGRO = HexColor("#000000")
TINTA = HexColor("#121016")
NEON = ["#ff2d95", "#ffc53d", "#22d3ee", "#7dff6b", "#a66bff"]
# (radio, color, arcos en grados). Igual en todas las tarjetas: así no se reconocen por el dibujo.
ANILLOS = [
    (23.3, 2, [(20, 150), (185, 330)]),
    (24.7, 0, [(60, 175), (240, 385)]),
    (26.1, 1, [(-30, 80), (130, 170), (200, 300)]),
    (27.5, 3, [(100, 225), (290, 420)]),
    (28.9, 4, [(10, 50), (95, 200), (262, 340)]),
    (30.3, 0, [(140, 185), (225, 390)]),
]
# Degradados claros para que el texto oscuro se lea bien.
FONDOS = [
    ("#f9a23b", "#ffd15c"), ("#f0447f", "#ff86a6"), ("#ff6458", "#ff9f73"), ("#a77bff", "#d3a6ff"), ("#3cc9c4", "#8fe8dc"),
    ("#35a7f2", "#7fd0ff"), ("#5ccb5f", "#b5e86b"), ("#f48fd0", "#ffc1e3"), ("#c3d936", "#edf07a"), ("#ff8a3c", "#ffb86b"),
]


def registrar_fuentes():
    for nombre in ("Exo2-Black", "Exo2-SemiBold", "Exo2-Medium", "Exo2-MediumItalic"):
        pdfmetrics.registerFont(TTFont(nombre, str(FUENTES / f"{nombre}.ttf")))


def leer_ajuste():
    if not AJUSTES.exists():
        return 0.0, 0.0
    a = json.loads(AJUSTES.read_text(encoding="utf-8"))
    return a["x_mm"], a["y_mm"]


def celda(indice, reverso):
    """Esquina inferior izquierda de la tarjeta. El reverso va reflejado en columnas."""
    fila, columna = divmod(indice, COLUMNAS)
    if reverso:
        columna = COLUMNAS - 1 - columna
    return X0 + columna * LADO, Y0 + (FILAS - 1 - fila) * LADO


def asignar_colores(maestra):
    """Al azar entre los menos usados: no da pistas del año. Se guarda para no cambiar al reimprimir."""
    usos = Counter({n: 0 for n in range(len(FONDOS))})
    usos.update(c["color"] for c in maestra["canciones"] if "color" in c)
    nuevas = [c for c in maestra["canciones"] if "color" not in c]
    for c in nuevas:
        minimo = min(usos.values())
        c["color"] = random.choice([n for n, veces in usos.items() if veces == minimo])
        usos[c["color"]] += 1
    return bool(nuevas)


# ---------- Texto ----------

def repartir(palabras, n, ancho_de):
    """Reparte las palabras en n líneas de modo que la más larga sea lo más corta posible."""
    if n == 1 or len(palabras) <= 1:
        return [" ".join(palabras)]
    opciones = []
    for corte in range(1, len(palabras) - n + 2):
        lineas = [" ".join(palabras[:corte])] + repartir(palabras[corte:], n - 1, ancho_de)
        opciones.append((max(map(ancho_de, lineas)), lineas))
    return min(opciones, key=lambda o: o[0])[1]


def ajustar(texto, fuente, ancho, alto):
    """Mayor cuerpo que cabe, prefiriendo pocas líneas. Devuelve (cuerpo, líneas)."""
    faltan = {c for c in texto if ord(c) not in pdfmetrics.getFont(fuente).face.charToGlyph}
    if faltan:
        raise ValueError(f"La tipografía no tiene estos caracteres: {' '.join(sorted(faltan))} (en «{texto}»)")
    palabras = texto.split()
    for lineas_max, minimo in ((1, 12.5), (2, 10.5), (3, 8), (4, 6)):
        if lineas_max > len(palabras):
            continue
        for medio_punto in range(28, int(minimo * 2) - 1, -1):
            cuerpo = medio_punto / 2
            ancho_de = lambda t: pdfmetrics.stringWidth(t, fuente, cuerpo) / mm
            lineas = repartir(palabras, lineas_max, ancho_de)
            if max(map(ancho_de, lineas)) <= ancho and lineas_max * cuerpo * 1.18 / mm <= alto:
                return cuerpo, lineas
    cuerpo = 12.0
    while pdfmetrics.stringWidth(texto, fuente, cuerpo) / mm > ancho:
        cuerpo -= 0.25
        if cuerpo < 5:
            raise ValueError(f"El texto es demasiado largo para la tarjeta: «{texto}»")
    return cuerpo, [texto]


def escribir_bloque(pdf, texto, fuente, x, y, alto, arriba):
    """Texto centrado en x, pegado al borde superior (arriba=True) o al inferior del bloque."""
    cuerpo, lineas = ajustar(texto, fuente, LADO - 2 * AIRE, alto)
    salto = cuerpo * 1.18
    pdf.setFont(fuente, cuerpo)
    base = (y + alto) * mm - cuerpo * 0.8 if arriba else y * mm + cuerpo * 0.25 + salto * (len(lineas) - 1)
    for n, linea in enumerate(lineas):
        pdf.drawCentredString(x * mm, base - n * salto, linea)


# ---------- Caras ----------

def rectangulo_con_sangre(x, y, ocupadas):
    """La tarjeta más la sangre en los lados donde no hay otra tarjeta pegada."""
    izq, der, aba, arr = (0 if vecina in ocupadas else SANGRE
                          for vecina in ((x - LADO, y), (x + LADO, y), (x, y - LADO), (x, y + LADO)))
    return (x - izq) * mm, (y - aba) * mm, (LADO + izq + der) * mm, (LADO + aba + arr) * mm


def fondo_negro(pdf, celdas):
    """Con sangre por todos los lados: al solaparse no quedan rendijas entre tarjetas."""
    pdf.setFillColor(NEGRO)
    for x, y in celdas:
        pdf.rect(*rectangulo_con_sangre(x, y, ()), stroke=0, fill=1)


def cara_a(pdf, x, y, codigo, ahorro):
    cx, cy = x + LADO / 2, y + LADO / 2
    if not ahorro:
        pdf.setLineCap(1)
        for halo, grosor in ((0.3, 0.95), (1, 0.38)):
            pdf.setLineWidth(grosor * mm)
            for radio, color, arcos in ANILLOS:
                pdf.setStrokeColor(HexColor(NEON[color]), alpha=halo)
                for desde, hasta in arcos:
                    pdf.arc((cx - radio) * mm, (cy - radio) * mm, (cx + radio) * mm, (cy + radio) * mm, desde, hasta - desde)
        pdf.setStrokeAlpha(1)

    matriz = matriz_qr(comun.url_qr(codigo))
    n = len(matriz)
    modulo = LADO_QR / n
    lado = LADO_QR + 2 * MARGEN * modulo
    pdf.setFillColor(HexColor("#ffffff"))
    pdf.roundRect((cx - lado / 2) * mm, (cy - lado / 2) * mm, lado * mm, lado * mm, 1.6 * mm, stroke=0, fill=1)
    pdf.setFillColor(HexColor("#000000"))
    trazo = pdf.beginPath()
    for fila, columna in zip(*np.where(matriz)):
        trazo.rect((cx - LADO_QR / 2 + columna * modulo) * mm, (cy + LADO_QR / 2 - (fila + 1) * modulo) * mm, modulo * mm, modulo * mm)
    pdf.drawPath(trazo, stroke=0, fill=1)


def cara_b(pdf, x, y, cancion, ocupadas):
    caja = rectangulo_con_sangre(x, y, ocupadas)
    pdf.saveState()
    recorte = pdf.beginPath()
    recorte.rect(*caja)
    pdf.clipPath(recorte, stroke=0, fill=0)
    pdf.linearGradient(caja[0], caja[1], caja[0] + caja[2], caja[1] + caja[3], [HexColor(c) for c in FONDOS[cancion["color"]]], extend=True)
    pdf.restoreState()

    cx = x + LADO / 2
    pdf.setFillColor(TINTA)
    escribir_bloque(pdf, cancion["artista"], "Exo2-SemiBold", cx, y + LADO - AIRE - 16, 16, arriba=True)
    escribir_bloque(pdf, cancion["titulo"], "Exo2-MediumItalic", cx, y + AIRE, 16, arriba=False)
    cuerpo = 52 * mm / pdfmetrics.stringWidth("2000", "Exo2-Black", 1)
    pdf.setFont("Exo2-Black", cuerpo)
    pdf.drawCentredString(cx * mm, (y + LADO / 2) * mm - cuerpo * 0.35, str(cancion["anio"]))


def marcas_de_corte(pdf, interiores):
    pdf.setLineCap(0)
    pdf.setLineWidth(0.25)
    pdf.setStrokeColor(HexColor("#000000"))
    x1, y1 = X0 + COLUMNAS * LADO, Y0 + FILAS * LADO
    verticales = [X0 + i * LADO for i in range(COLUMNAS + 1)]
    horizontales = [Y0 + i * LADO for i in range(FILAS + 1)]
    desde, hasta = MARCA
    for x in verticales:
        pdf.line(x * mm, (Y0 - desde) * mm, x * mm, (Y0 - hasta) * mm)
        pdf.line(x * mm, (y1 + desde) * mm, x * mm, (y1 + hasta) * mm)
    for y in horizontales:
        pdf.line((X0 - desde) * mm, y * mm, (X0 - hasta) * mm, y * mm)
        pdf.line((x1 + desde) * mm, y * mm, (x1 + hasta) * mm, y * mm)
    if interiores:  # Crucecitas en las esquinas de las tarjetas, para no perder la guía al cortar en tiras
        pdf.setStrokeColor(HexColor("#8a8a8a"))
        for x in verticales:
            for y in horizontales:
                pdf.line((x - 1.2) * mm, y * mm, (x + 1.2) * mm, y * mm)
                pdf.line(x * mm, (y - 1.2) * mm, x * mm, (y + 1.2) * mm)


def lienzo(ruta, titulo):
    pdf = Canvas(str(ruta), pagesize=(ANCHO * mm, ALTO * mm))
    pdf.setTitle(titulo)
    pdf.setViewerPreference("PrintScaling", "None")
    pdf.setViewerPreference("Duplex", "DuplexFlipLongEdge")
    return pdf


def generar(canciones, ruta, ahorro, ajuste):
    pdf = lienzo(ruta, "Tarjetas")
    # Qué tarjetas lleva y con qué texto, para marcarlas después como impresas (lista.py)
    pdf.setKeywords(" ".join(f"{c['codigo']}:{comun.huella(c)}" for c in canciones))
    for inicio in range(0, len(canciones), POR_HOJA):
        hoja = canciones[inicio:inicio + POR_HOJA]
        if not ahorro:
            fondo_negro(pdf, [celda(i, reverso=False) for i in range(len(hoja))])
        for i, c in enumerate(hoja):
            cara_a(pdf, *celda(i, reverso=False), c["codigo"], ahorro)
        marcas_de_corte(pdf, interiores=True)
        pdf.showPage()
        pdf.translate(ajuste[0] * mm, ajuste[1] * mm)
        ocupadas = {celda(i, reverso=True) for i in range(len(hoja))}
        for i, c in enumerate(hoja):
            cara_b(pdf, *celda(i, reverso=True), c, ocupadas)
        marcas_de_corte(pdf, interiores=False)
        pdf.showPage()
    pdf.save()


# ---------- Comprobación ----------

def comprobar(ruta, canciones, ajuste, ppp=300):
    """Convierte el PDF en imagen, lee cada QR y mira qué texto queda físicamente detrás."""
    por_url = {comun.url_qr(c["codigo"]): c for c in canciones}
    fallos, leidas = [], set()
    escala = 72 / 25.4
    with pymupdf.open(ruta) as doc:
        if doc.page_count != 2 * -(-len(canciones) // POR_HOJA):
            fallos.append(f"El PDF tiene {doc.page_count} páginas")
        for numero in range(0, doc.page_count, 2):
            pix = doc[numero].get_pixmap(dpi=ppp, colorspace=pymupdf.csGRAY)
            imagen = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.stride)[:, :pix.w]
            en_hoja = min(POR_HOJA, len(canciones) - numero // 2 * POR_HOJA)
            for i in range(POR_HOJA):
                fila, columna = divmod(i, COLUMNAS)
                x, y = X0 + columna * LADO, Y0 + fila * LADO  # y desde arriba, como en la imagen
                px = lambda v: round(v / 25.4 * ppp)
                texto, lado = leer_imagen(cv2.copyMakeBorder(imagen[px(y):px(y + LADO), px(x):px(x + LADO)].copy(), 40, 40, 40, 40, cv2.BORDER_REPLICATE))
                # Al girar la hoja por el borde largo, lo que está en x pasa a estar en ANCHO - x.
                xb, yb = ANCHO - x - LADO + ajuste[0], y - ajuste[1]
                caja = pymupdf.Rect(xb * escala, yb * escala, (xb + LADO) * escala, (yb + LADO) * escala)
                detras = " ".join(doc[numero + 1].get_text("text", clip=caja, sort=True).split())
                lugar = f"hoja {numero // 2 + 1}, fila {fila + 1}, columna {columna + 1}"
                if i >= en_hoja:
                    if texto or detras:
                        fallos.append(f"{lugar}: debería estar vacía")
                    continue
                cancion = por_url.get(texto)
                if cancion is None:
                    fallos.append(f"{lugar}: QR ilegible o desconocido ({texto!r})")
                    continue
                esperado = " ".join(f"{cancion['artista']} {cancion['anio']} {cancion['titulo']}".split())
                if detras != esperado:
                    fallos.append(f"{lugar}: detrás pone «{detras}» y debería poner «{esperado}»")
                milimetros = lado / ppp * 25.4
                if milimetros < LADO_QR_MINIMO:
                    fallos.append(f"{lugar}: el QR mide {milimetros:.1f} mm")
                leidas.add(texto)
    fallos += [f"Falta la tarjeta {u}" for u in por_url.keys() - leidas]
    return fallos


# ---------- Calibración ----------

def generar_calibracion(ruta, ajuste):
    pdf = lienzo(ruta, "Calibración")
    puntos = [(105, 140)] + [(x, y) for x in (35, 175) for y in (45, 235)]
    negro, gris = HexColor("#000000"), HexColor("#9a9a9a")

    def texto(x, y, cadena, cuerpo=10, fuente="Exo2-Medium"):
        pdf.setFillColor(negro)
        pdf.setFont(fuente, cuerpo)
        pdf.drawCentredString(x * mm, y * mm, cadena)

    # Cara A: dianas y reglas de 100 mm
    texto(ANCHO / 2, 275, "CARA A · arriba", 15, "Exo2-SemiBold")
    texto(ANCHO / 2, 268, "1. Mide las dos reglas: si no dan 100 mm justos, imprime a tamaño real (100 %).")
    texto(ANCHO / 2, 262, "2. Pincha con un alfiler el centro de cada diana y da la vuelta a la hoja.")
    pdf.setStrokeColor(negro)
    for x, y in puntos:
        pdf.setLineWidth(0.3)
        pdf.circle(x * mm, y * mm, 4 * mm)
        pdf.line((x - 6) * mm, y * mm, (x + 6) * mm, y * mm)
        pdf.line(x * mm, (y - 6) * mm, x * mm, (y + 6) * mm)
    pdf.setLineWidth(0.4)
    for i in range(101):
        largo = 5 if i % 10 == 0 else 3 if i % 5 == 0 else 1.8
        pdf.line((55 + i) * mm, 200 * mm, (55 + i) * mm, (200 + largo) * mm)
        pdf.line(75 * mm, (80 + i) * mm, (75 + largo) * mm, (80 + i) * mm)
    pdf.line(55 * mm, 200 * mm, 155 * mm, 200 * mm)
    pdf.line(75 * mm, 80 * mm, 75 * mm, 180 * mm)
    texto(105, 194, "100 mm")
    texto(66, 129, "100 mm")
    pdf.showPage()

    # Cara B: escalas centradas en el mismo punto físico
    pdf.translate(ajuste[0] * mm, ajuste[1] * mm)
    texto(ANCHO / 2, 275, "CARA B · arriba", 15, "Exo2-SemiBold")
    texto(ANCHO / 2, 268, "Si «arriba» no coincide con el de la cara A, cambia la impresora a volteo por el borde largo.")
    texto(ANCHO / 2, 262, "3. Mira dónde ha salido el agujero en cada escala. Cada cuadro es 1 mm.")
    texto(ANCHO / 2, 256, "Derecha = X positiva. Arriba = Y positiva. Usa la media de las cinco dianas.")
    texto(ANCHO / 2, 22, f"Ajuste ya aplicado en esta hoja: X = {ajuste[0]:+.1f} mm, Y = {ajuste[1]:+.1f} mm. Suma lo que leas a estos valores.")
    for x, y in puntos:
        x = ANCHO - x
        pdf.setStrokeColor(gris)
        pdf.setLineWidth(0.15)
        for d in range(-5, 6):
            pdf.line((x + d) * mm, (y - 5) * mm, (x + d) * mm, (y + 5) * mm)
            pdf.line((x - 5) * mm, (y + d) * mm, (x + 5) * mm, (y + d) * mm)
        pdf.setStrokeColor(negro)
        pdf.setLineWidth(0.5)
        pdf.line((x - 6) * mm, y * mm, (x + 6) * mm, y * mm)
        pdf.line(x * mm, (y - 6) * mm, x * mm, (y + 6) * mm)
        texto(x, y + 7, "Y +5", 7)
        texto(x, y - 9, "Y -5", 7)
        texto(x + 10, y - 0.9, "X +5", 7)
        texto(x - 10, y - 0.9, "X -5", 7)
    pdf.showPage()
    pdf.save()


# ---------- Orden ----------

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Genera el PDF de tarjetas a doble cara.")
    p.add_argument("--ahorro", action="store_true", help="cara A en blanco, solo con el QR")
    p.add_argument("--codigos", nargs="+", metavar="CODIGO", help="solo estas tarjetas, aunque ya estén impresas")
    p.add_argument("--calibracion", action="store_true", help="genera la hoja de calibración")
    p.add_argument("--ajuste", nargs=2, type=float, metavar=("X", "Y"), help="guarda el desplazamiento de la cara B en mm")
    a = p.parse_args()

    registrar_fuentes()
    LOCAL.mkdir(exist_ok=True)
    if a.ajuste:
        if max(map(abs, a.ajuste)) > 5:
            sys.exit("El ajuste no puede pasar de 5 mm: revisa antes la escala y el volteo.")
        AJUSTES.write_text(json.dumps({"x_mm": a.ajuste[0], "y_mm": a.ajuste[1]}) + "\n", encoding="utf-8")
    ajuste = leer_ajuste()

    if a.calibracion:
        ruta = LOCAL / "calibracion.pdf"
        generar_calibracion(ruta, ajuste)
        print(f"Hoja de calibración: {ruta}")
        return

    maestra = comun.cargar()
    if asignar_colores(maestra):
        comun.guardar(maestra)
    todas = maestra["canciones"]
    if a.codigos:
        canciones = [c for c in todas if c["codigo"] in a.codigos]
        desconocidos = set(a.codigos) - {c["codigo"] for c in canciones}
        if desconocidos:
            sys.exit(f"No existen estos códigos: {', '.join(sorted(desconocidos))}")
    else:
        canciones = [c for c in todas if c["estado"] == "pendiente"]
    if not canciones:
        sys.exit("No hay tarjetas pendientes.")

    ruta = LOCAL / f"tarjetas_{datetime.now():%Y-%m-%d_%H%M%S}{'_ahorro' if a.ahorro else ''}.pdf"
    generar(canciones, ruta, a.ahorro, ajuste)
    fallos = comprobar(ruta, canciones, ajuste)
    if fallos:
        ruta.unlink()
        sys.exit("PDF descartado, no ha pasado la comprobación:\n  " + "\n  ".join(fallos))

    hojas = -(-len(canciones) // POR_HOJA)
    huecos = hojas * POR_HOJA - len(canciones)
    print(f"{ruta}\n{len(canciones)} tarjetas en {hojas} hoja(s). Todos los QR leídos y con su respuesta detrás.")
    print(f"Ajuste de la cara B: X = {ajuste[0]:+.1f} mm, Y = {ajuste[1]:+.1f} mm")
    if huecos:
        print(f"AVISO: la última hoja queda incompleta, con {huecos} hueco(s).")


if __name__ == "__main__":
    main()
