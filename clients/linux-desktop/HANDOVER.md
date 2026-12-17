# Freefall Desktop handover · 17 December 2026

## Second machine (Mint 21.1, X11, glibc 2.35), evening of 17 December

A first install: this machine had no package, settings or voice model. Package **0.1.7** is installed, with engine **0.3.0** and Whisper base.en. The **0.1.8** candidate and its launcher **x11-0.3.0-r5/AppRun** are built and tested. Its installation needs the user's password.

| Fault found | Fix |
| --- | --- |
| The network advertises IPv6 that does not work. pip and the Hugging Face client waited for every IPv6 address to time out, and the model download was stuck for 10 minutes. | `net.py` tries IPv4 first and keeps IPv6 as the fallback (0.1.5). |
| One live setup ended with "from versions: none" for `huggingface-hub`. It did not recur, so the cause is unconfirmed. A lost index request fits. | The package step is retried once (0.1.6). |
| A closed app and a dry run both read as something else ("no app with a window…", "ok=true"). | Plain messages, and Activity names the mode (0.1.6). |
| The client dropped the model's closing `done "…"` answer, so "Describe the editor window" returned nothing. Dry runs never showed their plan. | The client keeps both and the panel shows them (0.1.7, r4). |
| A plan with shortcuts or the pointer is refused in **Act in app**, with a cryptic error. The refusal is upstream's rule and stays. | The message explains it (0.1.7). |
| "type David" always failed in **Act in app**. The engine matches short requests to instant commands and never calls the model. Those use the keyboard, which this mode refuses on Linux. The model was not told the mode's limits either: the engine sends its background hint on macOS only. | The client sends the limits ahead of the request (`outgoing` in runner.rs), which also keeps it off the instant path. The review dialog still shows the user's own words (0.1.8, r5). |

Verified with ChatGPT through Codex and real Xed on this desktop, read back through AT-SPI:

- Typed request for Alpha and Bravo on separate lines: the review timed out and Xed stayed empty. Repeated with **Insert once**, Xed held exactly `Alpha\nBravo`.
- "type David" inserted David at the user's cursor on a blank line. No review dialog opened: the engine allows one plain line into an ordinary text field.
- "please scroll down the page" answered that scrolling is not possible, and changed nothing.
- Dry runs returned a correct description and a plan, and the document did not change.
- The user's microphone works on the Jabra headset. base.en heard "Type Alpha and Bravo" as "Time Alpha and Brahma", so transcripts need a check.

The panel was driven through its own widgets, and **Insert once** was clicked by script at the user's request. Codex needs `(umask 022; npm install -g @openai/codex)`: the engine refuses a group-writable folder. Keep that check.

Still open: a spoken request carried through to an insertion in one run, and apps other than Xed. Scrolling, shortcuts, the pointer and switching apps need Drive mode. The Linux client has an XTest backend for it, but `parse_args` in runner.rs refuses Drive until a consent flow exists.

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
