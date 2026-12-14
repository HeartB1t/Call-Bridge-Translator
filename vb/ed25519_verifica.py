"""Ed25519 (RFC 8032) in Python puro, senza librerie esterne: firma e verifica.

Serve all'aggiornamento verificato: il file che descrive la versione nuova è firmato con una chiave privata che
non lascia mai il PC di chi pubblica; Call Bridge Translator contiene solo la chiave pubblica e accetta l'aggiornamento solo
se la firma torna. È l'implementazione di riferimento della RFC 8032 (sezione 6), lenta ma corretta: si usa una
volta per controllo, su pochi byte. La firma (`firma`) serve solo allo strumento di pubblicazione.
"""
from __future__ import annotations

import hashlib

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _h(m: bytes) -> int:
    return int.from_bytes(hashlib.sha512(m).digest(), "little")


def _somma(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    aa = (y1 - x1) * (y2 - x2) % _P
    bb = (y1 + x1) * (y2 + x2) % _P
    cc = 2 * t1 * t2 * _D % _P
    dd = 2 * z1 * z2 % _P
    e, f, g, h = bb - aa, dd - cc, dd + cc, bb + aa
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _per(s: int, punto):
    q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            q = _somma(q, punto)
        punto = _somma(punto, punto)
        s >>= 1
    return q


def _uguali(a, b) -> bool:
    x1, y1, z1, _ = a
    x2, y2, z2, _ = b
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def _x_da_y(y: int, segno: int):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    if x2 == 0:
        return None if segno else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _I % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != segno:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_G = (_x_da_y(_GY, 0), _GY, 1, _x_da_y(_GY, 0) * _GY % _P)


def _comprimi(punto) -> bytes:
    x, y, z, _ = punto
    zi = pow(z, _P - 2, _P)
    x, y = x * zi % _P, y * zi % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decomprimi(s: bytes):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    segno = y >> 255
    y &= (1 << 255) - 1
    x = _x_da_y(y, segno)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _segreto(privata: bytes) -> tuple[int, bytes]:
    h = hashlib.sha512(privata).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def pubblica(privata: bytes) -> bytes:
    if len(privata) != 32:
        raise ValueError("la chiave privata Ed25519 è di 32 byte")
    return _comprimi(_per(_segreto(privata)[0], _G))


def firma(privata: bytes, messaggio: bytes) -> bytes:
    a, prefisso = _segreto(privata)
    a_byte = _comprimi(_per(a, _G))
    r = _h(prefisso + messaggio) % _L
    r_byte = _comprimi(_per(r, _G))
    s = (r + _h(r_byte + a_byte + messaggio) * a) % _L
    return r_byte + int.to_bytes(s, 32, "little")


def verifica(chiave_pubblica: bytes, messaggio: bytes, firma_: bytes) -> bool:
    """True solo se `firma_` è una firma valida di `messaggio` per `chiave_pubblica`. Mai eccezioni."""
    try:
        if len(chiave_pubblica) != 32 or len(firma_) != 64:
            return False
        a = _decomprimi(chiave_pubblica)
        r = _decomprimi(firma_[:32])
        if a is None or r is None:
            return False
        s = int.from_bytes(firma_[32:], "little")
        if s >= _L:
            return False
        h = _h(firma_[:32] + chiave_pubblica + messaggio) % _L
        return _uguali(_per(s, _G), _somma(r, _per(h, a)))
    except Exception:  # noqa: BLE001 - qualunque dato strano = firma non valida
        return False
