"""Añade a la lista las canciones de local/propuesta.json. Solo después de que el usuario las confirme.

    py herramientas/anadir.py                        todas menos las duplicadas y las que no tienen audio
    py herramientas/anadir.py --quitar 2 5           sin la 2 ni la 5 (números de la tabla)
    py herramientas/anadir.py --anio 3=1987 4=2020   corrige años antes de añadir
    py herramientas/anadir.py --forzar 6             añade la 6 aunque parezca duplicada

Para cambiar títulos o artistas, edita antes local/propuesta.json.
"""
import argparse
import json
import re
import sys

import comun
from buscar import PROPUESTA, duplicada_de

CAMPOS = ("titulo", "artista", "anio", "origen_anio", "itunes_id", "preview_url", "deezer_id", "isrc", "duracion_ms")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Añade las canciones confirmadas de la propuesta.")
    p.add_argument("--quitar", nargs="+", type=int, default=[], metavar="N")
    p.add_argument("--anio", nargs="+", default=[], metavar="N=AÑO")
    p.add_argument("--forzar", nargs="+", type=int, default=[], metavar="N")
    a = p.parse_args()

    if not PROPUESTA.exists():
        sys.exit("No hay ninguna propuesta pendiente. Primero: py herramientas/buscar.py")
    fichas = json.loads(PROPUESTA.read_text(encoding="utf-8"))["canciones"]
    numeros = set(a.quitar) | set(a.forzar)
    for cambio in a.anio:
        m = re.fullmatch(r"(\d+)=((?:19|20)\d\d)", cambio)
        if not m:
            sys.exit(f"No entiendo «{cambio}». Ejemplo: --anio 3=1987")
        n, valor = int(m.group(1)), int(m.group(2))
        numeros.add(n)
        if 1 <= n <= len(fichas):
            fichas[n - 1].update(anio=valor, origen_anio="usuario")
    fuera = [n for n in numeros if not 1 <= n <= len(fichas)]
    if fuera:
        sys.exit(f"La propuesta no tiene estos números: {fuera}")

    maestra = comun.cargar()
    nuevas, saltadas = [], []
    for n, f in enumerate(fichas, 1):
        if n in a.quitar:
            motivo = "quitada"
        elif not f.get("itunes_id") and not f.get("deezer_id"):
            motivo = f["duplicada"] or "sin audio"
        elif n not in a.forzar and (f["duplicada"] or duplicada_de(f, maestra["canciones"])):
            motivo = f["duplicada"] or "duplicada"
        elif not f["anio"]:
            motivo = "sin año: indícalo con --anio"
        else:
            cancion = {"codigo": comun.codigo_nuevo(maestra)} | {k: f.get(k) for k in CAMPOS} | {"estado": "pendiente", "notas": ""}
            maestra["canciones"].append(cancion)
            nuevas.append(cancion)
            continue
        saltadas.append(f"{n}. {f['artista']} | {f['titulo']}: {motivo}")

    if nuevas:
        comun.guardar(maestra)
        PROPUESTA.replace(PROPUESTA.with_name("propuesta_aplicada.json"))
    print(f"Añadidas {len(nuevas)}:")
    for c in nuevas:
        print(f"  {c['codigo']}  {c['anio']}  {c['artista']} | {c['titulo']}")
    if saltadas:
        print("No añadidas:\n  " + "\n  ".join(saltadas))
    if nuevas:
        print("Ahora: py herramientas/publicar.py " + " ".join(c["codigo"] for c in nuevas))


if __name__ == "__main__":
    main()
