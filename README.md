# Call Bridge

**English** · [Italiano](README.it.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Real-time translation for your video calls (Zoom, Teams, Meet, WhatsApp desktop) on Windows. You speak your
language, the other side hears theirs. Everything runs on your own PC by default.

## What it is for

Call Bridge is for people who have to work in a language that is not their own: support calls, meetings with
foreign colleagues, mixed calls where some people speak your language and some do not. It does not join the
meeting as a bot and it does not need any change on the other side: for the call app it is just a microphone.

## How it works

1. **Listening.** Call Bridge captures the call audio and transcribes it with Whisper. The translation appears as
   a subtitle on a small bar that stays on top of your windows.
2. **Translating.** Each sentence is translated by a language model that runs on your PC (Ollama), one sentence
   at a time, so the first words arrive without waiting for the end of a long turn.
3. **Speaking.** Hold a key, speak in your language, release it: the translation is spoken with a synthetic
   voice (Piper) into a virtual microphone (VB-CABLE) that you select in the call app.

Optional: **interpreter mode** (you also *hear* the translation in your headphones, with the original voice low
underneath), **direct voice** (without the key your real voice goes into the call, for people who share your
language), **background voice** (your real voice stays low under the translation) and **Mute**. All of them are
switches on the bar, explained by the (i) button.

## Privacy

- **Local by default.** Speech recognition, translation and voice run on your PC. Nothing leaves it unless you
  turn on a cloud service yourself (Claude for translation, ElevenLabs for voice) with your own key.
- With Claude translation on, IP addresses, host names, user names, e-mail addresses, hashes and paths are masked
  before sending and put back after the translation.
- **The ElevenLabs voice receives the text in clear**, because it has to say the real values. Do not use it on
  calls with confidential data.
- Keys are stored in the Windows Credential Manager. Transcripts are off by default. The log contains states and
  errors, never what was said.
- Downloaded models, voices and installers are checked against pinned SHA-256 fingerprints or digital signatures.
- **Internet block** (optional, in the setup or in Settings › Privacy). If you turn it on, Windows no longer lets
  Call Bridge connect to the Internet and everything stays on the PC. Cloud voice, cloud translation and the update
  check stop working. Turn it on after you finish installing and the first tests. You turn it off from the same
  place; Windows asks for administrator permission.

## Languages

All 100 languages recognised by Whisper, at declared levels: **full** (local voice and number/date checks) for
Italian, English, French, German, Spanish and Portuguese; **local voice** for 51 more; **subtitles and
translation** for the rest. The settings tell you what is missing for the pair you choose. Translation quality
has been measured for Italian, English, French, German and Spanish (at least 9 correct sentences out of 10,
numbers and dates included). Every other language, Portuguese and Chinese included, is marked **experimental**
in the language lists: check the sentences, especially days, numbers and dates.

**Interface in 200 languages.** Menus, buttons and messages are available in 200 languages (Settings > Languages). 103 of them are languages Call Bridge can also recognise in calls (the 100 of Whisper, plus Traditional Chinese for Taiwan, European Portuguese and Serbian in Latin script). The other 97 are **menus only**: you can use them for the interface, but a call in that language is not recognised; in the list they are in a separate group, with a note that says so. Italian is the original; every other language was translated with AI and none has been reviewed by a native speaker yet. 41 of them are rated reliable; the other 159 are marked *to be reviewed* under the menu, and a text not yet translated shows in English. Full list, with calls yes or menus only, writing direction, Windows font and reliability: [docs/LINGUE-INTERFACCIA.md](docs/LINGUE-INTERFACCIA.md).

## Requirements

- Windows 10 or 11, 64-bit.
- An NVIDIA graphics card is recommended (about 1 s per sentence). Without one it works on the processor, slower
  (about 2-4 s per sentence).
- Headphones (a loudspeaker would feed the translation back into the call).
- Disk space: about 7 GB without an NVIDIA card, 9-10 GB with a 4-8 GB card, 12-13 GB with a card of 10 GB or more.
  The setup tells you before downloading.
- An Internet connection during installation only: it downloads 6-11 GB, about 20-35 minutes at 50 Mbit/s.

## Installation

Download `CallBridge-Setup-<version>.exe` from the Releases page and run it (no administrator rights needed,
except for the audio driver). It installs a private Python, the libraries, Ollama and the VB-CABLE driver, then
opens a step-by-step setup: microphone and headphones, translation model, voices, and what to select in Zoom,
Teams or Meet. The setup is not digitally signed yet, so Windows SmartScreen asks for confirmation.

## Limits

- Windows only.
- Machine translation and speech recognition make mistakes: numbers and dates are checked (for the full-level
  languages) and a doubtful sentence waits for your OK, but always check what matters.
- Interpreter mode needs a second virtual cable (Hi-Fi Cable), which you install yourself.
- Business use of VB-CABLE requires a licence from VB-Audio (see below).

## Credits

- Inspired by [Cicada](https://github.com/wquguru/cicada).
- Speech recognition: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with OpenAI Whisper models.
- Translation: [Ollama](https://ollama.com) with Qwen models; optionally Claude (Anthropic).
- Voices: [Piper](https://github.com/rhasspy/piper) and its voices; optionally ElevenLabs.
- Virtual microphone: VB-CABLE by VB-Audio Software ([www.vb-cable.com](https://www.vb-cable.com)), donationware;
  professional use requires a licence from VB-Audio.

## More

- Technical guide (Italian): [docs/GUIDA-TECNICA.md](docs/GUIDA-TECNICA.md)
- Release notes (Italian): [MODIFICHE.md](MODIFICHE.md)
- What the installer contains and where data is stored: [LEGGIMI-PRIVACY.txt](LEGGIMI-PRIVACY.txt)
- License: not chosen yet.
