"""Consulta y corrige la lista maestra.

    py herramientas/lista.py                              muestra todas las canciones
    py herramientas/lista.py impresas local/tarjetas_X.pdf   marca como impresas las de ese PDF
    py herramientas/lista.py corregir ABCDE anio=1987     cambia anio, titulo, artista o notas
    py herramientas/lista.py retirar ABCDE                quita la canción y jubila su código

«impresas» solo se usa cuando el usuario confirma que las tarjetas han salido bien.
"""
import argparse
import sys

import pymupdf

import comun


def buscar(maestra, codigo):
    for c in maestra["canciones"]:
        if c["codigo"] == codigo.upper():
            return c
    sys.exit(f"No existe el código {codigo}")


def mostrar(maestra):
    canciones = sorted(maestra["canciones"], key=lambda c: (c["anio"], c["artista"]))
    print("| Código | Año | Artista | Título | Estado |\n|---|---|---|---|---|")
    for c in canciones:
        print(f"| {c['codigo']} | {c['anio']} | {c['artista']} | {c['titulo']} | {c['estado']} |")
    pendientes = sum(c["estado"] == "pendiente" for c in canciones)
    print(f"\n{len(canciones)} canciones, {pendientes} pendientes de imprimir.")


def marcar_impresas(maestra, pdf):
    with pymupdf.open(pdf) as doc:
        claves = (doc.metadata.get("keywords") or "").split()
    if not claves:
        sys.exit("Ese PDF no es de tarjetas o es de una versión antigua: genera uno nuevo.")
    for codigo, huella in (c.split(":") for c in claves):
        c = buscar(maestra, codigo)
        if comun.huella(c) != huella:
            sys.exit(f"{codigo} ha cambiado después de generar el PDF. La tarjeta impresa no vale: genera otra. No he marcado ninguna.")
        c["estado"] = "impresa"
    print(f"{len(claves)} tarjetas marcadas como impresas.")


def corregir(maestra, codigo, cambios):
    c = buscar(maestra, codigo)
    antes = comun.huella(c)
    for cambio in cambios:
        campo, igual, valor = cambio.partition("=")
        if campo not in ("anio", "titulo", "artista", "notas") or not igual:
            sys.exit(f"No entiendo «{cambio}». Campos: anio, titulo, artista, notas.")
        if campo == "anio":
            c["origen_anio"] = "usuario"
            valor = int(valor)
        c[campo] = valor
    print(f"{c['codigo']}: {c['anio']} | {c['artista']} | {c['titulo']}")
    if c["estado"] == "impresa" and comun.huella(c) != antes:
        c["estado"] = "pendiente"
        print("Ya estaba impresa: vuelve a pendiente para imprimirla otra vez con el mismo código.")


def retirar(maestra, codigo):
    c = buscar(maestra, codigo)
    maestra["canciones"].remove(c)
    maestra["codigos_retirados"].append(c["codigo"])
    print(f"Retirada {c['artista']} | {c['titulo']}. El código {c['codigo']} no se volverá a usar. Falta publicar.")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Consulta y corrige la lista maestra.")
    ordenes = p.add_subparsers(dest="orden")
    ordenes.add_parser("impresas").add_argument("pdf")
    o = ordenes.add_parser("corregir")
    o.add_argument("codigo")
    o.add_argument("cambios", nargs="+")
    ordenes.add_parser("retirar").add_argument("codigo")
    a = p.parse_args()

    maestra = comun.cargar()
    if not a.orden:
        return mostrar(maestra)
    if a.orden == "impresas":
        marcar_impresas(maestra, a.pdf)
    elif a.orden == "corregir":
        corregir(maestra, a.codigo, a.cambios)
    else:
        retirar(maestra, a.codigo)
    comun.guardar(maestra)


if __name__ == "__main__":
    main()
