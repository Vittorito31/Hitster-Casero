"""Consultas a iTunes, Deezer, MusicBrainz, Wikipedia y Spotify. Ninguna necesita claves."""
import hashlib
import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher

import comun

CACHE = comun.RAIZ / "local" / "cache"
AGENTE = "personal-music-lookup/0.1"
# Segundos mínimos entre peticiones. iTunes admite unas 20 por minuto y MusicBrainz una por segundo.
PAUSAS = {"itunes": 3.1, "musicbrainz": 1.1, "wikipedia": 1.0, "deezer": 0.15, "spotify": 0.6}


class FuenteCaida(Exception):
    """La fuente no responde o ha limitado las peticiones."""


# ---------- Peticiones ----------

_turnos = {}       # Próximo instante libre de cada servicio
_caidas = {}       # Fallos seguidos de cada servicio
_cerrojo = threading.Lock()
_plazo = threading.local()   # Momento en que se deja de insistir con MusicBrainz para la canción en curso
PLAZO_MUSICBRAINZ = 75


def _esperar_turno(servicio):
    with _cerrojo:
        turno = max(time.monotonic(), _turnos.get(servicio, 0))
        _turnos[servicio] = turno + PAUSAS[servicio]
    time.sleep(max(0, turno - time.monotonic()))


def _pedir(url, intentos=5, agente=AGENTE):
    servicio = next(s for s in PAUSAS if s in urllib.parse.urlparse(url).netloc)
    if _caidas.get(servicio, 0) >= 5:  # Lleva muchos fallos seguidos: no se insiste más en esta ejecución
        raise FuenteCaida(servicio)
    fin = getattr(_plazo, "fin", 0) if servicio == "musicbrainz" else float("inf")
    for intento in range(intentos):
        _esperar_turno(servicio)
        queda = fin - time.monotonic()
        if queda <= 1:
            break
        pausa = 2 * 2 ** intento
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agente, "Accept-Language": "es"}), timeout=min(30, queda)) as r:
                texto = r.read().decode("utf-8", "replace")
            _caidas[servicio] = 0
            return texto
        except urllib.error.HTTPError as e:
            if e.code == 404:
                _caidas[servicio] = 0
                return None
            if e.code not in (403, 429, 500, 502, 503, 504):
                raise FuenteCaida(f"{servicio}: error {e.code}") from e
            pedida = e.headers.get("Retry-After", "")
            if pedida.isdigit():
                pausa = min(max(pausa, int(pedida)), 60)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        if intento < intentos - 1:
            time.sleep(min(pausa, max(0, fin - time.monotonic())))
    _caidas[servicio] = _caidas.get(servicio, 0) + 1
    raise FuenteCaida(servicio)

def pedir_json(url, dias_cache=0, **parametros):
    if parametros:
        url += "?" + urllib.parse.urlencode(parametros)
    archivo = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    if dias_cache and archivo.exists() and time.time() - archivo.stat().st_mtime < dias_cache * 86400:
        return json.loads(archivo.read_text(encoding="utf-8"))
    for _ in range(5):
        texto = _pedir(url)
        datos = json.loads(texto) if texto else {}
        # Deezer y Wikipedia avisan de que están saturadas con un 200 y un error dentro.
        # El 800 de Deezer no es un fallo: significa que esa pista no existe.
        if not datos.get("error") or datos["error"].get("code") == 800:
            break
        time.sleep(5)
    else:
        raise FuenteCaida(urllib.parse.urlparse(url).netloc)
    if dias_cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        archivo.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return datos


def audio_suena(url):
    """Descarga el principio del fragmento y comprueba que es audio de verdad. No lo guarda."""
    if not url:
        return False
    peticion = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Range": "bytes=0-65535"})
    for intento in range(3):
        try:
            with urllib.request.urlopen(peticion, timeout=20) as r:
                inicio = r.read(65536)
            mp4 = inicio[4:8] == b"ftyp"
            mp3 = inicio[:3] == b"ID3" or (len(inicio) > 1 and inicio[0] == 0xFF and inicio[1] & 0xE0 == 0xE0)
            return len(inicio) > 20000 and (mp4 or mp3)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return False
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(2 * (intento + 1))
    return False


# ---------- Comparar títulos y artistas ----------

