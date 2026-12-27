"""Crea local/qr_prueba.html con los QR de las canciones pendientes para
escanearlos desde el monitor. No se publica: contiene las respuestas.

Cada QR se vuelve a leer por programa antes de darlo por bueno.
"""
import html
import random
import sys

import cv2
import numpy as np

import comun

SALIDA = comun.RAIZ / "local" / "qr_prueba.html"
MARGEN = 4  # Módulos blancos que exige la norma alrededor del QR


def matriz_qr(texto):
    """Matriz booleana del QR (True = negro), sin margen."""
    ajustes = cv2.QRCodeEncoder.Params()
    ajustes.correction_level = cv2.QRCodeEncoder_CORRECT_LEVEL_M
    negro = cv2.QRCodeEncoder.create(ajustes).encode(texto) == 0
    filas, columnas = np.where(negro.any(1))[0], np.where(negro.any(0))[0]
    return negro[filas[0]:filas[-1] + 1, columnas[0]:columnas[-1] + 1]


def leer_qr(matriz, escala=8):
    imagen = np.where(np.pad(matriz, MARGEN), 0, 255).astype(np.uint8)
    imagen = cv2.resize(imagen, None, fx=escala, fy=escala, interpolation=cv2.INTER_NEAREST)
    return cv2.QRCodeDetector().detectAndDecode(imagen)[0]


def svg_qr(matriz):
    lado = len(matriz) + 2 * MARGEN
    trazo = "".join(f"M{x + MARGEN} {y + MARGEN}h1v1h-1z" for y, x in zip(*np.where(matriz)))
    return (f'<svg viewBox="0 0 {lado} {lado}" shape-rendering="crispEdges" role="img" aria-label="Código QR">'
            f'<rect width="{lado}" height="{lado}" fill="#fff"/><path d="{trazo}" fill="#000"/></svg>')


PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>QR de prueba</title>
<style>
body {{ margin: 0; padding: 2rem; background: #16131f; color: #f5f3ff; font: 1rem/1.5 system-ui, "Segoe UI", sans-serif; }}
header {{ max-width: 44rem; margin: 0 auto 2rem; }}
h1 {{ margin: 0 0 .5rem; font-size: 1.6rem; }}
.rejilla {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 3rem 2.5rem; max-width: 66rem; margin: 0 auto; }}
figure {{ margin: 0; text-align: center; }}
svg {{ width: 100%; max-width: 260px; border-radius: 10px; }}
summary {{ cursor: pointer; padding: .5rem; color: #b9b3d1; }}
</style></head><body>
<header><h1>QR de prueba</h1>
<p>Están en orden aleatorio. Escanea, adivina y despliega «Ver respuesta» para comprobar que suena la canción correcta.</p></header>
<div class="rejilla">
{fichas}
</div></body></html>
"""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    canciones = [c for c in comun.cargar()["canciones"] if c["estado"] == "pendiente"]
    random.shuffle(canciones)
    fichas = []
    for n, c in enumerate(canciones, 1):
        url = comun.url_qr(c["codigo"])
        matriz = matriz_qr(url)
        if leer_qr(matriz) != url:
            sys.exit(f"El QR de {c['codigo']} no se lee bien")
        respuesta = html.escape(f"{c['artista']} · {c['titulo']} · {c['anio']}")
        fichas.append(f"<figure>{svg_qr(matriz)}<figcaption>{n} · {c['codigo']}"
                      f"<details><summary>Ver respuesta</summary>{respuesta}</details></figcaption></figure>")
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(PAGINA.format(fichas="\n".join(fichas)), encoding="utf-8")
    print(f"{len(fichas)} QR generados y leídos correctamente: {SALIDA}")


if __name__ == "__main__":
    main()
