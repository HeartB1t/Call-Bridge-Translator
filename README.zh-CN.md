# Call Bridge

[English](README.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · **简体中文** · [日本語](README.ja.md) · [한국어](README.ko.md)

> 本页为机器辅助翻译，尚未经母语者审校。如有不准确之处，以英文版为准。

Windows 上的视频通话实时翻译（Zoom、Teams、Meet、WhatsApp 桌面版）。你说自己的语言，对方听到他们的语言。
默认情况下，一切都在你自己的电脑上运行。

## 用途

Call Bridge 面向需要用非母语工作的人：技术支持电话、与外国同事的会议、部分人说你的语言而部分人不说的混合通话。
它不会以机器人的身份加入会议，也不需要对方做任何设置：对通话软件来说，它只是一个麦克风。

## 工作原理

1. **聆听。** Call Bridge 采集通话音频，并用 Whisper 转写。译文以字幕形式显示在一个始终置顶的小工具栏上。
2. **翻译。** 每句话由在你电脑上运行的语言模型（Ollama）逐句翻译，因此不必等一段长发言结束就能看到开头的内容。
3. **发声。** 按住一个键，用你的语言说话，然后松开：译文由合成语音（Piper）读出，并送入你在通话软件中选择的
   虚拟麦克风（VB-CABLE）。

可选功能：**同传模式**（你也能在耳机里*听到*译文，原声以较低音量垫在下面）、**直通语音**（不按键时，你的真实
声音直接进入通话，方便与说同一语言的人交流）、**背景语音**（你的真实声音以低音量保留在译文下面）以及
**静音**。这些都是工具栏上的开关，点击 (i) 按钮可查看说明。

## 隐私

- **默认本地运行。** 语音识别、翻译和语音合成都在你的电脑上完成。除非你自己用自己的密钥开启云服务
  （翻译用 Claude，语音用 ElevenLabs），否则不会有任何数据离开电脑。
- 开启 Claude 翻译时，IP 地址、主机名、用户名、电子邮件、哈希值和路径会在发送前被遮蔽，翻译后再还原。
- **ElevenLabs 语音收到的是未遮蔽的文本**（因为它必须读出真实的值）。涉及机密数据的通话请不要使用。
- 密钥保存在 Windows 凭据管理器中。转写记录默认关闭。日志只记录状态和错误，从不记录说话内容。
- 下载的模型、语音和安装程序都会通过固定的 SHA-256 指纹或数字签名进行校验。

## 语言

支持 Whisper 能识别的全部 100 种语言，并明确标注支持级别：意大利语、英语、法语、德语、西班牙语和葡萄牙语为
**完整**级别（本地语音以及数字和日期校验）；另有 51 种语言为**本地语音**级别；其余语言为**字幕和翻译**级别。
设置界面会告诉你所选语言对还缺少什么。翻译质量已在意大利语、英语、法语、德语和西班牙语上测量
（10 句中至少 9 句正确，包括数字和日期）。其他语言（包括葡萄牙语和中文）在语言列表中标为**实验性**：
请检查译文，尤其是星期、数字和日期。

## 系统要求

- Windows 10 或 11，64 位。
- 建议使用 NVIDIA 显卡（每句约 1 秒）。没有显卡时可在处理器上运行，但较慢（每句约 2-4 秒）。
- 耳机（如果用扬声器，译文会被再次收进通话）。
- 仅在安装时需要联网。

## 安装

从 Releases 页面下载 `CallBridge-Setup-<版本>.exe` 并运行（除音频驱动外，不需要管理员权限）。它会安装独立的
Python、所需的库、Ollama 和 VB-CABLE 驱动，然后打开分步设置向导：麦克风和耳机、翻译模型、语音，以及在 Zoom、
Teams 或 Meet 中该如何选择。安装程序目前还没有数字签名，因此 Windows SmartScreen 会要求确认。

## 局限

- 仅支持 Windows。
- 机器翻译和语音识别都会出错：数字和日期会被校验（完整级别的语言），有疑问的句子会等待你确认，但重要内容请务必
  自行核对。
- 同传模式需要第二条虚拟音频线（Hi-Fi Cable），需自行安装。
- 商业使用 VB-CABLE 需要向 VB-Audio 购买许可（见下文）。

## 致谢

- 灵感来自 [Cicada](https://github.com/wquguru/cicada)。
- 语音识别：[faster-whisper](https://github.com/SYSTRAN/faster-whisper)，使用 OpenAI 的 Whisper 模型。
- 翻译：[Ollama](https://ollama.com) 与 Qwen 模型；可选 Claude（Anthropic）。
- 语音：[Piper](https://github.com/rhasspy/piper) 及其语音；可选 ElevenLabs。
- 虚拟麦克风：VB-Audio Software 的 VB-CABLE（[www.vb-cable.com](https://www.vb-cable.com)），捐赠软件；
  专业用途需要 VB-Audio 的许可。

## 更多

- 技术指南（意大利语）：[docs/GUIDA-TECNICA.md](docs/GUIDA-TECNICA.md)
- 版本说明（意大利语）：[MODIFICHE.md](MODIFICHE.md)
- 安装程序包含的内容及数据存放位置（意大利语）：[LEGGIMI-PRIVACY.txt](LEGGIMI-PRIVACY.txt)
- 许可证：尚未选定。