# Coletillas que no cambian la grabación: se quitan del título.
RUIDO = re.compile(
    r"^(?:19|20)\d\d$|remaster|remasteriz|\bmono\b|\bst[eé]r[eé]o\b|\best[eé]reo\b|album version|single version|original (version|mix|recording)"
    r"|versi[oó]n (original|[aá]lbum|single)|radio (edit|version|mix)|\bfeat\b|\bft\b|featuring|^from |motion picture|soundtrack"
    r"|banda sonora|bonus track|explicit|deluxe|anniversary|aniversario", re.I)
# Señales de que es otra versión.
OTRA_VERSION = re.compile(
    r"\blive\b|en vivo|en directo|\bdirecto\b|ao vivo|re-?mix|\bmix\b|\brmx\b|karaoke|instrumental|ac[uú]stic|acoustic|unplugged"
    r"|\bdemo\b|tribut|homenaje|made famous|in the style|originally performed|\bcover\b|re-?record|regrab|new recording|sped up|slowed"
    r"|nightcore|extended|orchestr|sinf[oó]nic|a cappella|session|sesi[oó]n|rehearsal|outtake|alternat|\btake \d|medley|reprise"
    r"|versi[oó]n|\bedit\b", re.I)
IMITADOR = re.compile(r"karaoke|tribut|cover band|made famous|in the style|homenaje|sound-?alike", re.I)
DISCO_DUDOSO = re.compile(r"\blive\b|en vivo|en directo|unplugged|karaoke|tribut|ac[uú]stic|acoustic|sinf[oó]nic", re.I)
RECOPILATORIO = re.compile(
    r"greatest|best of|\bhits\b|[eé]xitos|essential|collection|colecci[oó]n|antholog|antolog|ultimate|\bgold\b|\bvol\b|grandes|lo mejor"
    r"|imprescindibles|soundtrack|motion picture|\d0'?s|a[nñ]os \d0", re.I)
VACIAS = {"y", "and", "the", "feat", "ft", "featuring", "con", "with", "x", "vs"}


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.replace("&", " and ").replace("ø", "o").replace("ł", "l"))
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower().replace("'", "").replace("’", "")
    return " ".join(re.sub(r"[^\w]+", " ", texto).split())


def _coletillas(titulo):
    """Trozos entre paréntesis o corchetes y lo que va detrás de « - »."""
    trozos = [m.group(0) for m in re.finditer(r"\([^()]*\)|\[[^\[\]]*\]", titulo)]
    sin = titulo
    for t in trozos:
        sin = sin.replace(t, " ")
    return trozos + [" - " + p for p in re.split(r"\s[-–—]\s", sin)[1:]]


def titulo_limpio(titulo):
    """Quita las coletillas de remasterización, versión, etc. Conserva los paréntesis que son del título."""
    for trozo in _coletillas(titulo):
        dentro = trozo.strip(" -–—()[]")
        if RUIDO.search(dentro) or OTRA_VERSION.search(dentro):
            titulo = titulo.replace(trozo, " ") if trozo in titulo else re.sub(r"\s[-–—]\s+" + re.escape(dentro), " ", titulo)
    titulo = re.sub(r"\s(feat\.?|ft\.?|featuring)\s.*$", "", titulo, flags=re.I)
    return " ".join(titulo.split())


def otra_version(titulo):
    """Señales de directo, remix, karaoke… en las coletillas del título."""
    señales = set()
    for trozo in _coletillas(titulo):
        if not RUIDO.search(trozo.strip(" -–—()[]")) or re.search(r"\blive\b|en directo|en vivo|re-?mix|karaoke|re-?record", trozo, re.I):
            señales |= {m.group(0).lower() for m in OTRA_VERSION.finditer(trozo)}
    return señales


def parecido_titulo(a, b):
    a, b = titulo_limpio(a), titulo_limpio(b)
    na, nb = normalizar(a), normalizar(b)
    if na == nb:
        return 1.0
    sa, sb = (normalizar(re.sub(r"\([^()]*\)|\[[^\[\]]*\]", " ", t)) for t in (a, b))
    if sa and sa == sb:
        return 0.95
    return SequenceMatcher(None, na, nb).ratio()


def _palabras(artista):
    return set(normalizar(artista).split()) - VACIAS


def artista_principal(artista):
    return re.split(r"\s*(?:,|;|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b)\s*", artista, flags=re.I)[0].strip() or artista


