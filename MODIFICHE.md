# Modifiche

## 1.2 — 1 dicembre 2026 (dal primo collaudo su Windows 10, VM VirtualBox)

Il collaudo di Utente: 217 test, 4 falliti, 1 errore. Riprodotti tutti su Linux togliendo i caratteri a Qt
e simulando l'ambiente di Windows.

**Difetti veri, corretti**
- **Guardia di rete, ripristino dei proxy su Windows** (`vb/guardia_rete.py`). Su Windows `os.environ` non distingue
  maiuscole e minuscole: `https_proxy` e `HTTPS_PROXY` sono la stessa variabile, e `disinstalla()` la cancellava invece
  di rimetterla. Nell'app non cambiava nulla (la guardia non si disinstalla mai), ma il ripristino era sbagliato.
  Ora si salvano le chiavi come le dà `os.environ` e si rimettono tutte insieme.
- **Impostazioni su schermi piccoli** (`vb/finestra_impostazioni.py`). La finestra è alta circa 600 px e non si poteva
  accorciare: su un portatile 1366x768 o in una VM, con la barra in basso, non c'era posto né sopra né sotto, e la
  finestra restava dove la metteva Windows, sotto la barra che sta sempre in primo piano (Salva/Annulla coperti).
  Ora ogni scheda sta in un'area che scorre solo se serve: la finestra si accorcia dalla parte con più spazio e non copre
  la barra. Su uno schermo grande l'aspetto è identico alla 1.1 (nessuna scheda scorre).
- **Altezza iniziale delle impostazioni**: Qt apre un dialogo al massimo a 2/3 dello schermo; ora prende l'altezza che
  serve davvero, se lo schermo la permette.

**Artefatti dell'ambiente di test, resi robusti**
- Qt "offscreen" su Windows non usa i caratteri di Windows ("QFontDatabase: Cannot find font directory ...PySide6/lib/fonts"):
  senza caratteri le misure del testo sono finte. Causa di "99 != 136" e delle schermate della demo senza finestra scura.
  Nuovo `vb/qt_senza_schermo.py` indica `C:\Windows\Fonts` a test e demo; se comunque non trova caratteri, i 3 test che
  misurano il testo vengono saltati con un motivo chiaro invece di fallire.

**Test**: 220 (3 nuovi: guardia con ambiente "come Windows", finestra su schermo piccolo, nessuna scheda che scorre su
schermo grande). Linux: 219 ok, 1 saltato. Atteso su Windows: 218 ok, 2 saltati (campione Cicada, test DPAPI solo-Linux).

## 1.1 — 1 dicembre 2026

- Cifra o data **omessa** nella traduzione: la frase viene trattenuta invece di essere detta (prima solo un avviso dopo).
- Ordinali inglesi ("March 4th", "December second"), "il primo dicembre", 13-19 a parole, "9 e mezza", "le 3 del pomeriggio".
- "un/una/uno" e "one" non contano più come il numero 1.
- Guardia di rete: proxy del processo spenti (`NO_PROXY=*`) e `CONNECT`/`GET http://` verso host non permessi fermati,
  anche via un proxy su 127.0.0.1.
