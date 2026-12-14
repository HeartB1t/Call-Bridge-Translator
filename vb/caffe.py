"""«Offri un caffè allo sviluppatore»: un pulsante facoltativo che apre una pagina nel browser.

Il link sta SOLO qui. Finché è vuoto il pulsante non compare da nessuna parte. Si accetta solo un indirizzo
https: un link qualsiasi scritto per sbaglio (http, file, javascript) non si apre."""
from __future__ import annotations

from urllib.parse import urlparse

LINK_CAFFE = "https://ko-fi.com/heartb1t"


def link_caffe() -> str:
    link = (LINK_CAFFE or "").strip()
    parti = urlparse(link)
    return link if parti.scheme == "https" and parti.netloc and " " not in link else ""


def c_e_il_caffe() -> bool:
    return bool(link_caffe())


def apri_caffe() -> bool:
    """Apre la pagina nel browser predefinito. False se il link non c'è o il sistema non la apre."""
    link = link_caffe()
    if not link:
        return False
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    return bool(QDesktopServices.openUrl(QUrl(link)))