def parecido_artista(a, b):
    pa, pb = _palabras(a), _palabras(b)
    if not pa or not pb:
        return 1.0 if normalizar(a) == normalizar(b) else 0.0
    if pa == pb:
        return 1.0
    if pa <= pb or pb <= pa or _palabras(artista_principal(a)) <= pb or _palabras(artista_principal(b)) <= pa:
        return 0.9
    r = SequenceMatcher(None, normalizar(a), normalizar(b)).ratio()
    return r if r >= 0.85 else 0.0


def anio(fecha):
    m = re.match(r"\d{4}", fecha or "")
    return int(m.group(0)) if m and 1901 <= int(m.group(0)) <= time.localtime().tm_year else None


# ---------- iTunes y Deezer ----------

def _ficha_itunes(r):
    return {"id": r["trackId"], "titulo": r["trackName"], "artista": r["artistName"], "disco": r.get("collectionName", ""),
            "duracion_ms": r.get("trackTimeMillis", 0), "anio": anio(r.get("releaseDate")), "preview": r.get("previewUrl")}


def _ficha_deezer(r):
    return {"id": r["id"], "titulo": r["title"], "artista": r["artist"]["name"], "disco": r.get("album", {}).get("title", ""),
            "duracion_ms": r.get("duration", 0) * 1000, "anio": anio(r.get("release_date")), "preview": r.get("preview"), "isrc": r.get("isrc")}


def itunes_buscar(artista, titulo):
    d = pedir_json("https://itunes.apple.com/search", 7, term=f"{artista} {titulo}", country="ES", media="music", entity="song", limit=50)
    return [_ficha_itunes(r) for r in d.get("results", []) if r.get("trackId")]


def itunes_del_artista(artista):
    """Catálogo del artista (hasta 200 canciones). El buscador normal a veces solo devuelve versiones de otros."""
    d = pedir_json("https://itunes.apple.com/search", 30, term=artista, country="ES", media="music", entity="musicArtist", limit=5)
    ids = [r["artistId"] for r in d.get("results", []) if normalizar(r.get("artistName", "")) == normalizar(artista)]
    if not ids:
        return []
    d = pedir_json("https://itunes.apple.com/lookup", 7, id=ids[0], entity="song", limit=200, country="ES")
    return [_ficha_itunes(r) for r in d.get("results", []) if r.get("trackId")]


def itunes_por_id(ids):
    fichas = {}
    for i in range(0, len(ids), 100):
        d = pedir_json("https://itunes.apple.com/lookup", id=",".join(map(str, ids[i:i + 100])), country="ES")
        fichas |= {r["trackId"]: _ficha_itunes(r) for r in d.get("results", []) if r.get("trackId")}
    return fichas


def deezer_buscar(artista, titulo):
    fichas = []
    for q in (f'artist:"{artista}" track:"{titulo}"', f"{artista} {titulo}"):
        d = pedir_json("https://api.deezer.com/search", 0, q=q.replace("\\", " "), limit=50)
        fichas += [_ficha_deezer(r) for r in d.get("data", [])]
    return list({f["id"]: f for f in fichas}.values())


def deezer_pista(clave):
    """Por ID o por ISRC («isrc:XXXX»)."""
    r = pedir_json(f"https://api.deezer.com/track/{urllib.parse.quote(str(clave), safe=':')}")
    return _ficha_deezer(r) if r.get("id") else None


def candidatas(fichas, artista, titulo):
    """Las que son la misma canción, del mismo artista y del tipo de versión pedido."""
    pedidas = otra_version(titulo)
    buenas = []
    for f in fichas:
        if not f["preview"] or IMITADOR.search(f["artista"]) or IMITADOR.search(f["disco"]):
            continue
        t, a = parecido_titulo(titulo, f["titulo"]), parecido_artista(artista, f["artista"])
        señales = otra_version(f["titulo"])
        if t < 0.85 or a < 0.85 or (señales if not pedidas else not señales & pedidas):
            continue
        buenas.append(f | {"parecido": 3 * t + 2 * a})
    return buenas


def duracion_habitual(fichas):
    """Centro del grupo más numeroso de duraciones parecidas."""
    ds = [f["duracion_ms"] for f in fichas if f["duracion_ms"]]
    return max(ds, key=lambda d: (sum(abs(d - o) <= 3000 for o in ds), -d)) if ds else 0


