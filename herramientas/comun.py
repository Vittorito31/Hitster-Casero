"""Lista maestra (canciones.json) y datos públicos (web/datos.json).

canciones.json no se publica: contiene las respuestas.
web/datos.json solo lleva código, IDs y previewUrl.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MAESTRA = RAIZ / "canciones.json"
COPIAS = RAIZ / "copias"
PUBLICA = RAIZ / "web" / "datos.json"

# Va impresa en las tarjetas: no se puede cambiar.
BASE_QR = "https://vittorito31.github.io/Hitster-Casero/"

# Sin I, L, O, 0 ni 1, que se confunden al leerlos.
ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
FORMATO_CODIGO = re.compile(f"[{ALFABETO}]{{5}}")
ESTADOS = {"pendiente", "impresa"}


def url_qr(codigo):
    return f"{BASE_QR}?c={codigo}"


def mmss(ms):
    return f"{ms // 60000}:{ms // 1000 % 60:02d}"


def huella(cancion):
    """Resumen de lo que va impreso, para saber si una tarjeta cambió después de generar el PDF."""
    return hashlib.sha1(f"{cancion['artista']}|{cancion['titulo']}|{cancion['anio']}".encode()).hexdigest()[:8]


def cargar():
    if not MAESTRA.exists():
        return {"canciones": [], "codigos_retirados": []}
    return json.loads(MAESTRA.read_text(encoding="utf-8"))


def codigos_usados(maestra):
    return {c["codigo"] for c in maestra["canciones"]} | set(maestra["codigos_retirados"])


def codigo_nuevo(maestra):
    usados = codigos_usados(maestra)
    while True:
        codigo = "".join(secrets.choice(ALFABETO) for _ in range(5))
        if codigo not in usados:
            return codigo


def _validar(maestra):
    codigos = [c["codigo"] for c in maestra["canciones"]] + maestra["codigos_retirados"]
    if len(codigos) != len(set(codigos)):
        raise ValueError("Hay códigos repetidos")
    for codigo in codigos:
        if not FORMATO_CODIGO.fullmatch(codigo):
            raise ValueError(f"Código no válido: {codigo!r}")
    for c in maestra["canciones"]:
        if c["estado"] not in ESTADOS:
            raise ValueError(f"Estado no válido en {c['codigo']}: {c['estado']!r}")
    perdidos = codigos_usados(cargar()) - set(codigos)
    if perdidos:
        raise ValueError(f"Desaparecerían códigos ya asignados: {sorted(perdidos)}. Pásalos a codigos_retirados.")


def _escribir(ruta, texto):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(texto, encoding="utf-8", newline="\n")
    os.replace(temporal, ruta)


def guardar(maestra):
    """Valida, guarda la lista con copia de seguridad y regenera los datos públicos."""
    _validar(maestra)
    _escribir(MAESTRA, json.dumps(maestra, ensure_ascii=False, indent=2) + "\n")
    COPIAS.mkdir(exist_ok=True)
    marca = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    shutil.copy2(MAESTRA, COPIAS / f"canciones_{marca}.json")
    publicar_datos(maestra)


def publicar_datos(maestra):
    """i = ID de iTunes, p = previewUrl de iTunes, d = ID de Deezer."""
    datos = {}
    for c in sorted(maestra["canciones"], key=lambda c: c["codigo"]):
        ficha = {"i": c.get("itunes_id"), "p": c.get("preview_url"), "d": c.get("deezer_id")}
        datos[c["codigo"]] = {k: v for k, v in ficha.items() if v}
    _escribir(PUBLICA, json.dumps(datos, ensure_ascii=False, indent=1) + "\n")
