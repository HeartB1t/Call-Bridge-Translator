"""Compatibilità di soundcard con i dispositivi WASAPI che dichiarano un mix format "semplice".

soundcard (0.4.x) chiede a WASAPI il mix format del dispositivo e pretende che sia un WAVEFORMATEXTENSIBLE float32
(wFormatTag 0xFFFE, cbSize 22): altrimenti fallisce con un AssertionError senza messaggio. Alcuni driver, per
esempio il Jabra Link 370 visto sul PC di collaudo, dichiarano invece un WAVEFORMATEX con wFormatTag 0x0003
(IEEE float) e cbSize 0. È un formato valido, ma soundcard non lo accetta; e anche togliendo l'assert scriverebbe
i campi "estesi" oltre i 18 byte allocati da Windows (memoria non sua).

La correzione: se il mix format non è quello atteso, costruiamo noi un WAVEFORMATEXTENSIBLE float32 nuovo, in
memoria nostra, e lo passiamo a IAudioClient::Initialize. In modalità condivisa soundcard chiede già a Windows la
conversione automatica (AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | SRC_DEFAULT_QUALITY), quindi canali e frequenza li
adatta il motore audio di Windows. Per i dispositivi già compatibili si usa il codice originale, invariato.
"""
from __future__ import annotations

import logging
import struct
import sys
import uuid

log = logging.getLogger("voicebridge.audio")

_KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = uuid.UUID("00000003-0000-0010-8000-00aa00389b71")
_installata = False


def _formato_float32_esteso(ffi, canali: int, frequenza: int):
    """WAVEFORMATEXTENSIBLE float32 (40 byte), riempito byte per byte con il layout di mmreg.h.

    Non usiamo la struct dichiarata da soundcard in cffi: non è "packed" (44 byte invece di 40, con un buco dopo
    cbSize), ed è il motivo per cui soundcard confronta valori del GUID "trovati empiricamente". Scriviamo i 40
    byte veri in un buffer nostro e lo passiamo a Windows come puntatore. Il buffer va tenuto vivo dal chiamante."""
    dati = struct.pack(
        "<HHIIHHHHI16s",
        0xFFFE,                     # wFormatTag = WAVE_FORMAT_EXTENSIBLE
        canali,                     # nChannels
        frequenza,                  # nSamplesPerSec
        frequenza * canali * 4,     # nAvgBytesPerSec
        canali * 4,                 # nBlockAlign
        32,                         # wBitsPerSample
        22,                         # cbSize: byte "estesi" dopo WAVEFORMATEX
        32,                         # Samples.wValidBitsPerSample
        (1 << canali) - 1,          # dwChannelMask: i primi N canali
        _KSDATAFORMAT_SUBTYPE_IEEE_FLOAT.bytes_le,
    )
    assert len(dati) == 40
    grezzo = ffi.new("unsigned long long[5]")  # 40 byte allineati a 8
    ffi.buffer(grezzo)[:] = dati
    return grezzo, ffi.cast("WAVEFORMATEXTENSIBLE*", grezzo)


def installa() -> bool:
    """Applica la correzione a soundcard.mediafoundation. Idempotente; non fa nulla fuori da Windows."""
    global _installata
    if _installata or sys.platform != "win32":
        return _installata
    try:
        from soundcard import mediafoundation as mf
    except Exception:  # noqa: BLE001
        return False

    originale = mf._AudioClient.__init__
    ffi, com, ole32 = mf._ffi, mf._com, mf._ole32

    def __init__(self, ptr, samplerate, channels, blocksize, isloopback, exclusive_mode=False):
        pp = ffi.new("WAVEFORMATEXTENSIBLE**")
        com.check_error(ptr[0][0].lpVtbl.GetMixFormat(ptr[0], pp))
        tag, cb = pp[0][0].Format.wFormatTag, pp[0][0].Format.cbSize
        ole32.CoTaskMemFree(pp[0])
        if tag == 0xFFFE and cb == 22:
            return originale(self, ptr, samplerate, channels, blocksize, isloopback, exclusive_mode)

        log.info("mix format WASAPI non esteso (tag 0x%04X, cbSize %d): uso un formato float32 costruito", tag, cb)
        self._ptr = ptr
        if isinstance(channels, int):
            self.channelmap = list(range(channels))
        else:
            self.channelmap = list(channels)
        if list(range(len(set(self.channelmap)))) != sorted(set(self.channelmap)):
            raise TypeError("Su Windows la mappa dei canali deve essere range(0, x).")
        if blocksize is None:
            blocksize = self.deviceperiod[0] * samplerate
        n = len(set(self.channelmap))
        _buffer, fmt = _formato_float32_esteso(ffi, n, int(samplerate))  # _buffer: vivo fino a Initialize
        sharemode = ole32.AUDCLNT_SHAREMODE_EXCLUSIVE if exclusive_mode else ole32.AUDCLNT_SHAREMODE_SHARED
        flags = 0x00100000 | 0x80000000 | 0x08000000 | 0x00080000  # come soundcard: nopersist|autoconvert|SRC|...
        if isloopback:
            flags |= 0x00020000
        durata = int(blocksize / samplerate * 10_000_000)
        com.check_error(ptr[0][0].lpVtbl.Initialize(ptr[0], sharemode, flags, durata, 0, fmt, ffi.NULL))
        self.samplerate = samplerate
        self._idle_start_time = None

    mf._AudioClient.__init__ = __init__
    _installata = True
    return True
