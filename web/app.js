'use strict';

// Va impresa en las tarjetas: no se puede cambiar.
const BASE_QR = 'https://vittorito31.github.io/Hitster-Casero/';
const FORMATO_CODIGO = /^[A-HJKMNP-Z2-9]{5}$/;
const ESPERA_AUDIO = 12000;

const $ = (id) => document.getElementById(id);
const audio = $('audio');

let codigoActual = null;
let turno = 0;          // Invalida las cargas antiguas al cambiar de canción.
let fuentes = [];       // Fuentes de audio que quedan por probar.
let lista = false;      // Hay un fragmento cargado y listo para sonar.

function vista(nombre) {
  document.body.dataset.vista = nombre;
}

function sonido(nombre, texto) {
  document.body.dataset.sonido = nombre;
  $('estado').textContent = texto;
  $('disco').setAttribute('aria-label', nombre === 'sonando' ? 'Pausa' : 'Reproducir');
}

function avance(fraccion) {
  // 101 y no 100: con el trazo justo queda una rayita visible en el 0 %.
  $('avance').style.strokeDashoffset = 101 * (1 - fraccion);
}

function fallo(texto) {
  lista = false;
  audio.pause();
  $('mensaje-error').textContent = texto;
  vista('error');
}

/* ---------- Datos ---------- */

let datos = null;

async function obtenerDatos() {
  if (!datos) {
    const r = await fetch('datos.json', { cache: 'no-cache' });
    if (!r.ok) throw new Error('datos');
    datos = await r.json();
  }
  return datos;
}

function codigoDeQR(texto) {
  try {
    const url = new URL(texto);
    if ((url.origin + url.pathname).toLowerCase() !== BASE_QR.toLowerCase()) return null;
    const codigo = url.searchParams.get('c');
    return FORMATO_CODIGO.test(codigo) ? codigo : null;
  } catch {
    return null;
  }
}

/* ---------- Audio ---------- */

// El enlace de Deezer caduca, así que se pide en el momento. Su API no admite
// CORS: hay que usar JSONP. De la respuesta solo se usa el audio.
let numeroJSONP = 0;

function enlaceDeezer(id) {
  return new Promise((resolver, rechazar) => {
    const nombre = `_audio${++numeroJSONP}`;
    const script = document.createElement('script');
    const reloj = setTimeout(() => terminar(null), ESPERA_AUDIO);
    function terminar(enlace) {
      clearTimeout(reloj);
      window[nombre] = () => {};
      script.remove();
      if (enlace) resolver(enlace);
      else rechazar(new Error('deezer'));
    }
    window[nombre] = (respuesta) => terminar(respuesta && respuesta.preview);
    script.onerror = () => terminar(null);
    script.src = `https://api.deezer.com/track/${encodeURIComponent(id)}?output=jsonp&callback=${nombre}`;
    document.head.append(script);
  });
}

function abrirAudio(url) {
  return new Promise((resolver, rechazar) => {
    const control = new AbortController();
    const fin = (accion) => () => {
      clearTimeout(reloj);
      control.abort();
      accion();
    };
    const mal = fin(() => rechazar(new Error('audio')));
    const reloj = setTimeout(mal, ESPERA_AUDIO);
    audio.addEventListener('loadedmetadata', fin(resolver), { signal: control.signal });
    audio.addEventListener('error', mal, { signal: control.signal });
    audio.src = url;
    audio.load();
  });
}

async function cargar(codigo, sonar) {
  const mio = ++turno;
  codigoActual = codigo;
  lista = false;
  audio.pause();
  avance(0);
  vista('reproductor');
  sonido('cargando', 'Cargando…');

  let cancion;
  try {
    const todas = await obtenerDatos();
    if (mio !== turno) return;
    cancion = Object.hasOwn(todas, codigo) ? todas[codigo] : null;
  } catch {
    if (mio === turno) fallo('No he podido cargar la lista. Comprueba tu conexión.');
    return;
  }
  if (!cancion) {
    fallo('Esta tarjeta no está en la lista.');
    return;
  }

  fuentes = [];
  if (cancion.p) fuentes.push(() => Promise.resolve(cancion.p));
  if (cancion.d) fuentes.push(() => enlaceDeezer(cancion.d));
  await siguienteFuente(mio, sonar);
}

async function siguienteFuente(mio, sonar) {
  lista = false;
  sonido('cargando', 'Cargando…');
  while (fuentes.length) {
    const pedirEnlace = fuentes.shift();
    try {
      const enlace = await pedirEnlace();
      if (mio !== turno) return;
      await abrirAudio(enlace);
      if (mio !== turno) return;
    } catch {
      if (mio !== turno) return;
      continue;
    }
    lista = true;
    if (sonar) await reproducir();
    else sonido('parado', 'Toca para escuchar');
    return;
  }
  fallo('Esta canción no suena ahora mismo. Comprueba tu conexión o prueba con otra tarjeta.');
}

