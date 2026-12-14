# Call Bridge Translator

**English** · [Italiano](docs/languages/README.it.md) · [Español](docs/languages/README.es.md) · [Français](docs/languages/README.fr.md) · [Deutsch](docs/languages/README.de.md) · [Português](docs/languages/README.pt.md) · [简体中文](docs/languages/README.zh-CN.md) · [日本語](docs/languages/README.ja.md) · [한국어](docs/languages/README.ko.md)

**Real-time voice translation for your calls, for Windows 10 and 11.** You speak your language, the other side hears theirs,
and you read what they say as subtitles. It works with Zoom, Microsoft Teams, Google Meet, WhatsApp desktop and any
app that lets you choose a microphone. By default everything runs on your own PC: no account, no bot in the meeting,
nothing to install on the other side.

<p align="center">
  <img src="docs/images/barra-in-call-en.png" width="760" alt="The Call Bridge Translator bar during a call: the other person's sentence, its translation, and your translated reply">
</p>

<p align="center">
  <a href="https://github.com/HeartB1t/Call-Bridge-Translator/releases/latest"><b>⬇ Download</b></a> ·
  <a href="#installation">Installation</a> ·
  <a href="#setting-up-zoom-teams-and-meet">Zoom / Teams / Meet</a> ·
  <a href="#privacy-and-security">Privacy</a> ·
  <a href="https://ko-fi.com/heartb1t">☕ Buy the developer a coffee</a>
</p>

---