def elegir(fichas, duracion):
    """La mejor candidata: la que más se parece en nombre y duración, antes en su disco que en un recopilatorio."""
    if not fichas:
        return None
    primero = min((f["anio"] for f in fichas if f["anio"]), default=None)

    def puntos(f):
        p = f["parecido"]
        if duracion:
            d = abs(f["duracion_ms"] - duracion)
            p += 1 if d <= 3000 else 0.3 if d <= 8000 else -1.5
        p -= 0.8 * bool(DISCO_DUDOSO.search(f["disco"])) + 0.3 * bool(RECOPILATORIO.search(f["disco"]))
        return p + 0.3 * (primero is not None and f["anio"] == primero)

    return max(fichas, key=puntos)


# ---------- Años ----------

MB = "https://musicbrainz.org/ws/2/"


def _credito(r):
    return "".join(c.get("name", "") + c.get("joinphrase", "") for c in r.get("artist-credit", []))


def _singles_musicbrainz(id_artista):
    """Todos los singles de un artista. Se guarda en caché, así que sirve para sus demás canciones."""
    singles, total = [], 1
    while len(singles) < min(total, 400):
        d = pedir_json(MB + "release-group", 30, artist=id_artista, type="single", limit=100, offset=len(singles), fmt="json")
        nuevos = d.get("release-groups", [])
        if not nuevos:
            break
        singles += nuevos
        total = d.get("release-group-count", 0)
    return singles


def musicbrainz(artista, titulo, isrcs):
    """Año más antiguo entre las grabaciones y los singles de esa canción.

    El buscador de MusicBrainz se satura a menudo, así que primero se consulta por ISRC, que es directo.
    """
    _plazo.fin = time.monotonic() + PLAZO_MUSICBRAINZ
    base, pedidas = titulo_limpio(titulo), otra_version(titulo)
    fechas, artistas = [], []

    def anotar(grabaciones):
        for r in grabaciones:
            nota = f"{r['title']} ({r.get('disambiguation', '')})"
            if parecido_titulo(base, r["title"]) < 0.9 or not parecido_artista(artista, _credito(r)) or bool(otra_version(nota)) != bool(pedidas):
                continue
            fechas.append(anio(r.get("first-release-date")))
            artistas.extend(c["artist"]["id"] for c in r["artist-credit"] if parecido_artista(artista_principal(artista), c["name"]))

    for isrc in isrcs[:3]:
        anotar(pedir_json(f"{MB}isrc/{isrc}", 30, inc="artist-credits", fmt="json").get("recordings", []))
        if artistas:
            break
    if not artistas:
        limpio = lambda t: re.sub(r'["\\]', " ", t)
        anotar(pedir_json(MB + "recording", 30, query=f'recording:"{limpio(base)}" AND artist:"{limpio(artista_principal(artista))}"',
                          fmt="json", limit=100).get("recordings", []))
    if artistas and not pedidas:
        for g in _singles_musicbrainz(artistas[0]):
            caras = [g["title"]] + re.split(r"\s/\s", g["title"])
            if not g.get("secondary-types") and not otra_version(g["title"]) and max(parecido_titulo(base, c) for c in caras) >= 0.9:
                fechas.append(anio(g.get("first-release-date")))
    return min((a for a in fechas if a), default=None)

def _fichas_wiki(texto):
    """Parámetros de las fichas de canción o sencillo de un artículo (puede haber una por versión)."""
    for m in re.finditer(r"\{\{\s*(infobox (?:song|single|musical composition)|ficha de (?:sencillo|canci[oó]n|obra musical))", texto, re.I):
        nivel, i = 0, m.start()
        while i < len(texto):
            if texto.startswith("{{", i):
                nivel, i = nivel + 1, i + 2
            elif texto.startswith("}}", i):
                nivel, i = nivel - 1, i + 2
                if not nivel:
                    break
            else:
                i += 1
        partes, nivel, actual = [], 0, ""
        for trozo in re.split(r"(\{\{|\}\}|\[\[|\]\]|\|)", texto[m.start() + 2:i - 2]):
            nivel += (trozo in ("{{", "[[")) - (trozo in ("}}", "]]"))
            if trozo == "|" and not nivel:
                partes.append(actual)
                actual = ""
            else:
                actual += trozo
        yield {k.strip().lower(): v.strip() for k, _, v in (p.partition("=") for p in partes[1:] + [actual])}


