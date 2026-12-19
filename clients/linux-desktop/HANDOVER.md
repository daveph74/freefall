# Freefall Desktop handover · 17 December 2026 (night)

## Drive mode (Mint 21.1, X11, glibc 2.35, two or more 1920×1080 screens)

Drive lets Freefall use the mouse and keyboard in **one app the person allows**. Design and build plan: [DRIVE-MODE.md](DRIVE-MODE.md). The first goal is "open Outlook in Chrome and type an email to Fred Jones", stopping at an approval dialog before Send.

**State on this machine.** Package **0.1.9** is installed. Client **x11-0.3.0-r7** is built in `~/.local/share/freefall-desktop` from the branch, and r6 is still there. **0.1.10** is built at `~/Downloads/freefall-desktop_0.1.10_amd64.deb`; all seven client sources in it match their checksums. It has not been installed yet (it needs the person's password). Once it is, the panel uses r7 without another **Update X11 client**.

**Verified live.** ChatGPT through Codex, the real Xed, on this desktop. The panel was driven through its own widgets, and Xed's text was read back over AT-SPI:

- "Scroll down to the end of the document, then select all the text and type: Drive test passed" scrolled, pressed Select All, asked to approve `type "Drive test passed" (the focused element is unknown)`, and typed after **Allow once**. Xed held exactly `Drive test passed`. The dialog was checked from a screenshot and approved by script, as the person had allowed for a disposable Xed document.
- Unanswered, the same dialog timed out and nothing was typed ("That step was not approved").
- A file manager window opened over Xed mid-run: Freefall refused with "Another window was in front of the app", and the file was unchanged.

**Verified in a hidden nested display** (Xephyr inside an unmapped window, metacity, a stand-in brain sending fixed commands to the real r6 client): click, type, Ctrl+A and scroll worked in Xed; a click on another app's window over Xed was refused and that app received nothing; a click on an unlisted spot was refused (`unnamed_control`); Xed's right-click menu was listed and usable.

### Faults found and fixed tonight

| Fault | Fix | Test |
| --- | --- | --- |
| The Linux e2e script's private D-Bus session inherited `DISPLAY=:0` and `/run/user/1000`. An accessibility launcher it started on demand took over the desktop's `at-spi/bus_0` socket and deleted it on exit, so apps started afterwards could not reach AT-SPI until the next login. | The private session gets its own runtime directory (`e2e.sh`, b8a0b53). The person logged out and in to restore the socket. | A decoy `bus_0` was deleted before the fix and kept after, with and without a window manager. |
| `press #N` in Drive called the AT-SPI action. Xed's text view has none ("GetActions doesn't exist"), and on Mint 21 an AT-SPI action can crash GTK apps (at-spi2-atk 2.38). | On Linux, Drive presses with a left click on the middle of the re-read element, through the same app-only checks as any click (594654c). | `a_drive_press_clicks_the_middle_of_the_listed_control` |
| An approved typing step failed with `no_frame_mapping`: new frames pushed its own frame out of the 16-frame history while the dialog was open. | Lines without a position (typing, keys) use the newest frame; pointer lines still need their own (42b6534). | `typing_approved_after_a_long_dialog_still_runs` |
| The approved typing was then refused as "not in front": the dialog took the focus, and the window manager gave it to another window when it closed. | `Input::bring_forward`, called once after a Drive approval; X11 activates the target. `backend.rs` and `fakes.rs` joined the overlays (a5abde4). | `an_approved_drive_step_brings_the_app_forward_again` |

### Next steps

1. **The person's physical test** (needs their keyboard and mouse; XTest input from a script counts as the agent's). After installing 0.1.10: Drive, app `xed`, "Click at the end of the text, then press Enter 20 times, one at a time". Press **Esc twice** mid-run: Activity should say Esc twice stopped it. Run again and move the mouse: Activity should say they took over.
2. **Typing asks every time.** The engine's gate treats a plain `type` as risky when it cannot tell the focused element, so an email may ask for To, Subject and Body as well as Send. Before the Outlook test, decide whether that is acceptable or whether the client should tell the engine which field has focus. The engine itself is upstream code and is not modified on this branch.
3. **Chrome practice page.** Chrome is on the accessibility bus after the re-login (it appears in the AT-SPI app list). Check that a local page with To, Subject, Body and Send lists those controls, that Send opens the dialog, and that Cancel leaves it unsent.
4. **Outlook in Chrome**, addressed to the person, stopping at the approval dialog. They decide whether to send. Never send a real message in a test.
5. **Final whole-branch review** by a fresh reviewer, as the plan's execution skill requires. The decision log for it is `.superpowers/sdd/DRIVE-MODE/progress.md` (git-ignored, on this machine only); its rulings are summarised below.

