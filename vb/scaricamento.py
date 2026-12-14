"""Scaricamento dei modelli con avanzamento, tempo massimo, ripresa e verifica.

Perché non `piper.download_voices`: usa urlopen senza tempo massimo, quindi una connessione che si ferma
resta appesa per sempre (prova del setup 1.7.3 in Windows Sandbox: passo 5 fermo 15 minuti senza un numero),
e scrive direttamente il file finale, così un file a metà sembrerebbe una voce già scaricata.

Qui:
  - ogni lettura ha un tempo massimo (`ferma_dopo`): se per tanti secondi non arriva niente si riprova;
  - si riprende da dove si era arrivati (intestazione Range), fino a `tentativi` volte;
  - si scrive in «<nome>.parziale» e si rinomina solo quando la lunghezza torna;
  - se Hugging Face dichiara l'impronta SHA-256 del file (X-Linked-Etag, per i file grandi), la si controlla;
  - si seguono solo rinvii HTTPS verso Hugging Face e il suo CDN;
  - l'avanzamento dice MB fatti, totali e velocità.
"""
from __future__ import annotations

import collections
import hashlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from .interfaccia import t as _t

HOST_AMMESSI = ("huggingface.co", "hf.co")
URL_VOCE_PIPER = ("https://huggingface.co/rhasspy/piper-voices/resolve/main/{famiglia}/{codice}/{nome}/{qualita}/"
                  "{codice}-{nome}-{qualita}{estensione}?download=true")
_VOCE = re.compile(r"^(?P<famiglia>[a-z]{2,3})_(?P<regione>[A-Z]{2})-(?P<nome>[a-z0-9_]+)-(?P<qualita>[a-z_]+)$")
_SHA256 = re.compile(r'^"?([0-9a-f]{64})"?$')


# Una voce Piper per lingua (1.10: tutte quelle del catalogo ufficiale con una voce per una lingua di Whisper).
# Una voce si offre e si scarica solo se le impronte dei suoi due file sono fissate qui sotto.
VOCI_PIPER: dict[str, str] = {
    "af": "af_ZA-google-medium",
    "ar": "ar_JO-clartts-medium",
    "bg": "bg_BG-dimitar-medium",
    "bn": "bn_BD-google-medium",
    "ca": "ca_ES-upc_ona-medium",
    "cs": "cs_CZ-jirka-medium",
    "cy": "cy_GB-bu_tts-medium",
    "da": "da_DK-talesyntese-medium",
    "de": "de_DE-thorsten-medium",
    "el": "el_GR-joy-medium",
    "en": "en_US-lessac-medium",
    "es": "es_ES-davefx-medium",
    "et": "et_EE-news-medium",
    "eu": "eu_ES-antton-medium",
    "fa": "fa_IR-amir-medium",
    "fi": "fi_FI-harri-medium",
    "fr": "fr_FR-siwis-medium",
    "gu": "gu_IN-google-medium",
    "he": "he_IL-saspeech-medium",
    "hi": "hi_IN-pratham-medium",
    "hu": "hu_HU-anna-medium",
    "hy": "hy_AM-gor-medium",
    "id": "id_ID-news_tts-medium",
    "is": "is_IS-bui-medium",
    "it": "it_IT-paola-medium",
    # "ja": "ja_JP-hi_fi_captain-medium" tolta: richiede pyopenjtalk, che non è nel pacchetto (prova 1.11.97:
    # «No module named 'pyopenjtalk'»). Il giapponese resta coi sottotitoli.
    "ka": "ka_GE-natia-medium",
    "kk": "kk_KZ-issai-high",
    "kn": "kn_IN-google-medium",
    "ko": "ko_KR-kss-medium",
    "lb": "lb_LU-marylux-medium",
    "lt": "lt_LT-ingute-medium",
    "lv": "lv_LV-aivars-medium",
    "ml": "ml_IN-arjun-medium",
    "mr": "mr_IN-google-medium",
    "ne": "ne_NP-chitwan-medium",
    "nl": "nl_NL-mls-medium",
    "no": "no_NO-nvcc-medium",
    "pl": "pl_PL-darkman-medium",
    "pt": "pt_BR-faber-medium",
    "ro": "ro_RO-mihai-medium",
    "ru": "ru_RU-irina-medium",
    "si": "si_LK-google-medium",
    "sk": "sk_SK-lili-medium",
    "sl": "sl_SI-artur-medium",
    "sq": "sq_AL-edon-medium",
    "sr": "sr_RS-serbski_institut-medium",
    "sv": "sv_SE-nst-medium",
    "sw": "sw_CD-lanfrica-medium",
    "ta": "ta_IN-google-medium",
    "te": "te_IN-maya-medium",
    "th": "th_TH-tsync2-medium",
    "tr": "tr_TR-dfki-medium",
    "uk": "uk_UA-ukrainian_tts-medium",
    "ur": "ur_PK-aegis_female-medium",
    "uz": "uz_UZ-cv30fd02-medium",
    "vi": "vi_VN-vais1000-medium",
    "zh": "zh_CN-huayan-medium",
}
VOCI_PREDEFINITE = {"en": VOCI_PIPER["en"], "it": VOCI_PIPER["it"]}   # sempre scaricate dalla configurazione

