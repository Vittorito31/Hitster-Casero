---
name: revisar
description: Comprueba que todas las canciones de las tarjetas siguen sonando y repara los enlaces rotos sin cambiar los códigos impresos. Úsala cuando el usuario diga «revisar» o «revisa las canciones», o cuente que una tarjeta no suena.
---

# Revisar las canciones

```
py herramientas/revisar.py
```

Prueba cada canción con iTunes y con Deezer. Si un enlace falla, lo renueva o busca la misma grabación (mismo título, artista y duración) en otro disco. Después publica los arreglos. Los códigos no cambian.

Con `--solo-mirar` no toca nada.

## Qué contar

- **Todo bien**: una frase basta.
- **Reparadas**: cuáles y con qué. Si alguna cambió a otro disco, pide al usuario que la escuche: `https://vittorito31.github.io/Hitster-Casero/?c=CODIGO`.
- **Una sola fuente**: siguen sonando. No hace falta hacer nada.
- **No suenan**: no hay ninguna sustituta segura. Busca alternativas a mano y propónselas al usuario; no pongas otra versión sin preguntar. La tarjeta impresa sigue valiendo si el código apunta a la misma canción.
- **«Parece un problema de conexión»**: no se ha cambiado nada. Vuelve a probar más tarde.

## Si dice que una tarjeta concreta no suena

1. Busca su código con `py herramientas/lista.py`.
2. Ejecuta la revisión.
3. Si la revisión dice que suena, abre `https://vittorito31.github.io/Hitster-Casero/?c=CODIGO` en el navegador integrado y prueba a reproducirla. El fallo puede estar en el móvil: conexión, volumen o una web guardada antigua.
