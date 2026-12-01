import os
import struct
import sys
import types
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vb import compat_soundcard_wasapi as compat  # noqa: E402


class _FfiFinto:
    """Quanto basta di cffi per costruire il formato senza Windows."""

    def __init__(self):
        self.memoria = None

    def new(self, tipo):
        assert tipo == "unsigned long long[5]"
        self.memoria = bytearray(40)
        return self.memoria

    def buffer(self, obj):
        return memoryview(obj)

    def cast(self, tipo, obj):
        return (tipo, obj)


class TestFormatoCostruito(unittest.TestCase):
    def test_layout_waveformatextensible_float32(self):
        ffi = _FfiFinto()
        grezzo, fmt = compat._formato_float32_esteso(ffi, 1, 48000)
        self.assertEqual(fmt[0], "WAVEFORMATEXTENSIBLE*")
        b = bytes(grezzo)
        self.assertEqual(len(b), 40)
        tag, canali, sr, byte_s, blocco, bit, cb, validi, maschera = struct.unpack_from("<HHIIHHHHI", b)
        self.assertEqual((tag, canali, sr, byte_s, blocco, bit, cb, validi, maschera),
                         (0xFFFE, 1, 48000, 192000, 4, 32, 22, 32, 1))
        self.assertEqual(uuid.UUID(bytes_le=b[24:40]), uuid.UUID("00000003-0000-0010-8000-00aa00389b71"))

    def test_stereo_maschera_canali(self):
        grezzo, _ = compat._formato_float32_esteso(_FfiFinto(), 2, 16000)
        self.assertEqual(struct.unpack_from("<I", bytes(grezzo), 20)[0], 0b11)


class TestInstalla(unittest.TestCase):
    """La correzione dentro un soundcard.mediafoundation finto: quale strada prende e cosa passa a Initialize."""

    def prova(self, tag: int, cb: int, loopback: bool = False):
        chiamate = {"originale": 0, "initialize": None, "liberato": 0}

        class AudioClient:
            def __init__(self, ptr, samplerate, channels, blocksize, isloopback, exclusive_mode=False):
                chiamate["originale"] += 1

        ffi = _FfiFinto()
        ffi.NULL = None
        ffi_new = ffi.new

        def new(tipo):
            return [None] if tipo == "WAVEFORMATEXTENSIBLE**" else ffi_new(tipo)
        ffi.new = new

        mix = types.SimpleNamespace(Format=types.SimpleNamespace(wFormatTag=tag, cbSize=cb))

        def get_mix_format(_this, pp):
            pp[0] = [mix]
            return 0

        def initialize(_this, sharemode, flags, durata, periodo, fmt, sessione):
            chiamate["initialize"] = (sharemode, flags, durata, bytes(fmt[1]))
            return 0

        vtbl = types.SimpleNamespace(GetMixFormat=get_mix_format, Initialize=initialize)
        ptr = [[types.SimpleNamespace(lpVtbl=vtbl)]]
        ole32 = types.SimpleNamespace(AUDCLNT_SHAREMODE_SHARED=0, AUDCLNT_SHAREMODE_EXCLUSIVE=1,
                                      CoTaskMemFree=lambda _p: chiamate.__setitem__("liberato", chiamate["liberato"] + 1))
        mf = types.SimpleNamespace(_AudioClient=AudioClient, _ffi=ffi, _ole32=ole32,
                                   _com=types.SimpleNamespace(check_error=lambda hr: None))
        pacchetto = types.ModuleType("soundcard")
        pacchetto.mediafoundation = mf
        with mock.patch.dict(sys.modules, {"soundcard": pacchetto, "soundcard.mediafoundation": mf}), \
                mock.patch.object(sys, "platform", "win32"), mock.patch.object(compat, "_installata", False):
            self.assertTrue(compat.installa())
            client = AudioClient(ptr, 48000, 1, 24000, loopback)
        return client, chiamate

    def test_dispositivo_compatibile_usa_il_codice_originale(self):
        _, chiamate = self.prova(0xFFFE, 22)
        self.assertEqual(chiamate["originale"], 1)
        self.assertIsNone(chiamate["initialize"])

    def test_jabra_float_semplice(self):
        client, chiamate = self.prova(0x0003, 0, loopback=True)
        self.assertEqual(chiamate["originale"], 0)
        self.assertEqual(chiamate["liberato"], 1)
        sharemode, flags, durata, fmt = chiamate["initialize"]
        self.assertEqual(sharemode, 0)
        self.assertTrue(flags & 0x80000000 and flags & 0x08000000 and flags & 0x00020000)  # autoconvert, SRC, loopback
        self.assertEqual(durata, 5_000_000)  # 0,5 s in unità da 100 ns
        self.assertEqual(struct.unpack_from("<HHI", fmt), (0xFFFE, 1, 48000))
        self.assertEqual((client.samplerate, client.channelmap), (48000, [0]))


if __name__ == "__main__":
    unittest.main()