async function reproducir() {
  if (!lista) return;
  const mio = turno;
  metadatosNeutros();
  try {
    await audio.play();
  } catch (e) {
    if (mio !== turno || !lista) return;
    if (e.name === 'NotAllowedError') sonido('parado', 'Toca para escuchar');
    else if (e.name !== 'AbortError') siguienteFuente(mio, true);
  }
}

function repetir() {
  if (!lista) return;
  audio.currentTime = 0;
  reproducir();
}

audio.addEventListener('playing', () => { metadatosNeutros(); sonido('sonando', 'Sonando'); });
audio.addEventListener('pause', () => { if (lista && !audio.ended) sonido('parado', 'En pausa'); });
audio.addEventListener('ended', () => sonido('parado', 'Fin del fragmento'));
audio.addEventListener('error', () => { if (lista) siguienteFuente(turno, true); });
audio.addEventListener('timeupdate', () => {
  if (audio.duration) avance(audio.currentTime / audio.duration);
});

/* ---------- Notificación y pantalla de bloqueo ---------- */

function metadatosNeutros() {
  if (!('mediaSession' in navigator)) return;
  navigator.mediaSession.metadata = new MediaMetadata({
    title: 'Canción misteriosa',
    artist: '¿Quién canta?',
    album: '',
    artwork: [{ src: 'iconos/icono-512.png', sizes: '512x512', type: 'image/png' }],
  });
}

if ('mediaSession' in navigator) {
  metadatosNeutros();
  const acciones = { play: reproducir, pause: () => audio.pause(), previoustrack: repetir };
  for (const [accion, funcion] of Object.entries(acciones)) {
    try { navigator.mediaSession.setActionHandler(accion, funcion); } catch { /* No disponible */ }
  }
}

/* ---------- Escáner ---------- */

let flujo = null;
let sesionEscaner = 0;

function cerrarCamara() {
  sesionEscaner++;
  if (flujo) flujo.getTracks().forEach((pista) => pista.stop());
  flujo = null;
  $('camara').srcObject = null;
}

async function escanear() {
  turno++;
  lista = false;
  audio.pause();
  cerrarCamara();
  const mia = sesionEscaner;
  const aviso = (texto) => { $('aviso-escaner').textContent = texto; };
  vista('escaner');
  aviso('Apunta al QR de la tarjeta');

  let lector;
  try {
    const formatos = await BarcodeDetector.getSupportedFormats();
    if (!formatos.includes('qr_code')) throw new Error('formato');
    lector = new BarcodeDetector({ formats: ['qr_code'] });
  } catch {
    if (mia === sesionEscaner) aviso('Este navegador no sabe leer QR. Escanea la tarjeta con la cámara normal del móvil.');
    return;
  }
  if (mia !== sesionEscaner) return;

  try {
    const nuevo = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
    });
    if (mia !== sesionEscaner) {
      nuevo.getTracks().forEach((pista) => pista.stop());
      return;
    }
    flujo = nuevo;
    $('camara').srcObject = flujo;
    await $('camara').play();
  } catch (e) {
    if (mia !== sesionEscaner) return;
    aviso(e.name === 'NotAllowedError'
      ? 'Necesito permiso para usar la cámara. Actívalo en los ajustes del sitio de Chrome.'
      : 'No he podido abrir la cámara. Cierra otras aplicaciones que la usen y vuelve a probar.');
    return;
  }

  while (mia === sesionEscaner) {
    let encontrados = [];
    try { encontrados = await lector.detect($('camara')); } catch { /* Fotograma no disponible */ }
    if (mia !== sesionEscaner) return;
    const codigo = encontrados.map((q) => codigoDeQR(q.rawValue)).find(Boolean);
    if (codigo) {
      cerrarCamara();
      if (navigator.vibrate) navigator.vibrate(60);
      history.replaceState(null, '', `?c=${codigo}`);
      cargar(codigo, true);
      return;
    }
    if (encontrados.length) aviso('Ese QR no es de este juego');
    await new Promise((r) => setTimeout(r, 120));
  }
}

function cancelarEscaner() {
  cerrarCamara();
  history.replaceState(null, '', location.pathname);
  vista('inicio');
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden && flujo) cancelarEscaner();
});

/* ---------- Arranque ---------- */

const acciones = {
  escanear,
  cancelar: cancelarEscaner,
  alternar: () => { if (audio.paused) reproducir(); else audio.pause(); },
  repetir,
  reintentar: () => { if (codigoActual) cargar(codigoActual, true); else vista('inicio'); },
};

document.addEventListener('click', (e) => {
  const boton = e.target.closest('[data-accion]');
  if (boton) acciones[boton.dataset.accion]();
});

const codigoInicial = new URLSearchParams(location.search).get('c');
if (codigoInicial !== null) {
  if (FORMATO_CODIGO.test(codigoInicial)) cargar(codigoInicial, false);
  else fallo('Esta tarjeta no está en la lista.');
}

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
