# Third-party components

Call Bridge Translator is released under the **GNU General Public License v3.0 or later** (see [LICENSE](../LICENSE)).
The components below are not part of this repository: the setup downloads them from their official sources during
installation (Python libraries from PyPI, pinned with SHA-256 hashes in `installer/requirements.lock`), or you
install them yourself. Each one keeps its own license.

## Python libraries installed by the setup

| Component | Used for | License |
| --- | --- | --- |
| [piper-tts](https://github.com/OHF-Voice/piper1-gpl) | local voices | GPL-3.0-or-later |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | speech recognition | MIT |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) | runs the Whisper models | MIT |
| [PySide6 / Shiboken6](https://doc.qt.io/qtforpython/) (Qt for Python) | interface | LGPL-3.0-only (also GPL-2.0 / GPL-3.0) |
| [NumPy](https://numpy.org) | audio processing | BSD-3-Clause and others |
| [ONNX Runtime](https://onnxruntime.ai) | runs the Piper voices | MIT |
| [PyAV](https://github.com/PyAV-Org/PyAV) | audio decoding | BSD-3-Clause |
| [SoundCard](https://github.com/bastibe/SoundCard) | audio devices | BSD-3-Clause |
| [keyring](https://github.com/jaraco/keyring) | API keys in Windows Credential Manager | MIT |
| [pyttsx3](https://github.com/nateshmbhat/pyttsx3) | Windows voice as a fallback | MPL-2.0 |
| [pywin32](https://github.com/mhammond/pywin32), [comtypes](https://github.com/enthought/comtypes) | Windows integration | PSF, MIT |
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | optional cloud translation | Apache-2.0 |
| [huggingface_hub](https://github.com/huggingface/huggingface_hub), [tokenizers](https://github.com/huggingface/tokenizers) | model download | Apache-2.0 |
| [truststore](https://github.com/sethmlarson/truststore) | system certificates | MIT |

The other packages in `installer/requirements.lock` are dependencies of the ones above, with permissive licenses
(MIT, BSD, Apache-2.0, PSF). With an NVIDIA graphics card the setup also installs NVIDIA CUDA libraries
(cuBLAS, cuDNN, NVRTC) from PyPI, under the NVIDIA software license.

## Downloaded or installed separately

- **Whisper models** (OpenAI, converted for CTranslate2): MIT.
- **Piper voices**: each voice has its own license, written in its model card on Hugging Face. Some are for
  personal or research use only: check the voice you use before any commercial use.
- **Ollama**: MIT. The translation models you download through it (Qwen, Gemma, Aya and others) each have their own
  license, shown on the model's page in the Ollama library.
- **Python** for Windows: Python Software Foundation License.
- **VB-CABLE and Hi-Fi Cable** by VB-Audio Software: donationware, not covered by this project's license. Business
  use requires a license from VB-Audio ([vb-cable.com](https://vb-cable.com)).
- **Cloud services** (Claude, OpenAI, DeepL, Google, ElevenLabs): optional, used with your own key and under the
  terms of each provider.