# Impronte SHA-256 fissate nel codice per le voci predefinite: un file diverso (troncato, alterato, o cambiato
# sul sito) viene scartato, invece di registrarne l'impronta al primo scaricamento.
# (Scaricate da huggingface.co/rhasspy/piper-voices il 4/12/2026; per i .onnx coincidono con X-Linked-Etag.)
IMPRONTE_VOCI: dict[str, str] = {
    "en_US-lessac-medium.onnx": "5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f",       # 63201294 B
    "en_US-lessac-medium.onnx.json": "efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0",  # 4885 B
    "it_IT-paola-medium.onnx": "f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20",        # 63221984 B
    "it_IT-paola-medium.onnx.json": "10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa",   # 6114 B
    # 1.10: le altre lingue (catalogo rhasspy/piper-voices, impronte prese da un PC Windows l'11/12/2026:
    # .onnx dall'oid LFS di Hugging Face, .onnx.json scaricato e calcolato; en e it coincidono con quelle sopra)
    "af_ZA-google-medium.onnx": "ba17e4a57f2f4a9da5947bc0066c461d2684a36d4085faf63c434ae8ce8ff795",  # 76768179 B
    "af_ZA-google-medium.onnx.json": "afa86761f3c6738bea27e20fa8174df0ce1f021b5a8d3504d9358880b1f53155",
    "ar_JO-clartts-medium.onnx": "51b34b7b88800a6c76ec6e7ea9a6f968b7c8a76803ca7cf4410b0fc801bc8a09",  # 63221984 B
    "ar_JO-clartts-medium.onnx.json": "45a33261eefcb92547bda8a2dd3b3071dc3be1b55a9bdaed266a0dd2deb189bd",
    "bg_BG-dimitar-medium.onnx": "2305bc55def71c799fbfc866d15415f57a3465097b7bf9be41a14a26574ad6f3",  # 63221984 B
    "bg_BG-dimitar-medium.onnx.json": "5e604812cfc68864643ae2b76bdfaea24142afb21f1830f099f2362a3280d514",
    "bn_BD-google-medium.onnx": "825dd8c2315957e0287a14b9744eca1852a688bc369ae33cf8d005b28d9e4ab1",  # 76782515 B
    "bn_BD-google-medium.onnx.json": "d33f871f293f8351498884ee61b23eba39daf92e760e997d7532d819258788fb",
    "ca_ES-upc_ona-medium.onnx": "d210b23fe4752d116136c34c47fe4777ddb78d79dd5076a50a483034d5df0e1d",  # 63221984 B
    "ca_ES-upc_ona-medium.onnx.json": "b3c310d1a0dacf092ffdf3f2fd7b797ce18d33ebe70e34cf9033a91c9053741d",
    "cs_CZ-jirka-medium.onnx": "9bc0b76bb8f26e1d542bf7ed2ce8a6c764605a5f6edcc7663bd637d0b684c5d9",  # 63221984 B
    "cs_CZ-jirka-medium.onnx.json": "0f3e02a631b1c17b4d6bb2fda7f113d5d52788c6494884f4e376b4b6f50cea1e",
    "cy_GB-bu_tts-medium.onnx": "411b513cd35975b4248cbaa8e3e5a9d9a3b8db6b77680b821e37b75d984be329",  # 77061326 B
    "cy_GB-bu_tts-medium.onnx.json": "c318e3b8700b8eb4ed5deb276872b036dcb67e2882cc8dfb2d59d4a64018b285",
    "da_DK-talesyntese-medium.onnx": "b9271efd25f7b8494bbd28d48dd675c8c119daa284f3ee488008935f515f1241",  # 63201294 B
    "da_DK-talesyntese-medium.onnx.json": "89fe13bd251406cc0088570d103ea7ac35823211d8466faf913268ab8506f41b",
    "de_DE-thorsten-medium.onnx": "fd270eb3d1ebf91d763f8a0f949b1b1bebdfefaea18c3aaf8577dd34536e064f",  # 63221984 B
    "de_DE-thorsten-medium.onnx.json": "e5bb7410dcbbcc0be6f4544f6bc66612b315ab5cb3099ec44bb46d860bc7cca9",
    "el_GR-joy-medium.onnx": "31b1d51dc72dd43a5429b67798e27599f8cdcfce8a80265bc6f50d932bf144bc",  # 63516050 B
    "el_GR-joy-medium.onnx.json": "451a8885a0ea72e4432fffe22e65a75bbd2e65f6757273d1a5a9ed8a3419852e",
    "es_ES-davefx-medium.onnx": "d2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07",  # 63221984 B
    "es_ES-davefx-medium.onnx.json": "7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256",
    "et_EE-news-medium.onnx": "e4a55ec42364c5a2d060bf51ef7525b141b24cd56426f61a3702b44f68f5f21f",  # 76757937 B
    "et_EE-news-medium.onnx.json": "281235a43df750a5ca3edc0c752a74c3487e63609c53468a7fce1d4b93d161af",
    "eu_ES-antton-medium.onnx": "74b6685ac2f99414c69f7bee2578993e683943d98ceab61b77c16ba6a4406db3",  # 63221984 B
    "eu_ES-antton-medium.onnx.json": "a2acbda86fa93b70e695a92f8aa2f987a48ab52db04337758c4a3bab63c4dba2",
    "fa_IR-amir-medium.onnx": "e8c2f4c8381bec787bec81cedf6d0b32ddeb5eaeb136cc1c554014614eefe443",  # 63221984 B
    "fa_IR-amir-medium.onnx.json": "fd8f253ea8b1233416d13fecc224ac72aede19e6eaf10a8ec9002dae46969130",
    "fi_FI-harri-medium.onnx": "315cd970fc5e3dbae98998cbe9926527196c0a3ebdc7e02e21bd9e7325fd085b",  # 63221984 B
    "fi_FI-harri-medium.onnx.json": "716ad6fd8cadcdf2f926e76d6f5ce757a93a3fe55e78077319006ea27e60777f",
    "fr_FR-siwis-medium.onnx": "b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef",  # 63221984 B
    "fr_FR-siwis-medium.onnx.json": "3b3efdbcdcae930c40d8255527170ec5c87bf05e510b67f53d75fd028df40f43",
    "gu_IN-google-medium.onnx": "3286099de6e8850145f4a0fc8e4b294b7f3120af77e756e4fa71b4329bbb04d7",  # 76821427 B
    "gu_IN-google-medium.onnx.json": "056138f67848530afde5aa781c5a8df655574a1d86710b380cfe62f81ebd3de2",
    "he_IL-saspeech-medium.onnx": "45a5fe1f4dc027fdd39d3a2ce80242580f234ae6319b6e8c67f6966e4cc4fe23",  # 63221984 B
    "he_IL-saspeech-medium.onnx.json": "8890c2f49f9deb82ec8bc8f4a4df36abeb0fc31383be638bbb0977ed96457cbe",
    "hi_IN-pratham-medium.onnx": "169964b0871667f6793416d4b35e97357a68ba1ad01df8580c28048989ee7693",  # 63516050 B
    "hi_IN-pratham-medium.onnx.json": "b68edd2cd7950dd436314013b7cd12e9699e5a3f6fe5af5af94294cf6aa7b9fd",
    "hu_HU-anna-medium.onnx": "134086669d0c0565672a4d9db812d8a8578d8dfc8f675a3f730456cf535bd1f2",  # 63221984 B
    "hu_HU-anna-medium.onnx.json": "29471452aad97f5d6143c2fe346bf205cb0e42acdb7b6595413695d792efe5e5",
    "hy_AM-gor-medium.onnx": "1c91fc33fecbbfc6b7921f9d11fd7487a859053a3a1987147f5c361155b89e7c",  # 63511038 B
    "hy_AM-gor-medium.onnx.json": "01a8458d4ff226fac1b7dc7b1f619851fdbc8a9bd09d6a604e65e304c9600c2e",
    "id_ID-news_tts-medium.onnx": "8c57c071ceef15308b56d7a6860b096d4c85d18195ad62fb118bfa7e7e48163f",  # 63221984 B, rifatta dall'autore il 12/12/2026
    "id_ID-news_tts-medium.onnx.json": "aaf5db003f2cfcd478340b52abe7cdea2f68dbdfe503c677f03470fa4f90b8fd",
    "is_IS-bui-medium.onnx": "3a645b2d2850e4098f01f3765cece931836c03741e01a5cc514d09d39d37c05c",  # 76495465 B
    "is_IS-bui-medium.onnx.json": "3cae728572fbb397713d047f2299247bb76b62639d9dfdcd65b26c578b8aba45",
    "ja_JP-hi_fi_captain-medium.onnx": "03353b7ccece261223ad74de482eb7fcc7477214eae481e4202350529082258c",  # 76753841 B
    "ja_JP-hi_fi_captain-medium.onnx.json": "e798dc33c968722517210bf9001330db7a0bf662dc55f68732663d1e46b3e3cb",
    "ka_GE-natia-medium.onnx": "2bedd3b2218b304cc35aabecfe32cdbe891b3fa434f10e22d01d5abc9c628243",  # 63221984 B
    "ka_GE-natia-medium.onnx.json": "1971e91a704c2ff382ab0fb09076a7d8a0f5094aecfa25f827428155752e0bbd",
    "kk_KZ-issai-high.onnx": "4dee767c893e8535da821447d12cb030e3569e11254c14030a1da5d8b2222c16",  # 127864258 B
    "kk_KZ-issai-high.onnx.json": "eb145ac8712b87beda9f0266e95b98cad76acce89d4626cd8b1408234e9842f0",
    "kn_IN-google-medium.onnx": "f64afb21c0545537f03606f86ea9870235184da53947b4f7c3d4286fb5a9a7b3",  # 76841907 B
    "kn_IN-google-medium.onnx.json": "f9f94a32811703e658f19fa0d7cfa3a11301be6d145922fcecc0427b38bfc7b4",
    "ko_KR-kss-medium.onnx": "4c734a734ae97d708ef94f147ad920d92b625a8a195b2c045ab3064c29ee0281",  # 63221984 B
    "ko_KR-kss-medium.onnx.json": "e48e17b31111ab49e1f2f22cd93954fb0cfdd22a5df338673ef776fd4d4d6508",
    "lb_LU-marylux-medium.onnx": "ba78fbb64da6a61ceb3fc74343e05a0968508a8bee54ec42d61b7be767caa07c",  # 63221984 B
    "lb_LU-marylux-medium.onnx.json": "450afd2a8965cdb71896315fb70ddcfb20701cd73653f9b7fadb1764e38fa29e",
    "lt_LT-ingute-medium.onnx": "31bdf1df5339e7da0e0f8c8e847e0f9e720bb732c0ffc7fb3d81970844b441d8",  # 63516051 B
    "lt_LT-ingute-medium.onnx.json": "cb6bf9b42cf203a54d4a87ab7ea6a44e49286da78fa813db5f6d6f7de5034602",
    "lv_LV-aivars-medium.onnx": "9d855a47c22e2b94795be9e0eb9e8c4c02ce251dc89461dede94de20ff08bd8e",  # 63511038 B
    "lv_LV-aivars-medium.onnx.json": "08ae2c297be8aa04f15f3f97b7ffeae0146b30b0bd8f7baebcdc46bc2c2f33dc",
    "ml_IN-arjun-medium.onnx": "c8757f68de367318b550f9aaf792fda42c38fb818e6969ca6698d7e6fe6f783e",  # 63221984 B
    "ml_IN-arjun-medium.onnx.json": "c75f0ad795462f6ac30a4461b46e0dce355794a329b19735ea57f270ef556a4b",
    "mr_IN-google-medium.onnx": "c6a6e32a2e0791e0651a2df6758c46d06f1edf7c7041a0c2671657836343ccf0",  # 76768179 B
    "mr_IN-google-medium.onnx.json": "69f67397abae6715d0f44366437817d7cbf8b3d72fe293be07d712f5979b05cc",
    "ne_NP-chitwan-medium.onnx": "093c497b0cbe9385bb3af2f2cf3fbc400fe1e07803b2ab43e369c49991ba7e82",  # 63221984 B
    "ne_NP-chitwan-medium.onnx.json": "809d4d4b8656e85d9cb3aa48c716f3459e2c585609a22918558f2367e627e7b3",
    "nl_NL-mls-medium.onnx": "88312e0fbf505b87caf2373d94c1384892e86b1bf2ee482cf65dc8ba179cc7d3",  # 76584246 B
    "nl_NL-mls-medium.onnx.json": "6ddb215d38f1392ab935ad45441b82ada1eeae0452a2d6849ed71ea4f2e0aa63",
    "no_NO-nvcc-medium.onnx": "3f51702946d9544898440a1a66906155661a9d680ee103130ff68f73360b512e",  # 76770227 B
    "no_NO-nvcc-medium.onnx.json": "98410e911e5a9076ac4677a79b08b20f98c54f550c4388e29978f6bafa32b83d",
    "pl_PL-darkman-medium.onnx": "cf757ee307e3a7c23d5d8f69934deab51683d01c1c6be376d3e13146020f1530",  # 63221984 B
    "pl_PL-darkman-medium.onnx.json": "1208a7d257daba8d0a421e9f55ec8210db009d785cd4f7e0b0c9936b3168f1a0",
    "pt_BR-faber-medium.onnx": "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc",  # 63221984 B
    "pt_BR-faber-medium.onnx.json": "6b6801319e5a70aa4d75c63343515f55d1cd671ecd1ac511586bc16216812261",
    "ro_RO-mihai-medium.onnx": "ac9e1be65c059279c53500f11e8c276657c7e48a2d33b733add35dbe75748e29",  # 63221984 B
    "ro_RO-mihai-medium.onnx.json": "676076b40563fd494fca394265b0a90f9a984f2949b89ed3c83447917b3e8f3a",
    "ru_RU-irina-medium.onnx": "4b728cb782e535c3042df35a7f29c08a720e72ceb3ad681d5bc786db4011fadd",  # 63221984 B
    "ru_RU-irina-medium.onnx.json": "f525573fbc96f2f8c07cb4a1299496bd1aee3b807c81a27f408a6a282310491f",
    "si_LK-google-medium.onnx": "dc957b3851683c0f036490bf4cd5e951faa7bc6cf207a539dd9f54427abdd530",  # 76772275 B
    "si_LK-google-medium.onnx.json": "6f058dca09261ad6619b2724c322c5a5f3aa8f9182e8f7ce0e436baabbfdc33c",
    "sk_SK-lili-medium.onnx": "5e157712483b66d99289e663ca5728bceb4b4e48d84d837c58796b2f9690de16",  # 63221984 B
    "sk_SK-lili-medium.onnx.json": "3dd2ed090b681d8ddd9117c8413d9c8a5b56e6845b7bdcae8e2269447917e464",
    "sl_SI-artur-medium.onnx": "9222ed93ef425524ad4be0b083369af8ea8db18455576a6016b154192f4ed38c",  # 63200492 B
    "sl_SI-artur-medium.onnx.json": "741283430f1fa2be5c61717c6f1fe795a7b9f537491927340dd12f90f3b3cc04",
    "sq_AL-edon-medium.onnx": "5d0ae8af36a00ac6813517b2af47bc4cda42e88ece04f6076ae3b0f5479c57c8",  # 63511038 B
    "sq_AL-edon-medium.onnx.json": "e9ee77beea52d8042bca589448bb48033ac0f7c1d86daee84ad1d5692d1270f7",
    "sr_RS-serbski_institut-medium.onnx": "d7003890cf596e653f660a4fd97fd17f57f1eceb6d9727abad9cd76d2fda0d80",  # 76733615 B
    "sr_RS-serbski_institut-medium.onnx.json": "39ad6531b46ac629c0bed10aa9205dd2431e2dab3808b8535808711db87c2bc0",
    "sv_SE-nst-medium.onnx": "df011f56825a59dd1efc080c38a65a1ef70407e60f63050e9246f43a3d7e471e",  # 63104526 B
    "sv_SE-nst-medium.onnx.json": "d45dd74cbb4eca58694bf04a97e243044092476f28a55ae26424f0653086980a",
    "sw_CD-lanfrica-medium.onnx": "24c66f055c046d9c6ca550178aecfec016259a5b9c64d4c56724efeeea4b2ed5",  # 63221984 B
    "sw_CD-lanfrica-medium.onnx.json": "ca83a8372a7ad5873de00ba3bc7c69110507355407a5faf3e192f5969fb174ad",
    "ta_IN-google-medium.onnx": "1a2c7e0e2aa79dc5992dd4c09a49e780d6604faa71b9e2219d0ea863c760f523",  # 76831667 B
    "ta_IN-google-medium.onnx.json": "f6eea46edf7d9b055b4630baa0f6b1ad86c09d858a981815780c61f906404846",
    "te_IN-maya-medium.onnx": "002f00fa441e8c2d8b60d3489d33773696aff084afa6d2ceec450c6e3ab0b719",  # 63221984 B
    "te_IN-maya-medium.onnx.json": "645ac8f3810429be4d179f7d1d1927411ef0c1cfd05cbdd959e14fac3256bd92",
    "th_TH-tsync2-medium.onnx": "9ffac13ddf0996c0016e0447c40017562221fd8ecd6f2a7682100d7b43d5aede",  # 63221984 B
    "th_TH-tsync2-medium.onnx.json": "e0585782a8e6aa10d4ef290a8f41baf4b047feb0ff2dfda602773823142350d4",
    "tr_TR-dfki-medium.onnx": "2a1eeca0c95bbd0b941544c78f2e70403c12498f6f19a6b61c3f95aa2fed8e25",  # 63221984 B, rifatta dall'autore l'11/12/2026
    "tr_TR-dfki-medium.onnx.json": "78a1d043af1f005527a76cccdde27bd628264db66069f179631288cfc7c92094",
    "uk_UA-ukrainian_tts-medium.onnx": "7920419ac5f6fd8b6450520f24b52ed5a319cb53dd018fbcd71c9e079cbac84f",  # 76735663 B
    "uk_UA-ukrainian_tts-medium.onnx.json": "4e96e72917ca9b94edc77d6ccfee03a73f450ba2fc1ca93c2e562bc014e5aa55",
    "ur_PK-aegis_female-medium.onnx": "3ec306035cfd0bbc22342fee5890450708a16dd231809522731678aa583c961f",  # 63515589 B
    "ur_PK-aegis_female-medium.onnx.json": "a8385c217a7e276acf5234bf01dbd0adb007a57c32ffbcc57d2db7eac3979bb6",
    "uz_UZ-cv30fd02-medium.onnx": "17f58be9ccfdb33330a7cee6ebb4729458779f62fe030f8d1147f6135ba65e27",  # 63221984 B
    "uz_UZ-cv30fd02-medium.onnx.json": "f13b4ecac252ba5fead4284b16c16deac54fbe5474c6839690ac8baa52ee8800",
    "vi_VN-vais1000-medium.onnx": "0567643f67b8329a46b3f0b549befc58e1e7e21ef558677768068d23a41d8471",  # 63221984 B
    "vi_VN-vais1000-medium.onnx.json": "19240ab1eb13e5eb9c7dd00f9d1de5db08ff88d591c5008cbd24f1a25f51e13a",
    "zh_CN-huayan-medium.onnx": "9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d",  # 63201294 B
    "zh_CN-huayan-medium.onnx.json": "d521dc45504a8ccc99e325822b35946dd701840bfb07e3dbb31a40929ed6a82b",
}


