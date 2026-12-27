# Hitster casero

Tarjetas de música caseras para uso personal. Una cara lleva un QR; la otra, artista, año y título.
El QR abre una web estática que reproduce 30 segundos sin revelar la respuesta.

Habla en español de España, directo y sin relleno.

## Reglas que no se rompen

- **Los códigos son permanentes.** Van impresos. No se cambian, no se reutilizan y no se borran: una canción retirada deja su código en `codigos_retirados`. La dirección `https://vittorito31.github.io/Hitster-Casero/?c=CODIGO` tampoco cambia.
- **Las respuestas no se publican.** El repositorio es público. `canciones.json`, `copias/` y `local/` están fuera de git. Ningún título, artista ni año puede aparecer en archivos subidos, mensajes de commit, ramas o incidencias. Tampoco como ejemplo en este archivo o en las skills.
- **La web no revela nada**: ni en pantalla, ni en la pestaña, ni en la URL, ni en la notificación multimedia, ni en los errores.
- **Nada se añade sin que el usuario confirme la tabla.** Nada se marca como impreso hasta que lo diga.
- **`canciones.json` solo se cambia con las herramientas**, que validan los códigos, guardan copia en `copias/` y regeneran `web/datos.json`.
- Los audios no se descargan ni se alojan.
- Nunca pidas claves por el chat. Si algún día hacen falta, las escribe el usuario en `.env`.

## Año de una canción

Es el del **primer lanzamiento de esa grabación**, no el de una reedición o recopilatorio. Manda el del single, no el del disco; pero si el disco salió antes que el single, manda el más antiguo.

MusicBrainz y Wikipedia son las fuentes fiables. iTunes, Spotify y Deezer dan a menudo la fecha de una reedición.

## Órdenes

Python se ejecuta con `py` (el alias `python` no funciona en este equipo). Dependencias en `requirements.txt`.

| Orden | Qué hace |
|---|---|
| `py herramientas/buscar.py --archivo local/entrada.txt` | Prepara `local/propuesta.json` y enseña la tabla. No añade nada |
| `py herramientas/anadir.py` | Añade la propuesta confirmada (`--quitar`, `--anio`, `--forzar`) |
| `py herramientas/publicar.py` | Sube `web/datos.json`, espera al despliegue y comprueba que suenan |
| `py herramientas/tarjetas.py` | PDF de las pendientes, ya comprobado (`--ahorro`, `--codigos`, `--calibracion`, `--ajuste X Y`) |
| `py herramientas/lista.py` | Muestra la lista; también `impresas PDF`, `corregir CODIGO campo=valor` y `retirar CODIGO` |
| `py herramientas/revisar.py` | Comprueba todas las canciones, repara enlaces y publica (`--solo-mirar`) |

Para añadir canciones usa la skill `anadir-canciones`. Para revisar, la skill `revisar`.

## Cómo está montado

- `web/`: lo único que se publica, con GitHub Pages y `.github/workflows/publicar.yml`. `datos.json` lleva por código `i` (ID de iTunes), `p` (fragmento de iTunes) y `d` (ID de Deezer).
- La web prueba iTunes y, si falla, Deezer. El enlace de Deezer caduca: se pide al reproducir y por JSONP, porque su API no admite CORS.
- `herramientas/comun.py`: lectura, validación y guardado de la lista. `fuentes_musica.py`: consultas a las fuentes.
- `ajustes.json`: desplazamiento de la cara B para esta impresora.
- `local/`: PDF, propuestas y caché. Se puede borrar.

## Cosas que ya sabemos

- **MusicBrainz se satura a menudo** (errores 503). Su buscador es lo que más falla; por eso se consulta primero por ISRC. Si una canción sale con «MusicBrainz no ha respondido», repetir la búsqueda más tarde solo pide lo que falta, porque lo demás está en caché.
- **iTunes** admite unas 20 peticiones por minuto. No lances dos búsquedas a la vez.
- **Spotify** se lee desde su página pública para insertar, sin cuenta ni claves. Solo sirve para listas que no sean privadas y da las 100 primeras canciones, sin ISRC. Si dejara de funcionar, el plan B es la API oficial con la cuenta Premium del usuario.
- El navegador integrado de la app no instala el *service worker* de la web publicada. En Chrome sí funciona.
- Tras cambiar `web/`, pruébalo en local con el servidor `web` de `.claude/launch.json` o con `py -m http.server 8123 --directory web`.