def wikipedia(artista, titulo):
    """(año, dirección del artículo) según la ficha de la canción de ese artista."""
    base = titulo_limpio(titulo)
    for idioma, palabra in (("en", "song"), ("es", "canción")):
        d = pedir_json(f"https://{idioma}.wikipedia.org/w/api.php", 30, action="query", format="json", generator="search", gsrlimit=5,
                       gsrsearch=f"{base} {artista_principal(artista)} {palabra}", prop="revisions", rvprop="content", rvslots="main")
        for p in sorted(d.get("query", {}).get("pages", {}).values(), key=lambda p: p["index"]):
            nombre = re.sub(r"\s*\([^()]*\)$", "", p["title"])
            for f in _fichas_wiki(p["revisions"][0]["slots"]["main"]["*"]):
                interprete = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", f.get("artist") or f.get("artista") or "")
                propio = f.get("name") or f.get("nombre") or nombre
                if not parecido_artista(artista, interprete) or max(parecido_titulo(base, propio), parecido_titulo(base, nombre)) < 0.85:
                    continue
                fecha = next((f[k] for k in ("released", "lanzado", "lanzamiento", "publicación", "publicado", "publicacion") if f.get(k)), "")
                anios = [a for x in re.findall(r"\b(?:19|20)\d\d\b", re.sub(r"<ref.*?(?:/>|</ref>)", "", fecha, flags=re.S)) if (a := anio(x))]
                if anios:
                    return min(anios), f"https://{idioma}.wikipedia.org/wiki/{urllib.parse.quote(p['title'].replace(' ', '_'))}"
    return None, None


# ---------- Spotify ----------

ENLACE_SPOTIFY = re.compile(r"(?:open\.spotify\.com/(?:intl-\w+/)?(?:embed/)?|spotify:)(track|playlist)[/:]([A-Za-z0-9]{22})")


def _pagina_spotify(ruta):
    # La página para insertar es pública y no pide cuenta. Necesita un agente de navegador.
    return _pedir(f"https://open.spotify.com/{ruta}", agente="Mozilla/5.0") or ""


def _entidad_spotify(tipo, id_):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', _pagina_spotify(f"embed/{tipo}/{id_}"), re.S)
    pagina = json.loads(m.group(1))["props"]["pageProps"] if m else {}
    entidad = pagina.get("state", {}).get("data", {}).get("entity")
    if entidad:
        return entidad
    if pagina.get("status") == 404:
        raise ValueError(f"Spotify no encuentra ese enlace ({tipo} {id_}). Si es una lista, comprueba que no sea privada.")
    raise FuenteCaida("Spotify ha cambiado su página para insertar: hay que revisar fuentes_musica.py")


def spotify(enlace):
    """Devuelve (canciones, aviso). Admite enlaces de canción y de lista pública."""
    if "spotify.link" in enlace or "spoti.fi" in enlace:
        with urllib.request.urlopen(urllib.request.Request(enlace, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
            enlace = r.geturl() + " " + r.read().decode("utf-8", "replace")
    m = ENLACE_SPOTIFY.search(enlace)
    if not m:
        raise ValueError(f"No es un enlace de canción ni de lista de Spotify: {enlace[:100]}")
    tipo, id_ = m.groups()
    e = _entidad_spotify(tipo, id_)
    if tipo == "track":
        return [{"titulo": e["name"], "artista": ", ".join(a["name"] for a in e["artists"]), "duracion_ms": e["duration"],
                 "anio": anio((e.get("releaseDate") or {}).get("isoString")), "id": id_}], None
    canciones = [{"titulo": p["title"], "artista": " ".join(p["subtitle"].split()), "duracion_ms": p["duration"], "anio": None,
                  "id": p["uri"].split(":")[-1]} for p in e["trackList"] if p["uri"].startswith("spotify:track:")]
    total = re.search(r'name="music:song_count" content="(\d+)"', _pagina_spotify(f"playlist/{id_}"))
    aviso = None
    if total and int(total.group(1)) > len(e["trackList"]):
        aviso = (f"La lista «{html.unescape(e['name'])}» tiene {total.group(1)} canciones, pero Spotify solo enseña las primeras "
                 f"{len(e['trackList'])} sin iniciar sesión. Pasa el resto a otra lista.")
    return canciones, aviso