class ErroreScaricamento(RuntimeError):
    def __init__(self, messaggio: str, non_ammesso: bool = False):
        super().__init__(messaggio)
        self.non_ammesso = non_ammesso   # indirizzo vietato: inutile riprovare (il messaggio è tradotto)


def voce_piper_per(lingua: str) -> str | None:
    """Il nome della voce Piper per la lingua, solo se si può scaricare con le impronte fissate."""
    voce = VOCI_PIPER.get(lingua)
    if voce and all(f"{voce}{e}" in IMPRONTE_VOCI for e in (".onnx", ".onnx.json")):
        return voce
    return None


def _host_ammesso(url: str) -> bool:
    parti = urllib.parse.urlsplit(url)
    host = (parti.hostname or "").lower()
    return parti.scheme == "https" and any(host == h or host.endswith("." + h) for h in HOST_AMMESSI)


class _Rinvii(urllib.request.HTTPRedirectHandler):
    """Segue i rinvii solo verso Hugging Face in HTTPS e ricorda le intestazioni della prima risposta
    (lì c'è l'impronta SHA-256 dichiarata del file)."""

    def __init__(self):
        super().__init__()
        self.prime_intestazioni = None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.prime_intestazioni is None:
            self.prime_intestazioni = headers
        if not _host_ammesso(newurl):
            raise ErroreScaricamento(_t('rinvio verso un indirizzo non ammesso: {hostname}', hostname=urllib.parse.urlsplit(newurl).hostname),
                                     non_ammesso=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _mb(byte: float) -> str:
    return f"{byte / 1e6:.0f}" if byte >= 10e6 else f"{byte / 1e6:.1f}".replace(".", ",")


def testo_avanzamento(etichetta: str, fatto: int, totale: int | None, velocita: float) -> str:
    v = f"{velocita / 1e6:.1f} MB/s".replace(".", ",") if velocita >= 1e5 else f"{velocita / 1e3:.0f} kB/s"
    if totale:
        resto = (totale - fatto) / velocita if velocita > 0 else 0
        stima = f", circa {int(resto // 60)} min {int(resto % 60)} s" if velocita > 0 and resto >= 5 else ""
        return f"{etichetta}: {_mb(fatto)} di {_mb(totale)} MB ({v}{stima})"
    return f"{etichetta}: {_mb(fatto)} MB ({v})"


def impronta(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blocco)
    return h.hexdigest()


class _Lenta(Exception):
    """La connessione è viva ma lentissima: conviene chiuderla e aprirne un'altra."""


def scarica_file(url: str, destinazione: Path, etichetta: str, avanzamento=None, ferma_dopo: float = 30.0,
                 tentativi: int = 4, attesa: str | None = None, lenta_sotto: float = 150_000, crollo_sotto: float = 1_000_000,
                 finestra: float = 5.0, riaperture: int = 8, _apri=None) -> Path:
    """Scarica `url` in `destinazione`. avanzamento(testo, frazione 0-1 o None). Solleva ErroreScaricamento.

    Connessione viva ma lentissima (prova della 1.7.5: 31 kB/s per la seconda voce, mentre lo stesso file dallo
    stesso PC arriva in 55 s): la velocità è una media mobile sugli ultimi `finestra` secondi (non dall'inizio,
    che reagiva tardi e mostrava stime come «124 min»). Dopo i primi `finestra` secondi della connessione, se
    quella media scende sotto `lenta_sotto` byte/s, oppure sotto un quarto del picco della stessa connessione
    (picco di almeno 600 kB/s e media sotto `crollo_sotto`, 1 MB/s: nella prova della 1.7.7 la regola del picco
    da sola riapriva anche a 3700 kB/s), si chiude e si riapre riprendendo dal punto raggiunto, fino a `riaperture`
    volte: spesso la nuova connessione finisce su un altro server del CDN e chiude il file in pochi secondi
    (misure sul PC: 3,5 s dopo la riapertura). Dopo l'ultima riapertura si continua com'è, senza fermarsi."""
    if not _host_ammesso(url):
        raise ErroreScaricamento(_t('indirizzo non ammesso: {url}', url=url), non_ammesso=True)
    destinazione = Path(destinazione)
    parziale = destinazione.with_name(destinazione.name + ".parziale")
    totale = None
    dichiarata = None
    ultimo_errore = None
    riuscito = False
    tentativo, lente = 0, 0
    while tentativo < tentativi:
        tentativo += 1
        gia = parziale.stat().st_size if parziale.exists() else 0
        rinvii = _Rinvii()
        apri = _apri or urllib.request.build_opener(urllib.request.ProxyHandler(), rinvii).open
        richiesta = urllib.request.Request(url, headers={"User-Agent": "CallBridgeTranslator", "Accept-Encoding": "identity"})
        if gia:
            richiesta.add_header("Range", f"bytes={gia}-")
        try:
            with apri(richiesta, timeout=ferma_dopo) as r:
                if rinvii.prime_intestazioni is not None and dichiarata is None:
                    m = _SHA256.match(rinvii.prime_intestazioni.get("X-Linked-Etag", "") or "")
                    dichiarata = m.group(1) if m else None
                stato = getattr(r, "status", 200)
                if gia and stato != 206:  # il server ricomincia da capo: si butta il pezzo vecchio
                    gia = 0
                lunghezza = r.headers.get("Content-Length")
                if lunghezza and lunghezza.isdigit():
                    totale = gia + int(lunghezza)
                fatto, inizio, ultimo_avviso = gia, time.monotonic(), 0.0
                campioni = collections.deque([(inizio, fatto)])  # (istante, byte) degli ultimi `finestra` s
                picco = 0.0
                with open(parziale, "ab" if gia else "wb") as f:
                    while True:
                        blocco = r.read(16 * 1024)  # blocchi piccoli: la decisione arriva presto anche se lenta
                        if not blocco:
                            break
                        f.write(blocco)
                        fatto += len(blocco)
                        adesso = time.monotonic()
                        campioni.append((adesso, fatto))
                        while len(campioni) > 2 and adesso - campioni[1][0] >= finestra:
                            campioni.popleft()
                        durata = adesso - campioni[0][0]
                        velocita = (fatto - campioni[0][1]) / max(durata, 1e-3)
                        if durata >= finestra * 0.9:
                            picco = max(picco, velocita)
                            if adesso - inizio >= finestra and lente < riaperture and not (totale and fatto >= totale):
                                if velocita < lenta_sotto or (picco >= 600_000 and velocita < min(picco / 4, crollo_sotto)):
                                    raise _Lenta(velocita)
                        if avanzamento and adesso - ultimo_avviso >= 0.5:
                            ultimo_avviso = adesso
                            avanzamento(testo_avanzamento(etichetta, fatto, totale, velocita),
                                        fatto / totale if totale else None)
            if totale and parziale.stat().st_size != totale:
                raise ErroreScaricamento(_t('file incompleto ({st_size} di {totale} byte)', st_size=parziale.stat().st_size, totale=totale))
            riuscito = True
            break
        except _Lenta as e:
            lente += 1
            tentativo -= 1  # una riapertura per lentezza non consuma i tentativi per gli errori
            if avanzamento:
                avanzamento(_t("{etichetta}: connessione lenta ({valore:.0f} kB/s), ne apro un'altra e riprendo da dove ero arrivato…", etichetta=etichetta, valore=float(e.args[0]) / 1e3), None)
            continue
        except (OSError, urllib.error.URLError, ErroreScaricamento) as e:  # TimeoutError è un OSError
            if isinstance(e, ErroreScaricamento) and e.non_ammesso:
                raise
            ultimo_errore = e
            if isinstance(e, urllib.error.HTTPError) and e.code == 416:  # Range oltre la fine: si ricomincia
                parziale.unlink(missing_ok=True)
            if tentativo == tentativi:
                break
            if avanzamento:
                avanzamento(_t('{etichetta}: la connessione si è fermata, riprendo da dove ero arrivato (tentativo {valore} di {tentativi})…', etichetta=etichetta, valore=tentativo + 1, tentativi=tentativi), None)
            time.sleep(min(2 * tentativo, 6))
    if not riuscito:
        raise ErroreScaricamento(
            _t('{etichetta}: scaricamento non riuscito dopo {tentativi} tentativi. La rete sembra molto lenta o interrotta: riprova più tardi, riprenderà da dove si era fermato. ({name__})', etichetta=etichetta, tentativi=tentativi, name__=type(ultimo_errore).__name__))
    if attesa or dichiarata:
        trovata = impronta(parziale)
        if trovata != (attesa or dichiarata):
            parziale.unlink(missing_ok=True)
            chi = _t("registrata in Call Bridge Translator") if attesa else _t("dichiarata dal sito")
            raise ErroreScaricamento(_t("{etichetta}: l'impronta SHA-256 non è quella {chi}: file scartato.", etichetta=etichetta, chi=chi))
    parziale.replace(destinazione)
    return destinazione


def scarica_voce_piper(voce: str, cartella: Path, avanzamento=None, **opzioni) -> Path:
    """Scarica <voce>.onnx e <voce>.onnx.json se mancano. Restituisce il percorso del .onnx."""
    m = _VOCE.match(voce.strip())
    if not m:
        raise ValueError(_t('nome di voce Piper non valido: {voce}', voce=voce))
    codice = f"{m['famiglia']}_{m['regione']}"
    campi = {"famiglia": m["famiglia"], "codice": codice, "nome": m["nome"], "qualita": m["qualita"]}
    cartella = Path(cartella)
    onnx = cartella / f"{voce}.onnx"
    senza = [n for n in (onnx.name, onnx.name + ".json") if n not in IMPRONTE_VOCI]
    if senza:
        # Mai registrare l'impronta al primo scaricamento: un file alterato diventerebbe «quello giusto».
        raise ErroreScaricamento(_t('voce {voce} senza impronta fissata nel programma: non la scarico', voce=voce))
    for estensione, file in ((".onnx", onnx), (".onnx.json", onnx.with_name(onnx.name + ".json"))):
        attesa = IMPRONTE_VOCI.get(file.name)
        if file.exists() and file.stat().st_size > 0:
            if attesa is None or impronta(file) == attesa:
                continue
            file.unlink()  # per esempio un file a metà lasciato da una versione precedente: si riscarica
        scarica_file(URL_VOCE_PIPER.format(estensione=estensione, **campi), file,
                     f"Voce {voce}" if estensione == ".onnx" else _t('Impostazioni della voce {voce}', voce=voce),
                     avanzamento, attesa=attesa, **opzioni)
    return onnx


# Dimensioni indicative dei modelli Whisper (CTranslate2), per dare un avanzamento mentre li scarica
# huggingface_hub, che non lo comunica.
MB_WHISPER = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3": 3090, "large-v3-turbo": 1620,
              "distil-large-v3": 1510}


