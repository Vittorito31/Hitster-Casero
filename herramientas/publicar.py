"""Publica web/datos.json y comprueba que las canciones suenan en la web.

    py herramientas/publicar.py             publica y comprueba las pendientes
    py herramientas/publicar.py ABCDE ...   publica y comprueba esos códigos

Solo sube web/datos.json. El resto de cambios del proyecto se suben aparte.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

import comun
import fuentes_musica as fm

ESPERA_MAXIMA = 300
# Git y GitHub CLI pueden no estar en el PATH de una sesión abierta antes de instalarlos.
os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), r"C:\Program Files\Git\cmd", r"C:\Program Files\GitHub CLI"])


def git(*orden):
    r = subprocess.run(["git", *orden], cwd=comun.RAIZ, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(f"Ha fallado «git {' '.join(orden)}»:\n{r.stderr or r.stdout}")
    return r.stdout.strip()


def datos_publicados():
    peticion = urllib.request.Request(f"{comun.BASE_QR}datos.json?t={time.time_ns()}", headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(peticion, timeout=20) as r:
        return json.loads(r.read())


def subir():
    """Sube datos.json si ha cambiado y espera a que la web lo sirva. Devuelve los datos publicados."""
    if git("status", "--porcelain", "--", "web/datos.json"):
        git("add", "web/datos.json")
        # El mensaje es público: nunca lleva títulos ni artistas.
        git("commit", "-m", "Actualiza los datos de las tarjetas", "--", "web/datos.json")
    git("push")
    locales = json.loads(comun.PUBLICA.read_text(encoding="utf-8"))
    limite = time.monotonic() + ESPERA_MAXIMA
    while True:
        try:
            publicados = datos_publicados()
            if publicados == locales:
                return publicados
        except (OSError, ValueError):
            pass
        if time.monotonic() > limite:
            sys.exit("La web sigue sin mostrar los datos nuevos después de 5 minutos. Mira la pestaña Actions del repositorio.")
        time.sleep(6)


def fuentes_que_suenan(ficha):
    """Comprueba el audio con los mismos datos que usa la web."""
    deezer = fm.deezer_pista(ficha["d"]) if ficha.get("d") else None
    return {"iTunes": fm.audio_suena(ficha.get("p")), "Deezer": fm.audio_suena(deezer and deezer["preview"])}


def main():
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    canciones = comun.cargar()["canciones"]
    pedidos = sys.argv[1:] or [c["codigo"] for c in canciones if c["estado"] == "pendiente"]
    desconocidos = set(pedidos) - {c["codigo"] for c in canciones}
    if desconocidos:
        sys.exit(f"No existen estos códigos: {', '.join(sorted(desconocidos))}")

    publicados = subir()
    print(f"Web actualizada: {len(publicados)} canciones.")
    mudas = 0
    for codigo in pedidos:
        suenan = fuentes_que_suenan(publicados[codigo])
        mudas += not any(suenan.values())
        print(f"  {codigo}  " + "  ".join(f"{n}: {'suena' if s else 'NO'}" for n, s in suenan.items()))
    if mudas:
        sys.exit(f"{mudas} canción(es) no suenan. Prueba: py herramientas/revisar.py")
    print("Todas suenan.")


if __name__ == "__main__":
    main()
