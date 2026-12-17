# Freefall Desktop on Linux Mint

## Goal

Test the branch on a real Mint X11 session, fix reproducible failures in the checkout, rebuild the Debian package and verify the installed app. Keep the working engine, settings, microphone selection and local speech model. Run the application as the desktop user. Keep diagnostic logs, transcripts and screenshots out of Git.

## Starting point

Read README.md here and check the working tree. The desktop package at commit 0e858dc is 0.1.3. The earlier X11 client passed the offline demo, described Xed and acknowledged a simple insertion. A later task returned `confirm false` for a multiline insertion containing two lines of demo output. The prior headless client denied the extra approval. The source of the unexpected proposal is unknown. Compare the actual submitted request with the proposal during reproduction.

Version 0.1.3 passed 28 Python and Qt tests in a simulated environment. The new Rust build, actual X11 confirmation path and voice flow still need hardware validation. Do not assume this version has been installed.

## Baseline

Run from the repository root. Check the output of each step. Missing optional tools are fine at this stage.

```sh
git status --short --branch
getconf GNU_LIBC_VERSION
printf 'Session %s\n' "$XDG_SESSION_TYPE"
dpkg-query -W freefall-desktop
command -v codex
codex --version
codex login status
ls -ld ~/.local/share/freefall-desktop/{engine-*,x11-*}/AppRun
df -h "$HOME"
```

Use the desktop user's normal terminal session. Confirm DISPLAY and the accessibility session are available. Check for a running instance before launching another. Leave unrelated processes alone. The target system previously reported glibc 2.35. Keep the system libc unchanged. Existing CLI login and trust checks should stay intact.

## Build and test

1. Run the Qt suite and build a candidate outside the checkout. From the repository root use the commands below. The Python tests simulate the compiler, model and microphone.
2. If a compatible Rust toolchain is available, also run the native core suite with `cargo test --locked --manifest-path clients/Cargo.toml -p freefall-client-core --lib`. Otherwise use the verified temporary toolchain in the app's X11 updater. Its targeted tests cover initial capture, monitor selection and canonical field commands.
3. If the installed version differs, offer the candidate for local installation. Let the user handle elevated approval and passwords. Quit Freefall normally before replacing it. Reopen **Freefall Desktop** and use **Update X11 client → Build and test** if offered. Allow several minutes and 2.5 GB of temporary space. Verify the active launcher under the user data directory. For 0.1.3 this is `x11-0.3.0-r3/AppRun`. The unmodified AppImage client requires newer glibc on this machine.
4. Confirm **Settings → Test engine and voice** succeeds. It uses simulated input. For actual speech ask the user to run **Test mic** when ready. Do not initiate recording unattended.

```sh
out=$(mktemp -d)
(
  set -eu
  cd clients/linux-desktop
  /usr/bin/python3 -B -m unittest -v
  sh build-deb.sh "$out/freefall-desktop.deb"
  dpkg-deb -f "$out/freefall-desktop.deb" Package Version Architecture
  sha256sum "$out/freefall-desktop.deb"
)
printf 'Candidate directory %s\n' "$out"
```

## Live checks

Use a disposable blank Xed document, with no other sensitive documents visible in the target app. Keep the target set to `xed`. Let the user approve sharing, control and insertion dialogs personally. Do not automate approval, switch to entire-screen capture or enable Drive.

- First try a typed **Dry run** asking for a description of the window. Verify the editor is unchanged.
- In **Act in app**, ask for two lines containing only “Alpha” and “Bravo”, one per line. Check the submitted text in Activity. For a field confirmation, test Cancel first. Verify nothing from the denied step appeared. Repeat and let the user choose **Insert once** only if the field and proposed text match. Verify the actual editor contents and line break. An acknowledgement alone is insufficient.
- The engine may allow a routine action without a second dialog. If so, test the approval path with a deterministic simulated confirmation in the native suite. Record which path was exercised. Test the wrong demo text, timeout, malformed input and a changed command ID or payload. Keep owner verification, target identity checks, stop handling and denial on failure.
- Repeat with Ctrl + Space and a spoken request for a short paragraph about AI. Check the transcript before submission. If the proposal is wrong, distinguish transcription, submitted text, model output, approval and AT-SPI insertion. Never approve an unexpected action to gather evidence.

## Updating the build

Edit tracked sources in the checkout. The desktop runner uses the installed helper at `/usr/share/freefall-desktop/confirm.py`. Editing a checkout alone will not update that helper. For changes to a file listed in `OVERLAYS` in clients/linux-desktop/compat.py (clients/core/src/session.rs and runner.rs, clients/linux/src/input.rs, x11.rs and lib.rs), recalculate its SHA-256 there and advance the X11 launcher revision. A new file to patch needs an `OVERLAYS` entry and a line in build-deb.sh. Keep the prior working client as fallback. The updater reuses an existing revision. It downloads pinned upstream sources and overlays only the listed files. Package and verify any additional native changes explicitly.

Add a focused regression test, rerun the tests, bump the Debian version for changed releases in build-deb.sh and README.md, and rebuild. Keep changes local unless asked to publish. Report the installed version and client revision, what passed on hardware, what was simulated or blocked, and the package path.
