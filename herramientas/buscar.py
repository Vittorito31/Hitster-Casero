"""Busca canciones nuevas y prepara una propuesta. No añade nada a la lista.

    py herramientas/buscar.py --archivo local/entrada.txt
    py herramientas/buscar.py "Artista | Título" https://open.spotify.com/track/...

Cada línea es «Artista | Título», un enlace de canción de Spotify o un enlace de lista pública.
Para pedir a propósito un directo o un remix, ponlo en el título: «Artista | Título (Live)».

Deja el resultado en local/propuesta.json y lo muestra en una tabla.
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import comun
import fuentes_musica as fm

PROPUESTA = comun.RAIZ / "local" / "propuesta.json"


def leer_entrada(lineas):
    """Convierte las líneas en peticiones. Devuelve (peticiones, avisos)."""
    peticiones, avisos = [], []
    for linea in lineas:
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        try:
            if "spotify" in linea or "spoti.fi" in linea:
                canciones, aviso = fm.spotify(linea)
                peticiones += [c | {"origen": "spotify"} for c in canciones]
                if aviso:
                    avisos.append(aviso)
            elif "|" in linea:
                artista, titulo = (p.strip() for p in linea.split("|", 1))
                peticiones.append({"artista": artista, "titulo": titulo, "duracion_ms": 0, "anio": None, "origen": "texto"})
            else:
                avisos.append(f"No entiendo esta línea, falta « | » entre artista y título: {linea}")
        except (ValueError, fm.FuenteCaida, OSError) as e:
            avisos.append(str(e))
    return peticiones, avisos


def misma_cancion(a, b):
    return (fm.parecido_titulo(a["titulo"], b["titulo"]) >= 0.92 and fm.parecido_artista(a["artista"], b["artista"]) >= 0.85
            and bool(fm.otra_version(a["titulo"])) == bool(fm.otra_version(b["titulo"])))


def duplicada_de(ficha, lista):
    for c in lista:
        for campo in ("itunes_id", "deezer_id", "isrc"):
            if ficha.get(campo) and ficha[campo] == c.get(campo):
                return c
        if misma_cancion(ficha, c):
            return c
    return None


def decidir_anio(anios):
    """Manda el año más antiguo entre single y disco. Devuelve (año, fuente, dudas).

    MusicBrainz y Wikipedia son las fiables. iTunes y Spotify dan a menudo la fecha de una reedición,
    así que solo cuentan para confirmar o si son anteriores.
    """
    fiables = {n: anios[n] for n in ("MusicBrainz", "Wikipedia") if anios.get(n)}
    tiendas = {n: anios[n] for n in ("iTunes", "Spotify") if anios.get(n)}
    if not fiables:
        if not tiendas:
            return None, "", ["ninguna fuente da el año"]
        a = min(tiendas.values())
        return a, " y ".join(n for n, v in tiendas.items() if v == a), ["año sin contrastar: solo lo da la tienda, puede ser una reedición"]
    a = min(fiables.values())
    fuente = " y ".join(n for n, v in {**fiables, **tiendas}.items() if v == a)
    dudas = []
    if len(set(fiables.values())) > 1:
        dudas.append("los años no coinciden: " + ", ".join(f"{n} {v}" for n, v in fiables.items()))
    elif len(fiables) == 1 and a not in tiendas.values():
        dudas.append("año sin contrastar: solo lo da " + fuente + "".join(f"; {n} dice {v}" for n, v in tiendas.items()))
    antes = {n: v for n, v in tiendas.items() if v < a}
    if antes:
        dudas.append("hay una fecha anterior: " + ", ".join(f"{n} {v}" for n, v in antes.items()))
    return a, fuente, dudas


def varias_grabaciones(fichas):
    """Duraciones muy distintas y repetidas: suele indicar que el artista regrabó la canción."""
    grupos = []
    for d in sorted(f["duracion_ms"] for f in fichas if f["duracion_ms"]):
        if grupos and d - grupos[-1][-1] <= 3000:
            grupos[-1].append(d)
        else:
            grupos.append([d])
    return [comun.mmss(g[len(g) // 2]) for g in grupos if len(g) >= 3]


def investigar(p):
    """Busca audio y año de una petición."""
    artista, titulo = p["artista"], p["titulo"]
    dudas, anios, caidas = [], {"Spotify": p["anio"]}, []

    def consultar(nombre, funcion, *args, vacio=None):
        try:
            return funcion(*args)
        except fm.FuenteCaida:
            if nombre not in caidas:
                caidas.append(nombre)
            return vacio

    pedida = fm.otra_version(titulo)
    if pedida:
        dudas.append(f"es una versión especial ({', '.join(sorted(pedida))}): confirma que la quieres")
    principal = fm.artista_principal(artista)
    con_version = titulo if pedida else fm.titulo_limpio(titulo)

    buenas = fm.candidatas(consultar("iTunes", fm.itunes_buscar, principal, con_version, vacio=[]), artista, titulo)
    if not buenas:
        buenas = fm.candidatas(consultar("iTunes", fm.itunes_del_artista, principal, vacio=[]), artista, titulo)
    buenas_dz = fm.candidatas(consultar("Deezer", fm.deezer_buscar, principal, con_version, vacio=[]), artista, titulo)
    it = fm.elegir(buenas, p["duracion_ms"] or fm.duracion_habitual(buenas + buenas_dz))
    if it:
        anios["iTunes"] = min((f["anio"] for f in buenas if f["anio"]), default=None)
    referencia = p["duracion_ms"] or (it or {}).get("duracion_ms") or fm.duracion_habitual(buenas_dz)
    dz = fm.elegir(buenas_dz, referencia)
    if dz and abs(dz["duracion_ms"] - referencia) > 8000:
        dz = None  # Otra versión: mejor quedarse sin reserva que con una canción distinta

    cercanas = sorted((f for f in buenas_dz if f.get("isrc")), key=lambda f: (f is not dz, abs(f["duracion_ms"] - referencia)))
    isrcs = list(dict.fromkeys(f["isrc"] for f in cercanas))
    anios["MusicBrainz"] = consultar("MusicBrainz", fm.musicbrainz, artista, titulo, isrcs)
    articulo = None
    if not pedida:
        anios["Wikipedia"], articulo = consultar("Wikipedia", fm.wikipedia, artista, titulo, vacio=(None, None))

    if not it and not dz:
        dudas.append("no encuentro audio: no se puede añadir")
    elif not it:
        dudas.append("sin audio en iTunes, solo en Deezer")
    elif not dz:
        dudas.append("sin reserva en Deezer")
    if it and abs(it["duracion_ms"] - referencia) > 8000:
        dudas.append(f"la duración no cuadra ({comun.mmss(it['duracion_ms'])} frente a {comun.mmss(referencia)}): puede ser otra versión")
    if it and fm.DISCO_DUDOSO.search(it["disco"]) and not pedida:
        dudas.append(f"solo la encuentro en el disco «{it['disco']}»")

    elegido, fuente, dudas_anio = decidir_anio(anios)
    dudas += dudas_anio
    if it and it["anio"] and elegido and it["anio"] - elegido >= 2:
        dudas.append(f"el audio es de un disco de {it['anio']} («{it['disco']}»): puede ser una reedición o una regrabación")
    # Con un enlace de Spotify la duración ya dice qué grabación es.
    grabaciones = varias_grabaciones(buenas + buenas_dz)
    if p["origen"] == "texto" and elegido and elegido < 1980 and len(grabaciones) > 1:
        dudas.append(f"hay grabaciones de distinta duración ({', '.join(grabaciones)}): puede haber una regrabación")
    # Que falte una fuente solo es una duda si el año se queda sin contrastar.
    if len({n for n, v in anios.items() if v and v == elegido}) < 2:
        dudas += [f"{n} no ha respondido" for n in caidas]

    # Con Spotify mandan sus nombres; con texto, los de la tienda, que corrigen erratas y tildes.
    nombre = p if p["origen"] == "spotify" else it or dz or p
    return {
        "titulo": fm.titulo_limpio(nombre["titulo"]) + (f" ({', '.join(sorted(pedida))})" if pedida else ""),
        "artista": nombre["artista"],
        "anio": elegido, "origen_anio": fuente, "anios": {k: v for k, v in anios.items() if v}, "articulo": articulo,
        "itunes_id": it and it["id"], "preview_url": it and it["preview"], "disco": it and it["disco"],
        "deezer_id": dz and dz["id"], "isrc": dz and dz.get("isrc"),
        "duracion_ms": referencia, "dudas": dudas, "sin_respuesta": caidas, "duplicada": None, "pedido": f"{artista} | {titulo}",
    }

def tabla(canciones):
    lineas = ["| N.º | Artista | Título | Año | Fuente del año | Dudas |", "|---|---|---|---|---|---|"]
    for n, c in enumerate(canciones, 1):
        dudas = [f"**DUPLICADA**: {c['duplicada']}"] if c["duplicada"] else c["dudas"]
        celdas = [str(n), c["artista"], c["titulo"], str(c["anio"] or "?"), c["origen_anio"] or "—", "; ".join(dudas) or "—"]
        lineas.append("| " + " | ".join(x.replace("|", "/") for x in celdas) + " |")
    return "\n".join(lineas)


def main():
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser(description="Busca canciones nuevas y prepara una propuesta.")
    p.add_argument("entradas", nargs="*", help="«Artista | Título» o enlace de Spotify")
    p.add_argument("--archivo", type=Path, help="archivo de texto con una entrada por línea")
    a = p.parse_args()
    lineas = list(a.entradas)
    if a.archivo:
        lineas += a.archivo.read_text(encoding="utf-8-sig").splitlines()
    if not lineas:
        p.error("no hay canciones que buscar")

    maestra = comun.cargar()
    peticiones, avisos = leer_entrada(lineas)
    # Las repetidas no se investigan. El resto, varias a la vez: las pausas entre peticiones se respetan igual.
    repetida = [duplicada_de(p, maestra["canciones"]) or duplicada_de(p, peticiones[:n]) for n, p in enumerate(peticiones)]
    fichas = [{"titulo": p["titulo"], "artista": p["artista"], "anio": None, "origen_anio": "", "dudas": []} for p in peticiones]
    with ThreadPoolExecutor(12) as grupo:
        tareas = {grupo.submit(investigar, p): n for n, p in enumerate(peticiones) if not repetida[n]}
        for hechas, tarea in enumerate(as_completed(tareas), 1):
            n = tareas[tarea]
            fichas[n] = tarea.result()
            print(f"[{hechas}/{len(tareas)}] {fichas[n]['artista']} | {fichas[n]['titulo']}")
    for n, ficha in enumerate(fichas):
        ya = repetida[n] or duplicada_de(ficha, maestra["canciones"]) or duplicada_de(ficha, fichas[:n])
        ficha["duplicada"] = (f"ya está en la lista ({ya['codigo']})" if "codigo" in ya else "repetida en esta tanda") if ya else None
    PROPUESTA.parent.mkdir(exist_ok=True)
    PROPUESTA.write_text(json.dumps({"creada": f"{datetime.now():%Y-%m-%d %H:%M}", "canciones": fichas}, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + tabla(fichas))
    calladas = {}
    for n, f in enumerate(fichas, 1):
        for fuente in f.get("sin_respuesta", []):
            calladas.setdefault(fuente, []).append(n)
    avisos += [f"{fuente} no ha respondido en {len(ns)}: {', '.join(map(str, ns))}. Repite la búsqueda más tarde si quieres contrastarlas."
               for fuente, ns in calladas.items()]
    for aviso in avisos:
        print(f"\nAVISO: {aviso}")
    print(f"\nPropuesta guardada en {PROPUESTA}. Todavía no se ha añadido nada.")


if __name__ == "__main__":
    main()