### Decisions made while building Drive

- Pointer ownership uses `TranslateCoordinates` down from the root to the first window with `_NET_WM_PID`; keys need `GetInputFocus` to resolve to the target. Both compare pid and process start time. Releases always go out, and held keys are tracked so a refusal never leaves Ctrl down.
- `activate` uses `_NET_ACTIVE_WINDOW` (source 2, timestamp 0; metacity warns but obeys) with a window manager, `set_input_focus` without. Keys wait up to 1.5 s for focus.
- Drive needs X11, `--private <app>` and `--drive-consent`. The panel asks once per app per launch and never saves it. With auto-run on, a spoken request runs once the app is allowed; risky steps still ask.
- The model is told Drive's limits ahead of the request, worded so the engine's `risky()` does not flag the preamble.
- A Linux Drive press must land inside a listed element (`unnamed_control`). `hold mouse` is judged at the last point the agent moved to.
- After **Allow once** the step waits until the person has not touched anything for 0.5 s (at most 3 s), so reaching for the dialog is not a takeover. A different step after an approval stops the session.
- The e2e script falls back to Xephyr in a hidden parent window when Xvfb is missing, accepts `FREEFALL_E2E_WM`, and skips its AT-SPI press step with `FREEFALL_E2E_NO_AX_ACTIONS=1` (the at-spi2-atk crash above).
- Self-tests must print exactly `test result: ok. 1 passed; 0 failed`. The new session tests live in `tests/session_fake.rs`, which the client build does not overlay, so they are not in `SELF_TESTS`.
- r7 was rebuilt in place twice tonight instead of becoming r8: it never shipped and exists only on this machine.

### Checks

`cargo test --workspace` and `cargo clippy --workspace --all-targets -D warnings` pass in `clients/`, and `python3 -B -m unittest test_desktop` passes (47 tests). The nested e2e passes with and without metacity.

