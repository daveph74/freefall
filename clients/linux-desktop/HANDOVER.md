# Freefall Desktop handover · 17 December 2026

## Second machine (Mint 21.1, X11, glibc 2.35), evening of 17 December

A first install: this machine had no package, settings or voice model. Package **0.1.5** is installed, with engine **0.3.0**, launcher **x11-0.3.0-r3/AppRun** and Whisper base.en. **0.1.6** only adds a download retry during setup, so it needs no reinstall here.

| Fault found | Fix |
| --- | --- |
| The network advertises IPv6 that does not work. pip and the Hugging Face client waited for every IPv6 address to time out, and the model download was stuck for 10 minutes. | `net.py` tries IPv4 first and keeps IPv6 as the fallback (0.1.5). |
| One live setup ended with "from versions: none" for `huggingface-hub`. It did not recur in five later runs, so the cause is unconfirmed. A lost index request fits. | The package step is retried once (0.1.6). |

Checked here: the setup, the engine demo, speech recognition with a synthetic voice, and that Ctrl + Space can be grabbed. In an isolated Xephyr display with real Xed and a local scripted model, capture worked, a dry run changed nothing, and a two-line insertion opened the review dialog with the right text. The dialog timed out and nothing was inserted.

Still open: the physical microphone, holding Ctrl + Space, **Insert once**, and any run with a real model. The engine refuses Codex while its folder is group-writable, which is what npm leaves with umask 002. Install it with `(umask 022; npm install -g @openai/codex)`. Keep the engine's trust check.

## First machine

Resume with the **named Xed dry run** below. This Mint X11 machine (glibc 2.35) has desktop package **0.1.3** installed, with engine **0.3.0** and native launcher **x11-0.3.0-r3/AppRun**. The **0.1.4** Debian candidate uses the same r3 launcher. Its installation still needs the user's approval.

## Changes on `linux-desktop`

| Commit | Problem and fix | Verification |
| --- | --- | --- |
| `66506af` | Mint's qt5ct theme tried to open the display during offscreen Qt tests and icon generation. Both now clear the theme for those processes. | All 28 tests passed with the display disabled, and the rebuilt 0.1.3 package contents matched the installed candidate. |
| `1b6b77d` | Two X11 repairs could build concurrently and the second could fail with `ENOTEMPTY` while publishing r3. The updater now locks the shared data directory before checking or building the launcher. | The regression test starts an overlapping repair and checks that interruption permits a retry. All 29 tests passed and the 0.1.4 amd64 package built. |

## Evidence from this machine

- The updater compiled r3 with its temporary Rust toolchain. Its targeted native checks for initial capture, monitor selection and field command parsing passed, followed by the offline demo on a simulated screen.
- The installed local Whisper model recognized synthetic speech. The user also ran **Test mic** and reported a transcript from the physical microphone. A separate short recording triggered the minimum-duration check.
- A submitted scroll request received two successful engine acknowledgements. The visible effect in the target application still needs verification. The source of the unexpected multiline demo text reported during earlier testing is also open.

## Resume testing

1. Open a disposable blank Xed document with only that document visible in Xed. In Freefall select **Dry run**, target `xed`, and ask it to describe the editor window. Have the user review the sharing prompt and verify the description and blank document.
2. Switch to **Act in app** with the same target. Ask for `Alpha` and `Bravo` on separate lines. Compare Activity's submitted request with the proposal. If a field review appears, cancel once and check the document. Repeat and choose **Insert once** only for the expected text and field. Confirm both lines in Xed. If the engine performs routine typing directly, record that path and follow the simulated confirmation checks in [LOCAL-TESTING.md](LOCAL-TESTING.md).
3. Have the user hold **Ctrl + Space** until **Listening**, speak a short paragraph request, and release. Compare the transcript, submitted request, proposal (if shown) and visible result. Keep sharing and action approvals with the user. Keep transcripts, screenshots and diagnostic logs local.
4. For the 0.1.4 upgrade, obtain approval, quit the panel normally, install over 0.1.3 and reopen it as the desktop user. Verify the package version, r3 selection and **Settings → Test engine and voice**. Reuse the existing Qt preferences, engine, Whisper environment and model cache. The r2 launcher is available as a fallback.

The tested candidate on this machine is `/tmp/tmp.6VRykaoepb/freefall-desktop_0.1.4_amd64.deb` (SHA-256 `5b91e903d25b1d91c1f96a8c721473f3c063db34c0796419c290eed8d96e6112`). If the temporary file expires, rebuild from the branch using the commands in [LOCAL-TESTING.md](LOCAL-TESTING.md).
