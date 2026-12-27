---
name: anadir-canciones
description: Añade canciones al juego de tarjetas y genera su PDF. Úsala cuando el usuario diga «añade estas canciones», pase títulos y artistas, enlaces de canciones de Spotify o una playlist, o quiera imprimir las tarjetas pendientes o confirmar que ya están impresas.
---

# Añadir canciones

Sigue los pasos en orden. Hay dos paradas obligatorias: la tabla (paso 3) y la confirmación de impresión (paso 6).

## 1. Prepara la entrada

Escribe `local/entrada.txt` con la herramienta Write, una canción por línea:

- `Artista | Título` si te da textos. Separa tú artista y título, y corrige erratas evidentes.
- El enlace tal cual si es una canción o una playlist de Spotify.

Si pide a propósito un directo, un remix o una regrabación, dilo en el título: `Artista | Título (Live)`. Si no sabes qué canción es, pregunta antes de buscar.

La playlist no puede ser privada. Si Spotify no la encuentra, pide al usuario que la haga pública.

## 2. Busca

```
py herramientas/buscar.py --archivo local/entrada.txt
```

Una lista de 100 canciones tarda unos 10 minutos. Con más de 15, ejecútalo en segundo plano. No lances dos búsquedas a la vez. Repetirla es rápido: lo ya consultado está en caché y solo se pide lo que falló.

## 3. Enseña la tabla y espera

Antes de enseñarla, revisa `local/propuesta.json`:

- **Años dudosos**: investiga tú cada uno (búsqueda web, artículo del campo `articulo`) y propón un año con su motivo. Aplica la regla de años de `CLAUDE.md`. Ojo con las versiones: cuenta el año de la grabación de ese artista, no el de la canción original.
  - Wikipedia un año más que MusicBrainz suele ser el single, publicado después del disco: vale el más antiguo.
  - iTunes solo, con una fecha anterior a MusicBrainz y Wikipedia, suele ser un error de la tienda. Compruébalo con la fecha del disco original.
  - «El audio es de un disco de…» puede ser una reedición inofensiva o una regrabación. Si es una regrabación, busca el audio original o pregunta qué versión quiere.
- **Años sin duda que te suenen raros**: dilo también.
- **Títulos y artistas**: edita el JSON si hace falta. En español, mayúscula solo en la primera palabra y en los nombres propios. Quita coletillas que no sean del título.
- **Duración que no cuadra, disco en directo o varias grabaciones**: comprueba que la elegida es la original.
- **«MusicBrainz no ha respondido»** en el aviso final no es grave: esas canciones ya tienen dos fuentes que coinciden. Si aparece en la columna de dudas, falta contraste: repite la búsqueda.

Enseña **todas** las canciones en una tabla con número, título, artista, año, fuente y dudas. Marca en negrita los años que no coinciden y las duplicadas. Traslada los avisos, como una playlist cortada a 100.

Pregunta solo lo que tenga que decidir el usuario. **Para aquí hasta que confirme.** Un «vale» general acepta los años que has propuesto.

## 4. Añade y publica

```
py herramientas/anadir.py --quitar 2 5 --anio 3=1987
py herramientas/publicar.py CODIGOS
```

Los números son los de la tabla. `anadir.py` descarta solo las duplicadas y las que no tienen audio; `--forzar N` añade una duplicada si el usuario insiste.

`publicar.py` espera al despliegue y comprueba el audio de cada código en la web real. Si alguna no suena, ejecuta `py herramientas/revisar.py` y cuéntalo.

## 5. Genera el PDF

```
py herramientas/tarjetas.py
```

Incluye solo las pendientes y lee todos los QR antes de darlo por bueno. Con `--ahorro`, la cara A sale en blanco.

Si avisa de huecos, dile cuántas canciones faltan para llenar la hoja y pregunta si prefiere añadir más antes de imprimir. Recuérdale: al 100 %, a doble cara y con volteo por el borde largo. Da el enlace al PDF.

## 6. Marca como impresas

Solo cuando el usuario diga que han salido bien, y con el PDF que haya impreso:

```
py herramientas/lista.py impresas local/tarjetas_FECHA.pdf
```

Si alguna cambió después de generar el PDF, la orden se niega: hay que imprimirla de nuevo.

## Corregir una canción que ya está

```
py herramientas/lista.py corregir CODIGO anio=1987
```

El código no cambia. Si ya estaba impresa, vuelve a pendiente para reimprimirla.

## Al terminar

Resume cuántas se han añadido, cuáles no y por qué, y cuántas quedan pendientes de imprimir. No subas a git títulos, artistas ni años.
