# MiniMax H3 Studio

### Your PC becomes an AI video studio

[![Release](https://img.shields.io/github/v/release/marcoand75/MiniMaxH3-Studio?label=release)](https://github.com/marcoand75/MiniMaxH3-Studio/releases/latest)
[![CI](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/ci.yml/badge.svg)](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6)](docs/INSTALLER.md)
[![Linux](https://img.shields.io/badge/Linux-experimental-FCC624)](docs/LINUX.md)
[![Intel Arc](https://img.shields.io/badge/Intel%20Arc%20B-experimental-0068B5)](docs/INTEL_ARC.md)

Bring a photo, an idea and a few clicks: MiniMax H3 Studio creates **videos with voice, music and sound
effects**, right on your graphics card. No subscriptions, no credits to top up, no queues on someone else's
servers.

**[⬇ Download the latest version](https://github.com/marcoand75/MinimaxH3-Studio/releases/latest)** ·
[Official site](https://marcoand75.github.io/MinimaxH3-Studio/) ·
[Illustrated guide (Italian)](docs/guide/index.md) ·
[Italiano](README.md)

![The Studio: quality, duration, format and video enhancers](web/assets/img/06-studio-step4-parametri.webp)

## Why you'll like it

- 🔒 **Everything stays home.** Photos, text and videos are processed and saved on your computer.
- 💸 **Generate as much as you want.** No cost per video: the program is free and open source.
- 🎮 **A gaming card is enough.** Optimised for 8 GB NVIDIA GPUs, and it adapts to your hardware.
- 🔊 **Videos are born with sound.** Dialogue, music and stereo effects created together with the picture.
- 🧭 **No expertise needed.** Six guided steps, in English and Italian, with a clear message if something is missing.

## What you can create

| | |
| --- | --- |
| 🎬 **Scenes with your characters** | Combine people, objects and places from up to 9 photos. |
| 🗣️ **Talking avatars** | Write the line and the character speaks it with lip-sync. |
| 📱 **Reels and TikToks** | Vertical format, overlaid content and timed titles. |
| 🎙️ **Interviews and podcasts** | Two avatars talking in the same scene. |
| 🛍️ **Product ads** | Animated showcases and spec sheets starting from photos. |
| 👗 **Outfit and style changes** | Transfer an outfit or a visual look to another subject. |
| 🖼️ **Animated presentations** | 2 to 6 images turned into a single video. |
| 🔁 **Character Swap** | Replace the lead in a video while keeping motion, framing and original audio. |

## Everything in one app

**📚 Library.** Save characters, objects and scenes with multiple photos, audio and a description. Search by
name and bring them into the Studio with a click: each slot only offers the right kind of asset.

**📁 Projects.** Images, settings and text stay together. Reopen your work anytime, or export and import it as
a `.zip` file.

**🕘 History.** Every video is there with its preview and settings: watch it, download it, load it back into
the Studio or generate it again.

**🎨 Direction.** Choose visual style, camera moves, lighting, music, dialogue and a duration from 1 to 15
seconds. 14 quick presets get you started right away.

**✨ An AI assistant, if you want one.** It describes your photos and writes the prompt for you. It works with
local models (Ollama, LM Studio) or an online service of your choice, and stays off until you enable it.

**🚀 Finishing touches.** Double the resolution and make motion smoother, at 48 or 60 fps. The original always
stays safe next to the enhanced version.

**📊 Always in control.** Preview while generating, job queue, live memory usage and model downloads from the
app.

**🔄 Worry-free updates.** The app finds new versions and updates itself, keeping settings, library and
projects.

| Style and direction | Review before generating |
| :---: | :---: |
| ![Style and direction](web/assets/img/07-studio-step5-stile.webp) | ![Review](web/assets/img/08-studio-step6-review.webp) |

## Six steps, one video

**1.** Pick what to create → **2.** Add your photos → **3.** Set duration and references → **4.** Choose
quality and format → **5.** Style the scene → **6.** Review and generate.

## Where it runs

| Platform | Status |
| --- | --- |
| **Windows 10/11 + NVIDIA** (8 GB VRAM recommended) | ✅ Main platform |
| **Linux x86_64 + NVIDIA** | 🧪 Experimental, to be verified on real hardware · [guide (Italian)](docs/LINUX.md) |
| **Windows 11 + Intel Arc B series** (B570, B580, Pro B50/B60/B70) | 🧪 Experimental, never tested on a real card · [guide (Italian)](docs/INTEL_ARC.md) |

Do you have an Arc B card or a Linux PC? Your test is valuable:
[tell us how it went](https://github.com/marcoand75/MinimaxH3-Studio/issues).

## Get started

1. Install [Python](https://www.python.org/downloads/) 3.12 or 3.13 (Intel Arc requires 3.13).
2. [Download the portable package](https://github.com/marcoand75/MinimaxH3-Studio/releases/latest) and extract
   it wherever you like.
3. Open PowerShell in that folder and run the guided setup:

   ```powershell
   powershell -ExecutionPolicy Bypass -File setup\Setup.ps1
   ```

4. Launch `start.bat` and follow the six steps.

The engine and the AI models are downloaded separately and take tens of GB. If you already have them, the app
uses them where they are, without copying. Once installed, you can generate without Internet too.

On Linux: `./setup/setup.sh`, then `./start.sh`. With Intel Arc, add `-Gpu intel` to the setup command.

## Learn more

| I want to… | Read |
| --- | --- |
| install or update | [Installation](docs/INSTALLER.md) · [Linux](docs/LINUX.md) · [Intel Arc](docs/INTEL_ARC.md) |
| learn how to use it | [Guide by screen](docs/guide/index.md) · [Full guide](docs/USER_GUIDE.md) · [FAQ](docs/FAQ.md) |
| see what's new | [Changelog](CHANGELOG.md) · [Roadmap](docs/ROADMAP.md) |
| automate it (n8n, scripts, apps) | [REST and WebSocket API](docs/API.md) |
| understand how it works | [Technical overview](docs/TECHNICAL.en.md) · [Architecture](docs/ARCHITECTURE.md) · [Models](docs/MODELS.md) |
| build or contribute | [Build](docs/BUILD.md) · [Release](docs/RELEASE.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) |

Most of the documentation is in Italian.

## License

The program is released under the **[MIT](LICENSE)** license. The AI models have their own licenses: check
them before any commercial use ([details](THIRD-PARTY-NOTICES.txt)). Only use images, voices and videos you
have the rights or consent to use.