def dimensione_cartella(cartella: Path) -> int:
    try:
        return sum(p.stat().st_size for p in Path(cartella).rglob("*") if p.is_file())
    except OSError:
        return 0


def osserva_cartella(cartella: Path, etichetta: str, mb_attesi: int | None, avanzamento, fermo, ferma_dopo=90.0):
    """Finché `fermo` (threading.Event) non è impostato, riporta quanto è cresciuta la cartella.
    Se non cresce per `ferma_dopo` secondi lo dice: almeno l'utente sa che non è il programma a essere fermo."""
    inizio = ultimo_cambio = time.monotonic()
    ultimo = dimensione_cartella(cartella)
    while not fermo.wait(1.0):
        fatto = dimensione_cartella(cartella)
        adesso = time.monotonic()
        if fatto != ultimo:
            ultimo, ultimo_cambio = fatto, adesso
        velocita = fatto / max(adesso - inizio, 1e-3)
        totale = mb_attesi * 1_000_000 if mb_attesi else None
        testo = testo_avanzamento(etichetta, fatto, totale, velocita)
        if adesso - ultimo_cambio > ferma_dopo:
            testo += f". Nessun dato da {int(adesso - ultimo_cambio)} s, la rete sembra ferma: sto riprovando"
        avanzamento(testo, min(fatto / totale, 0.99) if totale else None)


