# Drive mode for Freefall Desktop (Linux, X11)

Design agreed 17 December 2026, followed by the build plan. Work through the tasks in order, test first, one commit per task. Tick a box only after its check has run.

## Goal

A spoken request such as "type an email to Fred Jones", with Outlook already open and signed in in Chrome, ends with a correct draft on screen and an approval dialog for the send step. Nothing is sent without that approval.

## Agreed behaviour

- **Drive** is a third mode beside Dry run and Act in app. Dry run stays the default.
- The first Drive request for an app shows a consent screen: the app name, that Freefall will use the mouse and keyboard, that the model sees that app's window, how to stop (Esc twice) and how to take over (move the mouse or press a key). Buttons: **Cancel**, **Allow for APP**.
- Consent lasts until Freefall closes or another app is chosen. It is never saved. Later requests for that app start without a dialog.
- Clicks, scrolling, typing and shortcuts reach the chosen app only. If another window is in front or under the pointer, the step is refused. Typing rechecks before every character.
- Every step the engine's safety gate asks about (sending, deleting, paying, closing) opens a dialog showing the exact step. One approval covers one step. Timeout, a missing dialog or a crash all mean no.
- Drive does not start if Esc twice cannot be detected, and does not run on Wayland.
- First version: click, scroll, type and shortcuts in one app that is already open. Opening and switching apps come later.

## Decisions from reading the code

| Question | Decision |
|---|---|
| `XTestInput::post` ignores its `target` | Check ownership inside `post`, immediately before each event. Releases are always allowed. |
| Who owns a point | Ask the X server (`TranslateCoordinates` from the root, then down through the children) and use the first `_NET_WM_PID` found. Do not use `X11::list()`: it drops windows without a pid, so one could cover the target unseen. No pid means refuse. |
| Who gets the keys | `GetInputFocus`, then up through the parents to the first `_NET_WM_PID`. XTest keys follow input focus, not `_NET_ACTIVE_WINDOW`. |
| Same process | Compare pid and start time (`TargetBinding`). |
| The panel is in front when a run starts | The client activates the target window once, at the start of the run. It never does so again, so switching away stops the keys. |
| Focus after an approval dialog closes | `post` waits up to 1.5 s for the target to get focus back, then refuses. |
| Reaching for Approve looks like a takeover | After approval, hold the reply until there has been no user input for 0.5 s, for at most 3 s. Esc twice still stops during that time. |
| Matching an approval to a step | The engine's summary is the command line, optionally followed by ` (target)`. The next command must have the approved `cmd_id`, and the summary must equal its line or start with the line plus ` (`. Otherwise stop the session. |
| Controls the app does not name | The gate recognises Send by its name. Refuse a pointer press where the app's current element table lists nothing (`unnamed_control`), and tell the model to use a listed control. |
| Short requests skip the model | Put a Drive preamble ahead of the request, as `outgoing` does now. It must not contain words the gate treats as risky (send, delete, pay, submit, buy), because the gate scores unnamed steps against the request text. |
| Limits | Drive: `--seconds 300`, `FREEFALL_MAX_SECONDS=300`, job deadline 390 s. Other modes keep 120 s and 210 s. |

## Constraints

- The bundled Python engine is not modified. Its owner proof, provider login and trust checks stay as they are.
- Drive stays refused on Windows and in any client started without `--drive-consent` and `--private`.
- Keep existing settings, the voice installation and the r5 client. A failed build leaves r5 in use.
- No transcripts, screenshots or diagnostic logs in Git. No pushing unless asked.
- Never send a real message in a test. Outlook tests are addressed to the user and stop at the approval dialog.

## Plan

### Task 1: input reaches the target app only

Files: `clients/linux/src/input.rs`, `clients/linux/src/x11.rs`, `clients/linux/src/lib.rs`, `clients/linux/tests/xvfb_e2e.rs`.

Interfaces:
- `input::allowed(op: &Op, cursor: (f64, f64), at: &dyn Fn(f64, f64) -> bool, focus: &dyn Fn() -> bool) -> Result<(), String>` (pure)
- `X11::owner_at(&self, x: i16, y: i16) -> Option<u32>`, `X11::owner_of_focus(&self) -> Option<u32>`, `X11::activate(&self, target: TargetBinding) -> Result<(), String>`

- [ ] Unit tests for `allowed`: motion, press and scroll off target give `off_target_window`; a key press without focus gives `off_target_window: the target app is not in front`; button and key releases pass in every case; a press is judged at the cursor, not at the last motion that was refused.
- [ ] Implement. `post` with `target: None` in Drive is refused with `no_target_app`.
- [ ] `lib.rs`: Drive on Wayland returns `drive mode needs an X11 session`. On X11, call `activate` once after the monitor has started.
- [ ] Nested X server, two windows from different processes: a click on the other window, a click on an overlapping window, a window without a pid, keys with the other window focused, and focus moving away partway through typing. The other window receives nothing in all five.
- [ ] `cargo test -p freefall-linux` passes. Commit.