`make ci` on this machine: lint, schema and Rust pass (the panel's Python was reformatted with ruff and its lint errors fixed; the pushed branch already failed lint before tonight). The Python step had 28 failures out of 5,073 tests, all in the brain's Codex and account tests, which this branch does not change. They pass with `umask 022`: this account's umask is 002, so the test folders are group-writable and the engine rightly refuses a `codex` found there. Run `(umask 022; make ci)` here. The leak check reported a Windows user-folder path in `tests/test_windows_policy.py`, an upstream file; upstream removed it in 278430a, merged on 18 December.

## Fresh review · 18 December 2026

### Assessment

The Linux branch is a meaningful product layer rather than a thin repackaging of upstream. The strongest parts are the narrow trust boundary around one chosen application, fail-closed confirmation handling, focus and process identity checks immediately before input, explicit takeover and stop behaviour, and the decision to keep Drive on X11 until the same guarantees can be proved on Wayland. The tests cover important refusal paths as well as successful actions.

The branch should remain separate from `main` for now. It has good automated and nested-display coverage, but the remaining physical and browser checks exercise behaviour that simulation cannot prove.

### Before the next live test

1. Update the fork's `main` from `walidboulanouar/freefall` first. Upstream is three commits ahead of the fork's current 0.3.0 base. The important Linux-relevant change stops a task after three consecutive turns in which every planned line is refused, instead of exhausting `max_turns` while doing nothing. The other upstream commits are CI and public documentation cleanup.
2. Merge the updated `main` into `linux-desktop`; do not merge `linux-desktop` back into `main` yet.
3. Rerun the branch checks after the merge: `cargo test --workspace`, `cargo clippy --workspace --all-targets -- -D warnings`, `python3 -B -m unittest test_desktop`, the nested X11 e2e, and `(umask 022; make ci)` on this machine.
4. Install package 0.1.10 and confirm the active X11 client is r7 before physical testing.

### After the merge · 18 December 2026

Steps 1 to 3 are done. The fork's `main` was fast-forwarded to upstream `2a563a4` and `main` was merged into `linux-desktop` without conflicts. Upstream changed nothing under `clients/`, so `client-sources.json` needed no update.

Checks on the merged branch, on the first machine (Mint, X11, account umask 002; the system `python3` is 3.10 and `python3.11` is 3.11.0rc1):

| Check | Result |
|---|---|
| `cargo test --workspace` (no brain) | pass, 358 tests |
| `cargo clippy --workspace --all-targets -- -D warnings` | pass |
| `python3 -B -m unittest test_desktop` | pass, 47 tests |
| Nested X11 e2e, with and without metacity | pass with `FREEFALL_E2E_NO_AX_ACTIONS=1`; without it the GTK fixture aborts in at-spi2-atk, the Mint 21 crash noted above |
| `make ci` lint, schema | pass (mypy reports 134, not a gate) |
| `make ci` Python | pass: 5,031 passed, 49 skipped, coverage 89.4% |
| `make ci` Rust | one failure, `brain_e2e::a_refused_first_capture_leaves_a_line`, since fixed: all 10 brain tests pass |
| `make ci` security | pass apart from the leak check, which flagged the path on line 50 of this file (now reworded) |

- **Python for `make ci`.** Build `.venv` and `.tools/venv` on a real Python 3.11 or later. Here neither `uv` nor a 3.11 release is installed, so the Makefile's fallback built them on 3.10 (pins unresolvable). On 3.11.0rc1, pytest crashed in the interpreter (`SystemError: AST constructor recursion depth mismatch`) and two gate tests failed, among them encoded PowerShell being allowed. Both pass on 3.12. These runs used the Python 3.12 bundled with the installed engine (`~/.local/share/freefall-desktop/engine-0.3.0/python/bin/python3.12`, given to the tools as `PYTHON=`). The installed app's brain runs on that 3.12, not on the system rc.
- **The Rust failure predated the merge, and the test is now fixed.** It failed the same way on 8e07acb. This branch's `runner.rs` stops a run whose first capture sends no frame and returns "first capture sent no frame" as its error, which the client prints before exiting with status 2. The test still looked for a printed line and discarded the error. It now checks the returned error and the `capture: no frame: NoTargetWindow` line. The earlier note that Rust passes did not include this test, which needs the real brain (`FREEFALL_PYTHON`, set by `make ci`). `client-sources.json` keeps upstream's hash for this file: it checks the upstream 8fc22dd download, and the installer runs only `--lib` tests.
- **Not done here.** Step 4 and the release gates below. This machine has package 0.1.3 and clients up to r3 installed. 0.1.10 and r7 are on the machine described at the top of this file.
- **0.1.10 built here, 19 December.** `build-deb.sh` was run on this machine into `~/Downloads/freefall-desktop_0.1.10_amd64.deb`. The packaged files have not changed since `ab7fc03`, so it matches the 0.1.10 built on the other machine. It is not installed yet (it needs the person's password). This machine has no r7, so after installing, the panel offers **Update X11 client**, which downloads upstream `8fc22dd` and Rust 1.98.1, checks them, and builds r7.

### After the second merge · 19 December 2026

Upstream added three commits after the first merge: 6557f21 (the Rust gate joins continued lines and gets the typed Freefall agent rule; no case left pending), 7b05b12 (the Windows deny check sees through shell obfuscation; instant scroll; Background keys wait for the screen) and 67d3757 (Background open tells the model the app stays behind; an everyday requests bench). The fork's `main` was fast-forwarded to `67d3757` and merged into `linux-desktop` without conflicts. None of the three touches a file this branch changes.

Upstream did change six gate files listed in `client-sources.json` (`clients/brain/gate/src/{deny,lib,pypatterns,rules}.rs`, `clients/brain/gate/tests/backtracking.rs`, `clients/brain/pycompat/src/pattern.rs`). The list was left alone: the installer downloads and checks upstream `8fc22dd` (`REV` in `compat.py`), so the packaged client is still built from that revision's gate. Building it from the newer gate means moving `REV`, refreshing those hashes and building a new package.

Checks on the merged tree, same machine and same Python 3.12 as above:

| Check | Result |
|---|---|
| `cargo test --workspace` (no brain) | pass, 366 tests |
| `cargo clippy --workspace --all-targets -- -D warnings` | pass |
| `python3 -B -m unittest test_desktop` | pass, 47 tests |
| Nested X11 e2e, with and without metacity | pass with `FREEFALL_E2E_NO_AX_ACTIONS=1` |
| `(umask 022; make ci)` lint, schema | pass |
| `make ci` Python | pass: 5,207 passed, 49 skipped, coverage 89.4% |
| `make ci` Rust | pass, including all 10 brain tests and the release backtracking test |
| `make ci` security | pass: no leaks, pins, pip-audit, cargo-deny, actionlint, zizmor, workflows, conflicts |

The Rust toolchain (1.98.1, from the checksum-checked rustup-init in `compat.py`) was installed in a temporary folder that is cleared between days; reinstall it the same way before the next run.

### Drive asks once per app · 19 December 2026 (0.1.11, 0.1.12)

**What the person saw.** On this machine, with 0.1.10 and r7, Drive in Xed with "Click at the end of the text, then press Enter 20 times, one at a time" asked before every Enter: `press return (the focused element is field, where Return may send)`. The Linux client reports Xed's text view (AT-SPI `text`) as `field`, and the engine treats Return in any text input as a possible send. Its exemption for Return in an editor's text area applies only on macOS, to bundle ids in `EDITOR_APPS` (`gate.py`, `self.platform == "macos"`), in the installed engine and in upstream. A client-side role change to dodge that would weaken the gate, so it was not made. The narrow fix is upstream: an editor list for Linux.

**What was added.** The person asked to approve an app once: asking at each step is slower than doing it by hand, which defeats the point of Freefall. 0.1.11 added "Allow everything" for one panel session; the person then asked for a per-session or always choice. 0.1.12 replaces it. The first Drive request for an app opens one dialog:

- **Always allow <app>**: saved in the panel's settings (`drive-apps`, app -> `all`). No step asks, now or after a restart. **Settings → Forget allowed apps** clears it.
- **Allow until Freefall closes**: the same, kept in memory for this panel session.
- **Ask before sending**: this session, with the step dialog for risky steps, as before.

No step asks means the panel runs that app's Drive requests with `FREEFALL_CONFIRMATIONS=false`. The engine's own setting turns every `confirm` into `allow`, except quit and close shortcuts, which still ask. Deny rules still refuse, and every client check stays (app-only input, front window, Esc twice, takeover). Cancel is the default and Escape. Only Drive with consent can turn questions off (`runtime.request` refuses `ask_steps=False` otherwise); only "always" is saved, and a saved list that does not read as app -> `all` counts as nothing allowed. The installed engine was checked to read `FREEFALL_CONFIRMATIONS` (true and false). The client sends no `confirmations` of its own in `session.create`, and only the review helper gets a cleared environment, so the setting reaches the brain. Only the panel changed (`app.py`, `runtime.py`), so r7 stays and no client update is needed.

This reverses the earlier decision that Drive consent is never saved; the person chose it. Voice auto-run now also runs in any allowed app, saved or for the session.

**Risk.** With either Allow choice, Send in Outlook runs without a dialog. The Outlook gate below must use **Ask before sending**, so it stops at the approval dialog. Do not choose Always allow for a browser used for mail unless sending without a dialog is wanted.

**Checks.** `test_desktop` passes (49 tests: the three choices, what is saved, a reopened panel keeping Always and forgetting the session, Forget, and rejected saved lists). The real consent dialog was driven offscreen: four buttons, Cancel the default, each button returns its choice. ruff check and format pass.

**Physical test, updated.** Use a request without Return: paste about 40 lines into a disposable Xed document and ask "Press the Down arrow 20 times, one at a time" (arrow keys are on the gate's safe list, so they never ask). Or choose Allow until Freefall closes for Xed and use the original Enter request.

### Remaining release gates

- In a disposable Xed document, verify that pressing Esc twice during a multi-step Drive task stops it and that moving the physical mouse is detected as user takeover.
- Use a local Chrome practice page with To, Subject, Body and Send. Confirm that accessibility exposes the controls, Cancel sends nothing, and Send cannot run without the exact one-step approval.
- Test Outlook in Chrome only after the local page succeeds. Address the draft to the user, stop at the approval dialog, and never send a real message as part of the test. Choose **Ask before sending** for Chrome in this test, never an Allow choice.
- Decide whether repeated confirmation for To, Subject and Body is acceptable. If it is too intrusive, pass reliable focused-field information to the engine; do not weaken the safety gate globally.
- Record what was verified on physical hardware separately from simulated, nested-display and unit-test results.

### Review concerns

- The branch carries a substantial overlay over a moving upstream core. Keep the overlay manifest, checksums and launcher revision mechanically consistent whenever upstream is merged.
- The current `make ci` exceptions are explained, but they must not become a blanket reason to ignore new failures. Compare failures with the pre-merge baseline and investigate any changed set.
- Focus can still be lost partway through typing, leaving partial content. Stopping is the correct safe behaviour, but Activity must state clearly that the action may be incomplete.
- Chrome popups, menus and autocomplete windows may not share the ownership shape used by Xed. Treat refusal as correct until ownership can be established safely.

### Recommendation

Proceed with the upstream-to-main and main-to-`linux-desktop` merge, then perform the physical Xed checks. If those pass, move to the local Chrome practice page. Keep the branch in preview status until the Chrome and Outlook draft flows pass without broadening app scope or bypassing confirmation.

## Earlier sessions

### Second machine (Mint 21.1, X11, glibc 2.35), evening of 17 December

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

### First machine

Resume with the **named Xed dry run** below. This Mint X11 machine (glibc 2.35) has desktop package **0.1.3** installed, with engine **0.3.0** and native launcher **x11-0.3.0-r3/AppRun**. The **0.1.4** Debian candidate uses the same r3 launcher. Its installation still needs the user's approval.

### Changes on `linux-desktop`

| Commit | Problem and fix | Verification |
| --- | --- | --- |
| `66506af` | Mint's qt5ct theme tried to open the display during offscreen Qt tests and icon generation. Both now clear the theme for those processes. | All 28 tests passed with the display disabled, and the rebuilt 0.1.3 package contents matched the installed candidate. |
| `1b6b77d` | Two X11 repairs could build concurrently and the second could fail with `ENOTEMPTY` while publishing r3. The updater now locks the shared data directory before checking or building the launcher. | The regression test starts an overlapping repair and checks that interruption permits a retry. All 29 tests passed and the 0.1.4 amd64 package built. |

### Evidence from this machine

- The updater compiled r3 with its temporary Rust toolchain. Its targeted native checks for initial capture, monitor selection and field command parsing passed, followed by the offline demo on a simulated screen.
- The installed local Whisper model recognized synthetic speech. The user also ran **Test mic** and reported a transcript from the physical microphone. A separate short recording triggered the minimum-duration check.
- A submitted scroll request received two successful engine acknowledgements. The visible effect in the target application still needs verification. The source of the unexpected multiline demo text reported during earlier testing is also open.

### Resume testing (first machine)

1. Open a disposable blank Xed document with only that document visible in Xed. In Freefall select **Dry run**, target `xed`, and ask it to describe the editor window. Have the user review the sharing prompt and verify the description and blank document.
2. Switch to **Act in app** with the same target. Ask for `Alpha` and `Bravo` on separate lines. Compare Activity's submitted request with the proposal. If a field review appears, cancel once and check the document. Repeat and choose **Insert once** only for the expected text and field. Confirm both lines in Xed. If the engine performs routine typing directly, record that path and follow the simulated confirmation checks in [LOCAL-TESTING.md](LOCAL-TESTING.md).
3. Have the user hold **Ctrl + Space** until **Listening**, speak a short paragraph request, and release. Compare the transcript, submitted request, proposal (if shown) and visible result. Keep sharing and action approvals with the user. Keep transcripts, screenshots and diagnostic logs local.
4. For the 0.1.4 upgrade, obtain approval, quit the panel normally, install over 0.1.3 and reopen it as the desktop user. Verify the package version, r3 selection and **Settings → Test engine and voice**. Reuse the existing Qt preferences, engine, Whisper environment and model cache. The r2 launcher is available as a fallback.

The tested candidate on this machine is `/tmp/tmp.6VRykaoepb/freefall-desktop_0.1.4_amd64.deb` (SHA-256 `5b91e903d25b1d91c1f96a8c721473f3c063db34c0796419c290eed8d96e6112`). If the temporary file expires, rebuild from the branch using the commands in [LOCAL-TESTING.md](LOCAL-TESTING.md).
