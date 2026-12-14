"""Crea data/voicebridge.ico da un disegno SVG (solo per chi sviluppa: serve PySide6, già tra le dipendenze).

    python graphics/crea_icona.py graphics/icona.svg

Ogni misura (16, 20, 24, 32, 40, 48, 64, 256 px) è disegnata alla sua dimensione vera, non rimpicciolita
da quella grande: così a 16 px le linee restano nette. Le misure piccole sono BMP a 32 bit (le leggono
tutte le versioni di Windows e NSIS), la 256 è PNG come vuole Windows.
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

MISURE = (16, 20, 24, 32, 40, 48, 64, 256)
RADICE = Path(__file__).resolve().parent.parent


def _disegna(svg: Path, lato: int):
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    img = QImage(lato, lato, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(svg)).render(p, QRectF(0, 0, lato, lato))
    p.end()
    if lato >= 256:
        dati = QByteArray()
        buf = QBuffer(dati)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        return bytes(dati)
    # DIB: intestazione BITMAPINFOHEADER con altezza doppia (colore + maschera), righe dal basso verso l'alto
    pixel = b"".join(bytes(img.constScanLine(y))[: lato * 4] for y in range(lato - 1, -1, -1))
    riga_maschera = ((lato + 31) // 32) * 4
    maschera = b"\x00" * riga_maschera * lato  # trasparenza già nel canale alfa
    intestazione = struct.pack("<IiiHHIIiiII", 40, lato, lato * 2, 1, 32, 0, len(pixel) + len(maschera), 0, 0, 0, 0)
    return intestazione + pixel + maschera


def crea_ico(svg: Path, uscita: Path) -> None:
    immagini = [(lato, _disegna(svg, lato)) for lato in MISURE]
    testa = struct.pack("<HHH", 0, 1, len(immagini))
    posizione = 6 + 16 * len(immagini)
    voci, corpi = b"", b""
    for lato, dati in immagini:
        l = 0 if lato >= 256 else lato
        voci += struct.pack("<BBBBHHII", l, l, 0, 0, 1, 32, len(dati), posizione)
        corpi += dati
        posizione += len(dati)
    uscita.write_bytes(testa + voci + corpi)


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication(sys.argv[:1])
    sorgente = Path(sys.argv[1] if len(sys.argv) > 1 else RADICE / "graphics" / "icona-c.svg")
    crea_ico(sorgente, RADICE / "data" / "voicebridge.ico")
    print(f"data/voicebridge.ico da {sorgente.name}")
