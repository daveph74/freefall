# Freefall Desktop for Linux

A floating push-to-talk panel for the standard Freefall 0.3.0 Linux engine. This preview targets 64-bit Intel and AMD PCs running Linux Mint or Ubuntu. Version 0.1.3 adds a text review dialog and retains the X11 repair for systems with older glibc, including Ubuntu 22.04 and Mint 21. X11 is the first choice for the global shortcut.

![Freefall Desktop setup screen](panel.png)

## Upgrading from 0.1.0 through 0.1.8

Version 0.1.12 asks once per app in Drive, with no question at each step: **Always allow** (saved, removable in Settings) or **Allow until Freefall closes**. **Ask before sending** keeps the step dialog. It changes only the panel; the r7 client stays.

Version 0.1.10 fixes Drive in apps such as Xed: a press on a listed control is now a mouse click in its middle, through the same app-only checks, instead of an accessibility action that some GTK controls lack (and that can crash GTK apps on Mint 21). Select **Update X11 client** once after upgrading; it builds the r7 client.

Version 0.1.9 adds **Drive** (below): the mouse and keyboard in one app you allow, with a dialog before each send, delete, payment or close. Select **Update X11 client** once after upgrading; it builds the r6 client.

Version 0.1.8 makes short requests such as “type David” work in a named app. The engine used to answer them itself with keyboard input, which this mode refuses. It needs the r5 X11 client.

Version 0.1.7 shows the model's closing answer, lists what a dry run would have done, and names the mode in Activity. Select **Update X11 client** once after upgrading. Named-app requests wait for that update.

Version 0.1.6 retries the speech packages once, so a single lost download no longer ends the setup. It changes nothing for an installation whose setup is complete.

Version 0.1.5 fixes local voice setup on networks that advertise IPv6 without a working connection. Setup could wait on the speech model download until it timed out. The downloads now try IPv4 first and keep IPv6 as the fallback.

Version 0.1.4 prevents simultaneous X11 updates from building two clients for the same directory. It reuses an existing launcher of the same revision.

Quit the running app, install the new package over the previous one and reopen **Freefall Desktop**. The app reuses your model, voice installation and preferences. There is no need to uninstall the previous version.

On X11, select **Update X11 client → Build and test**. The upstream AppImage's client requires glibc 2.39. This update compiles a patched 0.3.0 Rust client against your installed libraries. The previous X11 client remains available for full-screen dry runs while the update is pending. It needs internet access, 2.5 GB of temporary free space and several minutes. Leave the app open. Wait for **X11 client ready**, then try a typed dry run. You do not need to install Rust yourself or replace system glibc.

