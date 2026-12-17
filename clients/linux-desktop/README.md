# Freefall Desktop for Linux

A floating push-to-talk panel for the standard Freefall 0.3.0 Linux engine. This preview targets 64-bit Intel and AMD PCs running Linux Mint 22 or Ubuntu 24.04. X11 is the first choice for the global shortcut.

![Freefall Desktop setup screen](panel.png)

## Install

Open the Debian package with your package installer or run the following from the download directory.

```sh
sudo apt install ./freefall-desktop_0.1.0_amd64.deb
```

Launch **Freefall Desktop** from the application menu as your normal user.

1. Choose **Set up Freefall** to install the engine and local English voice recognition. For typed commands only, press **Run** on the first screen. Setup needs internet access and roughly 1 GB of free space.
2. Open **Settings → Test engine and voice**. This runs Freefall's offline demo with a simulated desktop and tests installed speech recognition with a synthetic voice. It does not use the microphone or your real screen.
3. Hold **Ctrl + Space** on X11 or press and hold the microphone button until you finish speaking. Wait for **Listening**, say “Please scroll down the page”, then release. Review the transcript and press **Run**. The default Offline demo returns scripted actions.
4. To use a real screen, choose a model in **Settings**. Start with **Dry run** and a named application containing harmless example data. **Act in app** can perform supported accessibility actions in the named application. It requires a target, a working stop shortcut and explicit approval. Use the app name shown by its accessibility service. If an app doesn't expose controls through AT-SPI, some actions will be unavailable.

Use the minus button to collapse the panel. Drag the background to move it. The arrow restores it. **Stop** cancels the current job. Escape works with the panel focused. During an engine run on X11, press Escape twice to stop. On Wayland use the stop shortcut granted through the desktop portal. Stopping cannot undo completed actions.

## Settings and privacy

- The default microphone is read via PulseAudio or PipeWire's Pulse compatibility service for at most 30 seconds. Audio goes to local Whisper base.en on the CPU. Raw audio is held in memory. The optional eSpeak NG voice reads responses aloud. This is push-to-talk with a transcript review step, without continuous two-way streaming.
- **ChatGPT · Codex** needs an installed Codex CLI, an eligible plan and a previous `codex login`. If your desktop cannot see the CLI, launch `freefall-desktop` in a terminal where Codex is available. **Ollama** needs a running vision model, for example `ollama pull qwen3-vl:4b`. Other providers take an editable model ID and a session key or the provider's usual API key environment variable. Availability and charges depend on the provider.
- A real request can share the screen, accessible text and your command with the configured provider, even in dry run. A blank app name in dry run means **the entire screen**. Close sensitive windows first. The GUI asks before every real request. Freefall's own recipient prompt remains active and remembers accepted recipients. Keep port 8765 free. App control is scoped to one app. The upstream client refuses unrestricted Drive and denies risky action confirmations. The desktop preserves these restrictions.
- Settings are saved through Qt under `~/.config/FreefallDesktop`. The GUI keeps API keys and its last 12 activity entries in memory only. Command text is passed to the upstream CLI as a process argument. Avoid dictating secrets. The upstream engine has its own configuration, logs and consent storage under `~/.config/freefall` and `~/.freefall`. Review any existing custom provider endpoints before use.
- Setup verifies the GitHub release AppImage against the pinned SHA-256 before extracting it in `~/.local/share/freefall-desktop`. No FUSE is needed. A matching AppImage in `~/Downloads` or `~/.local/bin/freefall` is reused. Optional speech setup uses PyPI wheels in an isolated venv and a Hugging Face model in the normal user cache. Dependency and model downloads require trust in those services. After setup, dictation runs offline.
- On Wayland the button is available, but placement and always-on-top behaviour depend on the compositor. Global Ctrl + Space is X11 only. Disable it if it conflicts with another application. A missing tray is fine. Check your desktop's input device and screen-sharing portal if capture fails.

## Build and test

Run inside this directory on an amd64 Debian-family system with the package dependencies listed in `build-deb.sh`, plus dpkg. Only Python 3.10+ and PyQt5 are necessary to run the simulated tests and build the package.

```sh
/usr/bin/python3 -m unittest -v
sh build-deb.sh
```

The tests use Qt offscreen and stand-ins for the microphone, speech model and engine. They cover cancellation, consent via a pseudo-terminal, argument handling, verification failure and the voice-to-command flow. Hardware validation should include a real mic, X11 key release, a conflict with another shortcut, a Wayland portal denial, a cancelled sharing prompt, and a successful action in a disposable app.

Remove the launcher with `sudo apt remove freefall-desktop`. Per-user downloads and preferences remain in the directories above. Model caches may be shared with other applications.

## Licensing

The separate PyQt5 desktop frontend in this directory is GPL-3.0-only. See [COPYING](COPYING). The original Freefall project and the separately downloaded engine retain their MIT licence. The drop design follows the [upstream companion](../../app/Sources/FreefallClient/UI/BuddyViews.swift). See [UPSTREAM-LICENSE](UPSTREAM-LICENSE).
