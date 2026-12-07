# Wondershot

<a href="https://recomplauncher.com/game/wondershot"><picture><source media="(prefers-color-scheme: dark)" srcset="https://recomplauncher.com/assets/press/launcher/badge-light.svg"><img alt="Get it on RecompLauncher" src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" height="48"></picture></a>

>**Windows x64 (alpha) · Linux x86-64 (experimental)**  
[Download the Builder](https://github.com/Kendoismebutmaybenot/wondershot/releases) · [Get it on RecompLauncher](https://recomplauncher.com/game/wondershot)

## Features

- **High FPS** with an adjustable frame-rate cap. 120 FPS is tested; switch to 60 FPS if a level misbehaves.
- **Experimental online multiplayer** in Bellabel Park, with optional room codes and private relay by default.
- **Local multiplayer** for up to four players.
- **HDR** with in-game controls and **DualSense HD haptics** over USB.
- **F1 / Insert** opens PC settings.

## Setup

**You need:** a Vulkan-capable PC and your own Switch 2 Edition dump (build `ec47e6f8`), either as a `.nup` or as a folder containing `exefs` and `romfs`. The Switch 1 version won't work. No game files are included.

1. **RecompLauncher:** Open Wondershot and choose **Easy Setup**. **Standalone:** Extract the Builder, then run `WondershotBuilder.exe` on Windows or the AppImage on Linux.
2. Select your dump and install folder, then start the build. The first build can take a while. The standalone Builder includes the tools and can build offline.
3. **Wondershot briefly opens once on its own at the end of the first build to generate HDR shaders.** This is normal. Once the Builder finishes, click **Play**.

If you chose to link your game files instead of copying them, leave them where they are. See the [Linux setup guide](builder/linux/Wondershot.md) for AppImage requirements. For bug reports, include your Wondershot version and `logs/wondershot.log`.

Built on [Longshot](https://git.magicbean.dev/MagicBeanDev/Longshot), with contributions and techniques from [SuperWonders](https://github.com/vfjoo888/SuperWonders) and [RenoDX](https://github.com/clshortfuse/renodx). DualSense haptics use [RenHDrum](https://github.com/trzz1214/RenHDrum). AI assisted development. [GPL-3.0](LICENSE). Not affiliated with Nintendo.

## Online play

Online play is experimental and limited to **Bellabel Park's Local Wireless game rooms**. No Nintendo account or port forwarding is required.

1. Update Wondershot on every PC. Everyone needs compatible game data with the Bellabel Park add-on.
2. Open **F1 / Insert → Online**, enable **Online multiplayer**, and set a nickname. Leave **Private relay** on to keep your IP hidden from other players.
3. In Bellabel Park, choose **Play via Local Wireless**. The host creates a room and can set a four-digit code. Everyone else joins from the room list.

If minigames repeatedly show connection warnings above 60 FPS, try a 60 FPS cap.