### Task 2: Drive can start, with consent

Files: `clients/core/src/runner.rs`, `clients/core/src/session.rs`.

Interfaces: `Args.drive_consent: bool` from `--drive-consent`; `outgoing(text: &str, limits: Limits) -> String` with `enum Limits { None, Elements, Drive }`.

- [ ] Tests for `parse_args`: Drive alone, Drive with only `--private`, and Drive with only `--drive-consent` are refused; both together are accepted on Linux and refused elsewhere.
- [ ] Test: a brain whose owner proof was not verified never gets `drive_consent = true`.
- [ ] Test: the Drive preamble contains none of `send`, `delete`, `pay`, `submit`, `buy` and ends with the user's request unchanged.
- [ ] Implement, and update every `Args { .. }` literal (`clients/windows/src/lib.rs`, `clients/linux/tests/xvfb_e2e.rs`).
- [ ] Core, Linux and Windows tests pass. Commit.

### Task 3: approval for each risky step

Files: `clients/core/src/session.rs`, `clients/core/tests/session_fake.rs`, `clients/linux-desktop/confirm.py`, `clients/linux-desktop/test_desktop.py`.

Interfaces: `fn approves(summary: &str, line: &str) -> bool`. `confirm.py` accepts a second payload, `{"step", "request", "app", "seconds"}`, and returns 42 only for **Allow once**.

- [ ] Tests for `approves`: `press #12 (button "Send")` matches `press #12`, and does not match `press #1` or `press #13`.
- [ ] Session tests: an approved step runs once; a different line or `cmd_id` stops the session; timeout, a closed dialog and a missing helper deny; moving the mouse during the dialog does not cancel the step; Esc twice during the dialog or the quiet wait stops it; a second confirmation while one is open is denied.
- [ ] Session test: a Drive press over no listed element gives `unnamed_control` and posts nothing; over a listed one it runs.
- [ ] Dialog tests: the step is shown in full, Cancel is the default, control characters are rejected, text review still works.
- [ ] Implement. Commit.

### Task 4: build the new client

Files: `clients/linux-desktop/compat.py`, `build-deb.sh`, `test_desktop.py`, `LOCAL-TESTING.md`.

- [ ] `OVERLAYS` keys become paths under `clients/` (`core/src/session.rs`, `core/src/runner.rs`, `linux/src/input.rs`, `linux/src/x11.rs`, `linux/src/lib.rs`). `capture-src` in the package keeps the same layout. Tests: each file lands at its path, and a wrong checksum stops the build.
- [ ] Launcher `x11-0.3.0-r6`, with r5 first in `previous()`. Add self-test patterns for `allowed`, the Drive arguments and `approves`, choosing the right Cargo package for each.
- [ ] Build r6 in a scratch root. r5 is untouched. Commit.

### Task 5: the panel

Files: `clients/linux-desktop/app.py`, `runtime.py`, `test_desktop.py`, `README.md`.

- [ ] `request()` tests: Drive needs a target and recorded consent, is refused for the demo model and on Wayland, passes `--drive-consent`, and uses the Drive limits. The other modes' arguments are unchanged.
- [ ] Panel tests: the mode list is Dry run, Act in app, Drive; consent is asked once per app, asked again after another app is chosen, and not written to the preferences file; Cancel sends nothing.
- [ ] The panel shrinks to the drop when a Drive run starts. Activity records the mode as Drive, and explains `off_target_window`, `unnamed_control` and a takeover in plain words.
- [ ] Desktop tests pass. Commit.

### Task 6: prove it

- [x] Nested X server with the real Xed and a scripted model: click, scroll, type and Ctrl+A work; the attempts from Task 1 fail. Esc twice cannot be tested there (script keys count as the agent's): session tests cover it, and the user's physical test is open.
- [x] Version 0.1.9. Build the package and ask the user to install it.
- [ ] Real desktop, disposable Xed document, ChatGPT: scroll, select all, type (done, 0.1.10/r7). The user tests Esc twice and taking over with the mouse (open).
- [ ] Chrome with a local practice page that has To, Subject, Body and Send: check that Chrome lists its controls. If it does not, stop and record what it needs before going on. Send must open the dialog, and Cancel must leave the page unsent.
- [ ] Outlook in Chrome, addressed to the user: the draft is correct and the approval dialog is waiting. The user decides whether to send.
- [ ] Run `make ci`. Update HANDOVER.md and README.md. Commit.

## Most likely to go wrong

1. The hand is still moving the mouse after Approve, so the approved step is cancelled (Task 3).
2. Chrome reports no controls, so Drive can do nothing useful there (Task 6).
3. A menu or autocomplete popup belongs to the app but is a separate window, and is refused (Task 1: test one with Xed's menus).
4. A notification appears over the target in the middle of a click (Task 1: overlapping window).
5. Focus is lost partway through typing, leaving half a sentence. The run stops and says so (Tasks 1 and 5).