> ### ⬇ Download and install (Windows 10/11)
> 1. Open the [**latest release**](https://github.com/HeartB1t/Call-Bridge-Translator/releases/latest) and download
>    **`CallBridgeTranslator-Setup-<version>.exe`** (under *Assets*).
> 2. **Double-click it** and follow the guided setup: it installs and configures everything (details in
>    [Installation](#installation)).
>
> You do not need to download the source code: the files in this repository are what the setup is built from.

## What it is for

Call Bridge Translator is for people who have to work in a language that is not their own: support calls, meetings with
foreign colleagues, job interviews, mixed calls where some people speak your language and some do not.

- **You read them.** What the other side says appears, translated, on a small bar that stays on top of your windows.
- **They hear you.** Hold a key, speak in your language, release it: the call hears the translation with a natural
  voice, through a virtual microphone.
- **Nothing changes for the others.** For the call app, Call Bridge Translator is just a microphone. Nobody has to install
  anything or accept a bot.

## How it works

<p align="center">
  <img src="docs/images/come-funziona-en.svg" width="900" alt="Diagram: call audio goes to Whisper, then to the translator, then to the subtitle bar; your microphone goes to Whisper, the translator, the Piper voice and the virtual microphone">
</p>

There are two independent lanes, and each works one sentence at a time, so the first words arrive without waiting
for the end of a long turn.

| Step | What happens | Where |
|---|---|---|
| **Listening** | Call Bridge Translator captures the audio of the call (what you hear in your headphones). | your PC |
| **Speech recognition** | [Whisper](https://github.com/SYSTRAN/faster-whisper) turns speech into text, in 100 languages. | your PC (NVIDIA GPU if present) |
| **Translation** | A language model running in [Ollama](https://ollama.com) translates the sentence. | your PC |
| **Checks** | Numbers, dates and times are compared between original and translation. If they do not match, the sentence waits for your OK. | your PC |
| **Voice** | [Piper](https://github.com/rhasspy/piper) speaks your translated sentence into the virtual microphone [VB-CABLE](https://vb-audio.com/Cable/), which you select in the call app. | your PC |

**Switches on the bar** (each one explained by the (i) button):

| Switch | What it does |
|---|---|
| **IT \| EN** | Swaps the two languages with one click (it shows the pair you chose). |
| **Mute** | Nothing of yours goes into the call; subtitles keep going. |
| **Direct** | Without the key your real voice goes into the call, for people who speak your language. |
| **Background** | Your real voice stays low under the translation. |
| **Interpreter** (Settings) | You also *hear* the translation in your headphones, with the original voice low underneath. |

<p align="center">
  <img src="docs/images/barra-cifre-da-controllare-en.png" width="760" alt="A sentence held back because the time in the translation does not match the original, with Send and Discard buttons">
  <br><sub>A sentence whose numbers do not match waits on the bar until you choose <b>Send</b> or <b>Discard</b>.</sub>
</p>

## Requirements

| | Minimum | Recommended |
|---|---|---|
| System | Windows 10 or 11, 64-bit | Windows 11 |
| Graphics card | none (works on the processor, 2-4 s per sentence) | NVIDIA with 8 GB or more (about 1 s per sentence) |
| Memory | less than 16 GB works, with a smaller model | 16 GB or more |
| Disk | about 7 GB | 12-13 GB with a 10 GB+ graphics card |
| Audio | **headphones** (a loudspeaker would feed the translation back into the call) | a headset with a good microphone |
| Internet | only during installation (6-11 GB, about 20-35 minutes at 50 Mbit/s) | |

The setup reads your graphics card and memory and chooses the models that fit. It tells you the size before
downloading anything.

## Installation

1. **Download** `CallBridgeTranslator-Setup-<version>.exe` from the [Releases](https://github.com/HeartB1t/Call-Bridge-Translator/releases)
   page. Next to it there is its SHA-256 fingerprint, if you want to check the file.
2. **Run it.** No administrator rights are needed (only the audio driver asks for them). The setup is not digitally
   signed yet, so Windows SmartScreen may show a blue window: choose *More info* › *Run anyway*.
3. The setup installs, each one checked against a pinned fingerprint or a digital signature:
   a private Python, the libraries, the NVIDIA libraries (only if you have an NVIDIA card), Ollama and the
   VB-CABLE driver.
4. A **guided configuration** opens, with the choice already made at every step:

   | Step | What it does |
   |---|---|
   | 1. Your PC | reads graphics card and memory, chooses the models |
   | 2. Virtual cables | checks VB-CABLE and installs it if missing |
   | 3. Microphone and headphones | picks your real headset and lets you hear yourself back for 3 seconds |
   | 4. Translation | starts Ollama and downloads the translation model |
   | 5. Voices and recognition | downloads the Piper voices and Whisper |
   | 6. Zoom, Teams, Meet | tells you what to select in the call app, with the real device names of your PC |
   | 7. Done | saves and starts the bar, in "local only" mode |

You can run it again at any time from the Start menu: **Configure Call Bridge Translator**.

## Setting up Zoom, Teams and Meet

In the call app you change **only the microphone**: choose the one whose name ends with
**(VB-Audio Virtual Cable)**, for example `CABLE Output (VB-Audio Virtual Cable)` (the first word changes with the
language of Windows). The speaker stays your headphones. Step 6 of the guided configuration shows the exact names on
your PC.

| App | Where |
|---|---|
| Zoom | Settings › Audio › Microphone |
| Microsoft Teams | Settings › Devices › Microphone |
| Google Meet | Settings (⋮) › Audio › Microphone, in the browser |
| WhatsApp desktop and other apps | audio or device settings › Microphone |

The default key to talk is **Ctrl+Space** (Settings › Audio). Avoid the Space bar alone: in Zoom it unmutes the
microphone. For **interpreter mode** the call app's *speaker* becomes the second cable, the one ending with
**(VB-Audio Hi-Fi Cable)**, and Call Bridge Translator plays everything in your headphones: the guided configuration and the
[technical guide](docs/TECHNICAL-GUIDE.md#modalità-interprete) explain how.

## First call

1. Start Call Bridge Translator from the desktop icon. The bar says **Ready** when the models are loaded (the first time,
   Whisper is downloaded: a few minutes).
2. Choose your language and theirs in Settings › Languages, or swap them with the **IT | EN** button on the bar.
3. When they speak, read the subtitle. When you want to answer, hold **Ctrl+Space**, speak, release.
4. Keep an eye on the yellow sentences: they wait for your **Send** because a number or a date did not match.

<table>
  <tr>
    <td><img src="docs/images/impostazioni-lingue-en.png" width="420" alt="Settings, Languages tab"></td>
    <td><img src="docs/images/impostazioni-motori-en.png" width="420" alt="Settings, Engines tab"></td>
  </tr>
  <tr>
    <td align="center"><sub>Languages: your language, theirs, type of call, interface language.</sub></td>
    <td align="center"><sub>Engines: recognition, translation model, glossary of your terms.</sub></td>
  </tr>
</table>

## Languages

- **Calls:** all 100 languages recognised by Whisper. Full support (local voice and number/date checks) for Italian,
  English, French, German, Spanish and Portuguese; local voice for 51 more; subtitles and translation for the rest.
  Translation quality has been measured for Italian, English, French, German and Spanish (at least 9 correct
  sentences out of 10, numbers and dates included). The other languages are marked **experimental**: check the
  sentences, especially numbers and dates.
- **Interface in 200 languages.** Menus, buttons and messages (Settings › Languages). 103 of them are languages Call Bridge Translator can also recognise in calls (the 100 of Whisper, plus Traditional Chinese for Taiwan, European Portuguese and Serbian in Latin script). The other 97 are **menus only**: you can use them for the interface, but a call in that language is not recognised. Italian is the original; every other language was translated with AI and none has been reviewed by a native speaker yet. 41 of them are rated reliable; the other 159 are marked *to be reviewed*, and a text not yet translated shows in English. Full list: [docs/INTERFACE-LANGUAGES.md](docs/INTERFACE-LANGUAGES.md).

## Models

Call Bridge Translator proposes the translation model that fits your PC. In Settings › Engines › **More models…** you can
see the other ones it knows how to verify (from 4B to 30B), how much space they need and whether your graphics card
can hold them. **Download and try** downloads a model, checks its official fingerprint and translates a test
sentence with the time it took. The model in use changes only when you press Save.

## Privacy and security

<p align="center">
  <img src="docs/images/impostazioni-privacy-en.png" width="520" alt="Settings, Privacy tab">
</p>

- **Local only, by default.** Speech, text and translation stay on your PC. Nothing leaves it unless you turn off
  *Local only* and choose a cloud service yourself, with your own key: Claude, OpenAI, DeepL or Google for the
  translation, ElevenLabs for the voice.
- **Masking.** With a cloud translator, IP addresses, host names, user names, e-mail addresses, hashes and paths are
  replaced before sending and put back after. If a value gets lost in the translation, the bar tells you.
  Terms you mark as private in the glossary (starting with `!`) never go to the cloud.
- **The ElevenLabs voice receives the text in clear**, because it has to say the real values. Do not use it for
  calls with confidential data.
- **Keys** are stored in the Windows Credential Manager, never in a file.
- **Nothing is recorded by default.** Transcripts and call reports are off; if you turn reports on, they stay on
  your PC and are deleted after the days you choose. The log contains states and errors, never what was said.
- **Hidden in screen sharing.** The bar does not appear in screen sharing or recordings (you can change it).
- **Checked downloads.** Models, voices, installers and updates are accepted only with their pinned SHA-256
  fingerprint or a valid digital signature. Updates are checked only when you press the button.
- **Internet block** (optional). Windows stops Call Bridge Translator from connecting to the Internet: everything stays on
  the PC. Turn it on after installing and after your first tests.

What the installer contains, what it downloads and where it saves data:
[PRIVACY.txt](PRIVACY.txt).

## Limits

- Windows only (Windows 10 and 11). Would you like it on Linux or macOS? [Open an issue](https://github.com/HeartB1t/Call-Bridge-Translator/issues/new) and tell us: if enough people ask, it will be considered.
- Speech recognition and machine translation make mistakes: always check what matters.
- About one second of delay per sentence with a good NVIDIA card; more without.
- Interpreter mode needs a second virtual cable (Hi-Fi Cable), which you install yourself.
- Business use of VB-CABLE requires a licence from VB-Audio.

## Support the project

Call Bridge Translator is free. If it helps you, you can
**[buy the developer a coffee on Ko-fi](https://ko-fi.com/heartb1t)** ☕. The same link is in Settings and in the
right-click menu of the bar.

## Credits
- Speech recognition: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with OpenAI Whisper models.
- Translation: [Ollama](https://ollama.com) with open models (Qwen, Gemma and others); optionally Claude, OpenAI,
  DeepL or Google with your own key.
- Voices: [Piper](https://github.com/rhasspy/piper) and its voices; optionally ElevenLabs.
- Interface: [Qt for Python (PySide6)](https://doc.qt.io/qtforpython/).
- Virtual microphone: VB-CABLE by VB-Audio Software ([vb-cable.com](https://vb-cable.com)). VB-CABLE is a
  donationware, all participations are welcome.

## More

- Technical guide, manual installation and interpreter mode (Italian): [docs/TECHNICAL-GUIDE.md](docs/TECHNICAL-GUIDE.md)
- Release notes (Italian): [CHANGELOG.md](CHANGELOG.md)
- Third-party components and their licenses: [docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md)

## License

Call Bridge Translator is free software, released under the
**[GNU General Public License v3.0 or later](LICENSE)** (GPL-3.0-or-later).
You can use, study, share and change it; if you distribute a modified version, it must stay under the same license
with its source code. Voices, models and other components keep their own licenses:
see [docs/THIRD-PARTY-NOTICES.md](docs/THIRD-PARTY-NOTICES.md).
