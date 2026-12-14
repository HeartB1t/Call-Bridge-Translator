# Call Bridge Translator

[English](../../README.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [Português](README.pt.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Echtzeit-Übersetzung für Ihre Videoanrufe (Zoom, Teams, Meet, WhatsApp für Windows). Sie sprechen Ihre Sprache,
Ihr Gegenüber hört seine. Standardmäßig läuft alles auf Ihrem eigenen PC.

## Wofür es gedacht ist

Call Bridge Translator ist für Menschen, die in einer Sprache arbeiten müssen, die nicht ihre eigene ist: Support-Anrufe,
Meetings mit Kolleginnen und Kollegen aus dem Ausland, gemischte Anrufe, in denen einige Ihre Sprache sprechen und
andere nicht. Es tritt dem Meeting nicht als Bot bei und braucht auf der Gegenseite nichts: Für die Anruf-App ist
es einfach ein Mikrofon.

## So funktioniert es

1. **Zuhören.** Call Bridge Translator nimmt den Ton des Anrufs auf und transkribiert ihn mit Whisper. Die Übersetzung
   erscheint als Untertitel in einer kleinen Leiste, die über den anderen Fenstern bleibt.
2. **Übersetzen.** Jeder Satz wird von einem Sprachmodell übersetzt, das auf Ihrem PC läuft (Ollama), Satz für
   Satz: Die ersten Worte kommen, ohne auf das Ende eines langen Beitrags zu warten.
3. **Sprechen.** Halten Sie eine Taste gedrückt, sprechen Sie in Ihrer Sprache, lassen Sie los: Die Übersetzung
   wird von einer synthetischen Stimme (Piper) in ein virtuelles Mikrofon (VB-CABLE) gesprochen, das Sie in der
   Anruf-App auswählen.

Optional: **Dolmetschermodus** (Sie *hören* die Übersetzung auch im Kopfhörer, mit der Originalstimme leise
darunter), **Direktstimme** (ohne Taste geht Ihre echte Stimme in den Anruf, für alle, die Ihre Sprache sprechen),
**Hintergrundstimme** (Ihre echte Stimme bleibt leise unter der Übersetzung) und **Stumm**. Alles Schalter in der
Leiste, erklärt über die Schaltfläche (i).

## Datenschutz

- **Standardmäßig lokal.** Spracherkennung, Übersetzung und Stimme laufen auf Ihrem PC. Nichts verlässt ihn, bis
  Sie selbst einen Cloud-Dienst (Claude für die Übersetzung, ElevenLabs für die Stimme) mit Ihrem eigenen Schlüssel
  einschalten.
- Mit eingeschalteter Claude-Übersetzung werden IP-Adressen, Hostnamen, Benutzernamen, E-Mail-Adressen, Hashes und Pfade
  vor dem Senden maskiert und nach der Übersetzung wieder eingesetzt.
- **Die ElevenLabs-Stimme erhält den Text unmaskiert**, weil sie die echten Werte aussprechen muss. Nicht für
  Gespräche mit vertraulichen Daten verwenden.
- Schlüssel liegen in der Windows-Anmeldeinformationsverwaltung. Transkripte sind standardmäßig aus. Das Protokoll
  enthält Zustände und Fehler, nie das Gesagte.
- Heruntergeladene Modelle, Stimmen und Installationsprogramme werden über festgelegte SHA-256-Fingerabdrücke oder
  digitale Signaturen geprüft.
- **Internet-Sperre** (optional, im Setup oder unter Einstellungen › Datenschutz). Wenn Sie sie einschalten, lässt
  Windows Call Bridge Translator nicht mehr ins Internet, und alles bleibt auf dem PC. Cloud-Stimme, Cloud-Übersetzung und die
  Suche nach Updates funktionieren dann nicht. Schalten Sie sie am besten erst ein, wenn die Installation und die
  ersten Tests fertig sind. Ausgeschaltet wird sie an derselben Stelle; Windows fragt nach Administratorrechten.

## Sprachen

Alle 100 Sprachen, die Whisper erkennt, mit angegebenen Stufen: **vollständig** (lokale Stimme und Prüfung von
Zahlen und Datumsangaben) für Italienisch, Englisch, Französisch, Deutsch, Spanisch und Portugiesisch; **lokale
Stimme** für 51 weitere; **Untertitel und Übersetzung** für die übrigen. Die Einstellungen zeigen, was für das
gewählte Sprachpaar fehlt. Die Übersetzungsqualität ist für Italienisch,
Englisch, Französisch, Deutsch und Spanisch gemessen (mindestens 9 von 10 Sätzen richtig, Zahlen und Daten
inbegriffen). Alle anderen Sprachen, auch Portugiesisch und Chinesisch, sind in den Listen als **experimentell**
markiert: Sätze prüfen, besonders Wochentage, Zahlen und Daten.

**Oberfläche in 200 Sprachen.** Menüs, Schaltflächen und Meldungen gibt es in 200 Sprachen (Einstellungen > Sprachen). 103 davon kann Call Bridge Translator auch in Anrufen erkennen (die 100 von Whisper, dazu traditionelles Chinesisch für Taiwan, europäisches Portugiesisch und Serbisch in lateinischer Schrift). Die übrigen 97 sind **nur Menüs**: Sie können sie für die Oberfläche nutzen, aber ein Anruf in dieser Sprache wird nicht erkannt; in der Liste stehen sie in einer eigenen Gruppe, mit einem Hinweis. Italienisch ist das Original; alle anderen Sprachen wurden mit KI übersetzt und noch von keinem Muttersprachler geprüft. 41 gelten als zuverlässig; die anderen 159 sind unter dem Menü als *zu prüfen* markiert, und ein noch nicht übersetzter Text erscheint auf Englisch. Vollständige Liste (Anrufe ja oder nur Menüs, Schreibrichtung, Windows-Schrift, Zuverlässigkeit): [docs/INTERFACE-LANGUAGES.md](../INTERFACE-LANGUAGES.md).

## Voraussetzungen

- Windows 10 oder 11, 64 Bit.
- Eine NVIDIA-Grafikkarte wird empfohlen (etwa 1 s pro Satz). Ohne läuft es auf dem Prozessor, langsamer (etwa
  2-4 s pro Satz).
- Kopfhörer (über Lautsprecher würde die Übersetzung in den Anruf zurücklaufen).
- Speicherplatz: etwa 7 GB ohne NVIDIA-Karte, 9-10 GB mit einer Karte mit 4-8 GB, 12-13 GB mit einer Karte ab 10 GB.
  Das Setup zeigt es vor dem Download an.
- Internetverbindung nur während der Installation: Es werden 6-11 GB heruntergeladen, etwa 20-35 Minuten bei
  50 Mbit/s.

## Installation

Laden Sie `CallBridgeTranslator-Setup-<Version>.exe` von der Seite „Releases“ herunter und starten Sie es (keine
Administratorrechte nötig, außer für den Audiotreiber). Es installiert ein privates Python, die Bibliotheken,
Ollama und den VB-CABLE-Treiber und öffnet dann eine Schritt-für-Schritt-Einrichtung: Mikrofon und Kopfhörer,
Übersetzungsmodell, Stimmen und was in Zoom, Teams oder Meet auszuwählen ist. Das Installationsprogramm ist noch
nicht digital signiert, daher fragt Windows SmartScreen nach einer Bestätigung.

## Grenzen

- Nur Windows.
- Maschinelle Übersetzung und Spracherkennung machen Fehler: Zahlen und Datumsangaben werden geprüft (bei den
  Sprachen der vollständigen Stufe) und ein zweifelhafter Satz wartet auf Ihre Bestätigung, aber prüfen Sie
  Wichtiges immer selbst.
- Der Dolmetschermodus braucht ein zweites virtuelles Kabel (Hi-Fi Cable), das Sie selbst installieren.
- Die berufliche Nutzung von VB-CABLE erfordert eine Lizenz von VB-Audio (siehe unten).

## Danksagungen

- Spracherkennung: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) mit den Whisper-Modellen von OpenAI.
- Übersetzung: [Ollama](https://ollama.com) mit Qwen-Modellen; optional Claude (Anthropic).
- Stimmen: [Piper](https://github.com/rhasspy/piper) und seine Stimmen; optional ElevenLabs.
- Virtuelles Mikrofon: VB-CABLE von VB-Audio Software ([www.vb-cable.com](https://www.vb-cable.com)), Donationware;
  die berufliche Nutzung erfordert eine Lizenz von VB-Audio.

## Mehr

- Technische Anleitung (auf Italienisch): [docs/TECHNICAL-GUIDE.md](../TECHNICAL-GUIDE.md)
- Versionshinweise (auf Italienisch): [CHANGELOG.md](../../CHANGELOG.md)
- Inhalt des Installationsprogramms und Speicherort der Daten (auf Italienisch): [PRIVACY.txt](../../PRIVACY.txt)
- Lizenz: [GPL-3.0 oder später](../../LICENSE), freie Software. Stimmen, Modelle und andere Komponenten haben eigene Lizenzen: [docs/THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) (auf Englisch).