The repair downloads the [release source](https://github.com/walidboulanouar/freefall/tree/8fc22dd0255aebf05d1aa777dd2920ebdcdd472a). Only files in the packaged manifest are extracted, after their Git blob hashes and sizes match. The updated MIT source files from this fork (core runner.rs and session.rs, and the Linux client's input.rs, x11.rs and lib.rs) are verified by SHA-256 and then substituted before compilation. It builds the X11-only target with Cargo's locked dependencies from crates.io. The Debian package depends on GCC and libc development headers. The repair can use an installed Rust 1.98 or later. Otherwise it verifies rustup-init against the pinned SHA-256 from [rust-lang/docker-rust](https://github.com/rust-lang/docker-rust/blob/master/stable/debian/12/Dockerfile) and uses a temporary Rust 1.98.1 toolchain with separate Cargo and rustup directories. The build does not edit shell profiles. Temporary build files are removed when the job returns.

Native tests cover redraw delays, timeouts, immediate errors, monitor selection and the supported field command format. An offline demo must report a verified engine and a successful simulated action before the candidate is installed at `~/.local/share/freefall-desktop/x11-0.3.0-r5`. The original AppImage installation stays intact. The updated client runs on X11 only. It does not enable Wayland on those systems. If a download or build fails, check Activity and retry after resolving the error.

For an independent microphone check, select the input in **Settings**, choose **Test mic → Start test** and speak for five seconds. Activity shows a local transcript. The test never sends a command. This works even before repairing the engine.

## Testing single-app capture

Keep a blank Xed window visible. Choose **Dry run**, enter `xed` as the target, then type “Describe the editor window”. For a private session the client waits up to four seconds for the selected process to redraw, checks which monitor contains its visible window, and submits the command only after a valid frame. A failed capture never switches to full-screen sharing. If Activity shows NoTargetWindow, check the app name, workspace, minimisation and the app’s accessibility support. A generic screen recording message in earlier builds could mean the app window was not ready.

Try **Act in app** only after a successful named dry run. This mode needs exposed accessibility controls. It cannot type into every app, use keyboard shortcuts or move the pointer. Text is inserted at the cursor and does not replace what is there, so place the cursor first. Voice recognition is independent. If the first pass finds no words, the local recogniser retries with a less restrictive speech threshold. Use **Settings → Test mic** to verify your input before issuing live requests.

## Reviewing text in Xed

Choose **Act in app** with target xed and a disposable document. Review the transcript and approve app access only if it is correct. If the engine asks for extra confirmation for typing in an unnamed text field, the installed X11 client opens a second dialog with the app, field number, original request and proposed text. Check the whole proposal. **Insert once** approves that one command. **Cancel**, Escape, closing the window or waiting 45 seconds denies it. Unexpected demo output disables insertion. Activity labels the submitted request separately from the result or error.

This preview applies only to engine confirmation requests in verified private sessions. Routine typing can still run without a second prompt. Unsupported prompts, held keys and review payloads over 4096 bytes are refused. The helper receives its data over a private pipe and sends no text back. The client checks the approved command ID and line, then applies its usual accessibility and target checks. Approval does not guarantee that the app accepts the text.

## Drive (X11)

**Drive** lets the model use the mouse and keyboard in one app that is already open: clicks, scrolling, typing and shortcuts. Choose **Drive**, enter the app name and your request. The first time for an app, Freefall asks you to allow it, and says how to stop:

- **Always allow <app>**: Freefall works in it without asking, now and after a restart. **Settings → Forget allowed apps** removes it.
- **Allow until Freefall closes**: the same, for this session only.
- **Ask before sending**: for this session, with a dialog before each send, delete, payment or close.

- Input goes to that app only. A click outside its window, or on a window over it, is refused, and typing stops if another window comes in front.
- Freefall only clicks controls the app names through accessibility, so the engine can recognise a Send or Delete button.
- With **Always allow** or **Allow until Freefall closes**, no step asks first, including sending, deleting and paying: the engine runs with confirmations off. Closing or quitting the app still asks, and steps the safety rules block are still refused.
- With **Ask before sending**, sending, deleting, paying and closing windows open a dialog with the exact step. **Allow once** runs that one step; **Cancel**, Escape or waiting denies it.
- Press Esc twice to stop. Moving the mouse or pressing a key while it works takes over and stops the current steps.
- Drive needs an X11 session. It cannot open or switch apps yet.

## Install

Open the Debian package with your package installer or run the following from the download directory.

```sh
sudo apt install ./freefall-desktop_0.1.12_amd64.deb
```

Launch **Freefall Desktop** from the application menu as your normal user.

1. Choose **Set up Freefall** to install the engine and local English voice recognition. For typed commands only, press **Run** on the first screen. Setup needs internet access and roughly 1 GB of free space.
2. If offered, run **Update X11 client** as described above. Open **Settings → Test engine and voice**. This runs Freefall's offline demo with a simulated desktop and tests installed speech recognition with a synthetic voice. It does not use the microphone or your real screen.
3. Hold **Ctrl + Space** on X11 or press and hold the microphone button until you finish speaking. Wait for **Listening**, say “Please scroll down the page”, then release. Review the transcript and press **Run**. The default Offline demo returns scripted actions.
4. To use a real screen, choose a model in **Settings**. Start with **Dry run** and a named application containing harmless example data. **Act in app** can perform supported accessibility actions in the named application. It requires a target, a working stop shortcut and explicit approval. Use the app name shown by its accessibility service. If an app doesn't expose controls through AT-SPI, some actions will be unavailable.

Use the minus button to collapse the panel. Drag the background to move it. The arrow restores it. **Stop** cancels the current job. Escape works with the panel focused. During an engine run on X11, press Escape twice to stop. On Wayland use the stop shortcut granted through the desktop portal. Stopping cannot undo completed actions.

## Settings and privacy

- The default microphone is read via PulseAudio or PipeWire's Pulse compatibility service for at most 30 seconds. Audio goes to local Whisper base.en on the CPU. Raw audio is held in memory. The optional eSpeak NG voice reads responses aloud. This is push-to-talk with a transcript review step, without continuous two-way streaming.
- **ChatGPT · Codex** needs an installed Codex CLI, an eligible plan and a previous `codex login`. If your desktop cannot see the CLI, launch `freefall-desktop` in a terminal where Codex is available. **Ollama** needs a running vision model, for example `ollama pull qwen3-vl:4b`. Other providers take an editable model ID and a session key or the provider's usual API key environment variable. Availability and charges depend on the provider.
- A real request can share the screen, accessible text and your command with the configured provider, even in dry run. A blank app name in dry run means **the entire screen**. Close sensitive windows first. The GUI asks before every real request. Freefall's own recipient prompt remains active and remembers accepted recipients. Keep port 8765 free. App control is scoped to one app. Unrestricted Drive stays disabled. The X11 desktop supports the limited text review described above. Other requests for extra approval are denied.
- Settings are saved through Qt under `~/.config/FreefallDesktop`. The GUI keeps API keys and its last 12 activity entries in memory only. Command text is passed to the upstream CLI as a process argument. Avoid dictating secrets. The upstream engine has its own configuration, logs and consent storage under `~/.config/freefall` and `~/.freefall`. Review any existing custom provider endpoints before use.
- Setup verifies the GitHub release AppImage against the pinned SHA-256 before extracting it in `~/.local/share/freefall-desktop`. No FUSE is needed. A matching AppImage in `~/Downloads` or `~/.local/bin/freefall` is reused. Optional speech setup uses PyPI wheels in an isolated venv and a Hugging Face model in the normal user cache. Dependency and model downloads require trust in those services. After setup, dictation runs offline.
- On Wayland the button is available, but placement and always-on-top behaviour depend on the compositor. Global Ctrl + Space is X11 only. Disable it if it conflicts with another application. A missing tray is fine. Check your desktop's input device and screen-sharing portal if capture fails.

## Build and test

Run inside this directory in a checkout containing the sibling core/src folder on an amd64 Debian-family system with the package dependencies listed in `build-deb.sh`, plus dpkg. Only Python 3.10+ and PyQt5 are necessary to run the simulated tests and build the package.

```sh
/usr/bin/python3 -m unittest -v
sh build-deb.sh
```

The tests use Qt offscreen and stand-ins for the compiler, downloads, microphone, speech model and engine. They do not prove a live installation or Rust compilation on your device. They cover cancellation, consent via a pseudo-terminal, argument handling, verification failure and the voice-to-command flow. Hardware validation should include a real mic, X11 key release, a conflict with another shortcut, a Wayland portal denial, a cancelled sharing prompt, and a successful action in a disposable app.

Remove the launcher with `sudo apt remove freefall-desktop`. Per-user downloads and preferences remain in the directories above. Model caches may be shared with other applications.

## Licensing

The separate PyQt5 desktop frontend in this directory is GPL-3.0-only. See [COPYING](COPYING). The original Freefall project and the separately downloaded engine retain their MIT licence. The drop design follows the [upstream companion](../../app/Sources/FreefallClient/UI/BuddyViews.swift). See [UPSTREAM-LICENSE](UPSTREAM-LICENSE).