# ---------------------------------------------------------------------------------------------- Whisper

_FILE_WHISPER = re.compile(r"^(config\.json|preprocessor_config\.json|model\.bin|tokenizer\.json|vocabulary\.[a-z]+)$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


# Modelli Whisper predefiniti fissati nel codice, come le voci: commit e SHA-256 di OGNI file (anche config,
# tokenizer e vocabolario, per cui l'API di Hugging Face non dà l'impronta). Così una fonte compromessa non
# basta: l'impronta non viene dalla stessa fonte del file. Misurati sul PC di prova il 4/12/2026.
WHISPER_FISSATI: dict[str, tuple[str, str, tuple[tuple[str, int, str], ...]]] = {
    "small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", (
        ("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "large-v3-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", (
        ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
        ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    )),
}


def repo_whisper(nome: str) -> str:
    try:
        from faster_whisper.utils import _MODELS
    except ImportError:  # pragma: no cover - faster_whisper c'è sempre dove gira Whisper
        _MODELS = {}
    if nome in WHISPER_FISSATI:
        return WHISPER_FISSATI[nome][0]
    repo = nome if "/" in nome else _MODELS.get(nome, f"Systran/faster-whisper-{nome}")
    if not _REPO.match(repo):
        raise ValueError(_t('modello Whisper non valido: {nome}', nome=nome))
    return repo


def elenco_file_whisper(repo: str, timeout: float = 20.0, _apri=None) -> tuple[str, list[tuple[str, int, str | None]]]:
    """(commit, [(nome, byte, sha256 o None)]) dall'API di Hugging Face, solo i file che servono a faster-whisper.
    Per i file grandi (LFS) l'API dà lo SHA-256: lo scaricamento lo controlla."""
    import json

    url = f"https://huggingface.co/api/models/{repo}/revision/main?blobs=true"
    apri = _apri or urllib.request.build_opener(urllib.request.ProxyHandler(), _Rinvii()).open
    with apri(urllib.request.Request(url, headers={"User-Agent": "CallBridgeTranslator"}), timeout=timeout) as r:
        dati = json.loads(r.read(4_000_000))
    commit = str(dati.get("sha", ""))
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ErroreScaricamento(_t("risposta di Hugging Face senza versione del modello"))
    file = []
    for s in dati.get("siblings", []):
        nome = str(s.get("rfilename", ""))
        if not _FILE_WHISPER.match(nome):
            continue
        lfs = s.get("lfs") or {}
        sha = lfs.get("sha256") if isinstance(lfs.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", lfs["sha256"]) else None
        file.append((nome, int(lfs.get("size") or s.get("size") or 0), sha))
    if not any(n == "model.bin" for n, _, _ in file):
        raise ErroreScaricamento(_t('nel modello {repo} manca model.bin', repo=repo))
    return commit, file


def scarica_whisper(nome: str, destinazione: Path, avanzamento=None, **opzioni) -> Path:
    """Scarica il modello Whisper con lo stesso scaricatore delle voci (tempo massimo, ripresa, riapertura
    delle connessioni lente, impronta). Prima della 1.7.7 passava da huggingface_hub, che non riapre le
    connessioni lente: nella prova della 1.7.6 Whisper small è sceso a 50 kB/s per 23 minuti."""
    repo = repo_whisper(nome)
    destinazione = Path(destinazione)
    destinazione.mkdir(parents=True, exist_ok=True)
    if nome in WHISPER_FISSATI:
        _, commit, file = WHISPER_FISSATI[nome]   # tutto fissato: niente API, ogni file ha la sua impronta
    else:
        # Modelli scelti a mano (medium, large-v3…): elenco dall'API, impronta solo per i file grandi.
        if avanzamento:
            avanzamento(_t("Whisper {nome}: chiedo a Hugging Face l'elenco dei file…", nome=nome), None)
        commit, file = elenco_file_whisper(repo)
    for nome_file, byte, sha in sorted(file, key=lambda f: f[1]):  # i piccoli prima, model.bin per ultimo
        percorso = destinazione / nome_file
        if percorso.exists() and (sha is None or impronta(percorso) == sha):
            continue
        etichetta = _t('Riconoscimento vocale (Whisper {nome})', nome=nome) if nome_file == "model.bin" else f"Whisper {nome}: {nome_file}"
        scarica_file(f"https://huggingface.co/{repo}/resolve/{commit}/{nome_file}", percorso, etichetta,
                     avanzamento, attesa=sha, **opzioni)
    return destinazione
