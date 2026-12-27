"""Generar y leer códigos QR con OpenCV."""
import cv2
import numpy as np

MARGEN = 4  # Módulos blancos que exige la norma alrededor del QR


def matriz_qr(texto):
    """Matriz booleana del QR (True = negro), sin margen."""
    ajustes = cv2.QRCodeEncoder.Params()
    ajustes.correction_level = cv2.QRCodeEncoder_CORRECT_LEVEL_M
    negro = cv2.QRCodeEncoder.create(ajustes).encode(texto) == 0
    filas, columnas = np.where(negro.any(1))[0], np.where(negro.any(0))[0]
    return negro[filas[0]:filas[-1] + 1, columnas[0]:columnas[-1] + 1]


def leer_matriz(matriz, escala=8):
    imagen = np.where(np.pad(matriz, MARGEN), 0, 255).astype(np.uint8)
    imagen = cv2.resize(imagen, None, fx=escala, fy=escala, interpolation=cv2.INTER_NEAREST)
    return leer_imagen(imagen)[0]


def leer_imagen(imagen):
    """Devuelve (texto, lado del QR en píxeles). Texto vacío si no lee nada."""
    texto, puntos, _ = cv2.QRCodeDetector().detectAndDecode(imagen)
    if not texto:
        return "", 0.0
    p = puntos.reshape(4, 2)
    return texto, float(np.mean([np.linalg.norm(p[i] - p[(i + 1) % 4]) for i in range(4)]))
