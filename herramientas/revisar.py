"""Comprueba que todas las canciones siguen sonando y repara los enlaces rotos.

    py herramientas/revisar.py               revisa, repara y publica los arreglos
    py herramientas/revisar.py --solo-mirar  revisa sin cambiar nada

Los códigos impresos no cambian nunca: solo cambian los enlaces a los que apuntan.
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import comun
import fuentes_musica as fm
import publicar

MARGEN_MS = 3000  # Un sustituto solo vale si dura lo mismo: así no se cuela otra versión


def sustituta(c, fichas):
    """La misma grabación en otro disco, o None si no hay ninguna segura."""
    buenas = [f for f in fm.candidatas(fichas, c["artista"], c["titulo"])
              if c.get("duracion_ms") and abs(f["duracion_ms"] - c["duracion_ms"]) <= MARGEN_MS]
    return fm.elegir(buenas, c.get("duracion_ms"))


def reparar_itunes(c):
    ficha = fm.itunes_por_id([c["itunes_id"]]).get(c["itunes_id"]) if c.get("itunes_id") else None
    if ficha and fm.audio_suena(ficha["preview"]):
        c["preview_url"] = ficha["preview"]
        return "enlace renovado"
    principal = fm.artista_principal(c["artista"])
    ficha = sustituta(c, fm.itunes_buscar(principal, c["titulo"])) or sustituta(c, fm.itunes_del_artista(principal))
    if ficha and fm.audio_suena(ficha["preview"]):
        c.update(itunes_id=ficha["id"], preview_url=ficha["preview"])
        return f"cambiada por la misma grabación en «{ficha['disco']}»"
    return None


def reparar_deezer(c):
    ficha = fm.deezer_pista(f"isrc:{c['isrc']}") if c.get("isrc") else None
    if not ficha or not fm.audio_suena(ficha["preview"]):
        ficha = sustituta(c, fm.deezer_buscar(fm.artista_principal(c["artista"]), c["titulo"]))
    if ficha and fm.audio_suena(ficha["preview"]):
        c["deezer_id"] = ficha["id"]
        return f"cambiada por la misma grabación en «{ficha['disco']}»"
    return None


def suena_deezer(c):
    ficha = fm.deezer_pista(c["deezer_id"]) if c.get("deezer_id") else None
    return fm.audio_suena(ficha and ficha["preview"])


def main():
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser(description="Revisa que todas las canciones sigan sonando.")
    p.add_argument("--solo-mirar", action="store_true", help="no cambia ni publica nada")
    a = p.parse_args()

    maestra = comun.cargar()
    canciones = maestra["canciones"]
    try:
        with ThreadPoolExecutor(6) as grupo:
            itunes = list(grupo.map(lambda c: fm.audio_suena(c.get("preview_url")), canciones))
            deezer = list(grupo.map(suena_deezer, canciones))
    except fm.FuenteCaida as e:
        sys.exit(f"No puedo revisar ahora: {e} no responde. No he cambiado nada.")

    # Si fallan todas a la vez, el problema es la conexión o el servicio, no los enlaces.
    if len(canciones) > 1 and not any(itunes) and not any(deezer):
        sys.exit("No suena ninguna: parece un problema de conexión. No he cambiado nada.")

    arregladas, sin_reserva, mudas = [], [], []
    for c, bien_i, bien_d in zip(canciones, itunes, deezer):
        nombre = f"{c['codigo']}  {c['artista']} | {c['titulo']}"
        for fuente, bien, reparar in (("iTunes", bien_i, reparar_itunes), ("Deezer", bien_d, reparar_deezer)):
            if bien:
                continue
            arreglo = None
            if not a.solo_mirar:
                try:
                    arreglo = reparar(c)
                except fm.FuenteCaida:
                    pass
            if arreglo:
                arregladas.append(f"{nombre}: {fuente}, {arreglo}")
                bien_i, bien_d = bien_i or fuente == "iTunes", bien_d or fuente == "Deezer"
        if not bien_i and not bien_d:
            mudas.append(nombre)
        elif not bien_i or not bien_d:
            sin_reserva.append(f"{nombre}: solo suena con {'iTunes' if bien_i else 'Deezer'}")

    print(f"Revisadas {len(canciones)} canciones.")
    for titulo, grupo in (("Reparadas", arregladas), ("Suenan, pero con una sola fuente", sin_reserva), ("NO SUENAN", mudas)):
        if grupo:
            print(f"{titulo} ({len(grupo)}):\n  " + "\n  ".join(grupo))
    if not arregladas and not sin_reserva and not mudas:
        print("Todas suenan con las dos fuentes.")

    if a.solo_mirar:
        return
    if arregladas:
        comun.guardar(maestra)
    if arregladas or publicar.datos_publicados() != json.loads(comun.PUBLICA.read_text(encoding="utf-8")):
        publicar.subir()
        print("Web actualizada. Los códigos impresos no han cambiado.")
    if mudas:
        sys.exit(1)


if __name__ == "__main__":
    main()
