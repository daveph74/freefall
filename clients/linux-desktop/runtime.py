# SPDX-License-Identifier: GPL-3.0-only
"""Freefall Desktop: local speech and the Linux engine."""

from contextlib import ExitStack
import hashlib
import array
import compat
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import socket
import subprocess as sp
import tempfile
import threading
import time

ROOT = Path.home() / ".local/share/freefall-desktop"
ENGINE = ROOT / "engine-0.3.0" / "AppRun"
VOICE = ROOT / "whisper" / "bin/python"
WORKER = Path(__file__).with_name("voice.py")
PIP = Path(__file__).with_name("net.py")
URL = "https://github.com/walidboulanouar/freefall/releases/download/v0.3.0/Freefall-linux-x86_64.AppImage"
DIGEST = "40750bd353c954faa61611cdf4afc6e819dec972d1028a6199eb9b20e6834327"
PROMPT = "Press Enter to accept, or type n and Enter to stop:"
PROVIDERS = {
    "Offline demo": "fake:demo",
    "ChatGPT · Codex": "chatgpt:",
    "Ollama": "ollama:qwen3-vl:4b",
    "OpenAI": "openai:gpt-4.1-mini",
    "Anthropic": "anthropic:claude-sonnet-4-5",
    "Gemini": "gemini:gemini-2.5-flash",
    "OpenRouter": "openrouter:anthropic/claude-haiku-4.5",
}
KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


DRIVE_SECONDS = 300  # a Drive task: clicks, typing and a pause for each approval


def deadline_for(args):
    """How long the panel waits for the engine: the task's own limit plus time to start and stop."""
    mode = args[args.index("--mode") + 1] if "--mode" in args[:-1] else ""
    return 390 if mode == "drive" else 210


def request(text, provider, mode, target, key="", consent=False, ask_steps=True):
    """`ask_steps=False`: the person chose Allow everything for this Drive
    app, so the engine runs with confirmations off (its deny rules, and the
    question before closing or quitting, still apply)."""
    text, target = text.strip(), target.strip()
    if not text or len(text) > 2000:
        raise ValueError("Enter a command of 1–2,000 characters.")
    vendor, sep, model = provider.partition(":")
    if not sep or vendor not in (*KEYS, "chatgpt", "ollama", "fake"):
        raise ValueError("Choose a supported model in Settings.")
    if not model.strip() and vendor != "chatgpt":
        raise ValueError("Enter a model name in Settings.")
    if mode not in ("dry-run", "background", "drive"):
        raise ValueError("Unsupported mode")
    if mode != "dry-run" and not target:
        raise ValueError("Enter the name of the app to control.")
    demo = provider == "fake:demo"
    if demo and mode != "dry-run":
        raise ValueError("Choose a real model for app control.")
    drive = mode == "drive"
    if drive and compat.wayland():
        raise ValueError("Drive needs an X11 session. Choose X11 at login.")
    if drive and not consent:
        raise ValueError("Allow Drive for this app first.")
    if not ask_steps and not drive:
        raise ValueError("Only Drive can run without asking before steps.")
    seconds = DRIVE_SECONDS if drive else 120
    args = [str(ENGINE), "--mode", mode, "--seconds", str(seconds), "--text", text]
    if demo:
        args.append("--fake")
    elif target:
        args += ["--private", target]
    if drive:
        args.append("--drive-consent")
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("FREEFALL_") or k in KEYS.values():
            env.pop(k)
    env.update(
        FREEFALL_PROVIDER=provider,
        FREEFALL_DECIDER="local",
        FREEFALL_POINTER="off",
        FREEFALL_CONFIRMATIONS="true" if ask_steps else "false",
        PYTHONUNBUFFERED="1",
    )
    if target and not demo and not compat.wayland():
        env["FREEFALL_DESKTOP_ELEMENTS"] = "1"  # the client tells the model what Act in app can do
    if mode in ("background", "drive") and not compat.wayland():
        env["FREEFALL_DESKTOP_REVIEW"] = "1"  # the approval dialog answers the engine's questions
    if drive:
        env["FREEFALL_MAX_SECONDS"] = str(DRIVE_SECONDS)
    if vendor == "chatgpt" and os.environ.get("FREEFALL_CODEX_BIN"):
        env["FREEFALL_CODEX_BIN"] = os.environ["FREEFALL_CODEX_BIN"]
    if vendor in KEYS:
        name = KEYS[vendor]
        env[name] = key.strip() or os.environ.get(name, "")
        if not env[name]:
            raise ValueError("Add a session API key in Settings or set " + name + ".")
    return args, env


def stop_group(p):
    if p is None or p.poll() is not None:
        return
    try:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(1.5)
        except sp.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    except ProcessLookupError:
        pass


class Job:
    """One cancellable job per window. Only the worker reaps its own processes."""

    def __init__(self, notify):
        self.request = None
        self.notify = notify
        self.cancel = threading.Event()
        self.answer = threading.Event()
        self.accept = False

    def check(self):
        if self.cancel.is_set():
            raise InterruptedError("Stopped")

    def command(self, args, timeout=600, cwd=None, data=None, env=None):
        self.check()
        with ExitStack() as stack:
            # The recognizer loads its model before reading. Avoid a blocked
            # stdin pipe during model startup and never write PCM to disk.
            source = sp.DEVNULL
            if data is not None:
                source = stack.enter_context(os.fdopen(os.memfd_create("voice"), "w+b"))
                source.write(data)
                source.seek(0)
            p = stack.enter_context(
                sp.Popen(args, cwd=cwd, stdin=source, env=env, stdout=sp.PIPE, stderr=sp.PIPE, start_new_session=True)
            )
            try:
                end = time.monotonic() + timeout
                while True:
                    self.check()
                    try:
                        stdout, stderr = p.communicate(timeout=0.15)
                        out = stdout.decode(errors="replace")
                        break
                    except sp.TimeoutExpired:
                        if time.monotonic() > end:
                            raise RuntimeError("Operation timed out.") from None
                if p.returncode:
                    reason = stderr.decode(errors="replace").strip() or out.strip()
                    raise RuntimeError(reason[-700:] or "Operation failed.")
                return out.strip()
            finally:
                stop_group(p)

    def install(self, voice):
        ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not ENGINE.is_file():
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                image = Path(tmp) / "Freefall.AppImage"
                for src in [Path.home() / ".local/bin/freefall", Path.home() / "Downloads" / URL.split("/")[-1]]:
                    if src.is_file() and src.stat().st_size == 77621752:
                        shutil.copyfile(src, image)
                        if hashlib.sha256(image.read_bytes()).hexdigest() == DIGEST:
                            break
                else:
                    self.notify("status", "Downloading Freefall 0.3.0…")
                    self.command(
                        [
                            "curl",
                            "-fsSL",
                            "--proto",
                            "=https",
                            "--retry",
                            "2",
                            "--max-filesize",
                            "80000000",
                            "-o",
                            str(image),
                            URL,
                        ]
                    )
                if hashlib.sha256(image.read_bytes()).hexdigest() != DIGEST:
                    raise RuntimeError("Freefall checksum failed. Download discarded.")
                self.notify("status", "Verified download. Unpacking…")
                image.chmod(0o700)
                self.command([str(image), "--appimage-extract"], cwd=tmp)
                folder = Path(tmp) / "squashfs-root"
                if not os.access(folder / "AppRun", os.X_OK):
                    raise RuntimeError("Incomplete release. Missing AppRun.")
                folder.rename(ENGINE.parent)
        if voice and not voice_ready():
            self.notify("status", "Installing local speech packages…")
            self.command(["/usr/bin/python3", "-m", "venv", str(VOICE.parents[1])])
            packages = [
                str(VOICE),
                str(PIP),
                "install",
                "--disable-pip-version-check",
                "--only-binary=:all:",
                "faster-whisper==1.2.1",
            ]
            try:
                self.command(packages, 1200)
            except RuntimeError:
                # pip reports one lost index request as a missing package.
                self.notify("status", "Retrying the speech packages…")
                self.command(packages, 1200)
            self.notify("status", "Downloading Whisper base.en…")
            self.command([str(VOICE), str(WORKER), "prepare"], 1200)
            (ROOT / "voice-ready").touch()
        return "Ready. Hold to talk or type a command." if voice_ready() else "Ready for typed requests."

    def repair(self):
        def trial(path):
            args, env = request("hi", "fake:demo", "dry-run", "")
            self.run(args, env, candidate=path)
            return "X11 client passed the offline demo."

        return compat.build(self, ROOT, ENGINE, trial)

    def diagnose(self):
        self.notify("status", "Checking the demo on a simulated screen…")
        args, env = request("hi", "fake:demo", "dry-run", "")
        result = self.run(args, env)
        if not voice_ready():
            return "Engine demo finished. Speech is not installed.\n" + result
        self.notify("status", "Checking local speech with a synthetic voice…")
        text = self.command([str(VOICE), str(WORKER), "check"], 90)
        if "scroll" not in text.lower() or "down" not in text.lower():
            raise RuntimeError("Engine demo finished. Check the speech model. Heard: " + (text or "nothing"))
        return "Engine demo finished. Local speech recognised “" + text + "”\n" + result

    def transcribe(self, pcm):
        if len(pcm) < 8000:
            raise ValueError("Hold the microphone while speaking.")
        peak = max(map(abs, array.array("h", pcm)))
        if peak < 32:
            raise ValueError("Microphone signal is silent. Check mute and choose a microphone in Settings.")
        out = self.command([str(VOICE), str(WORKER), "listen"], 90, data=pcm)
        if not out:
            seconds = len(pcm) / 32000
            hint = (
                "Input is very quiet. Check the microphone and input volume."
                if peak < 650
                else "Try Settings → Test mic and speak for a few seconds."
            )
            raise ValueError(f"No words recognised in {seconds:.1f} seconds. {hint}")
        return out

    def run(self, args, env, candidate=None):
        self.check()
        if args[0] == str(ENGINE):
            if candidate is not None:
                if "--fake" not in args or env.get("FREEFALL_PROVIDER") != "fake:demo":
                    raise RuntimeError("A test client may only run the offline demo.")
                args = [str(candidate)] + args[1:]
            elif client := compat.client_for(ROOT, "--private" in args):
                args = [str(client)] + args[1:]
            elif compat.needed(ENGINE, "--private" in args):
                raise RuntimeError("Select Update X11 client on the main panel.")
            # AppRun would otherwise reuse an unrelated server on the default port.
            with socket.socket() as probe:
                probe.settimeout(0.4)
                if probe.connect_ex(("127.0.0.1", 8765)) == 0:
                    raise RuntimeError("Port 8765 is in use. Close any running Freefall engine first.")
        # Upstream asks for new recipients only on a TTY. Keep that check intact.
        master, slave = pty.openpty()
        try:
            p = sp.Popen(args, env=env, cwd=ROOT, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        data = b""
        deadline = time.monotonic() + deadline_for(args)
        try:
            while True:
                self.check()
                if time.monotonic() > deadline:
                    raise RuntimeError("The engine timed out.")
                if not select.select([master], [], [], 0.12)[0]:
                    if p.poll() is not None:
                        break
                    continue
                try:
                    buf = os.read(master, 8192)
                except OSError as exc:
                    if exc.errno == 5:
                        break
                    raise
                if not buf:
                    break
                data = (data + buf)[-65536:]
                out = data.decode(errors="replace").replace("\r", "")
                if out.rstrip().endswith(PROMPT):
                    self.answer.clear()
                    self.accept = False
                    self.notify("permission", out.split("\n")[-1].split(PROMPT)[0])
                    while not self.answer.wait(0.1):
                        self.check()
                        if p.poll() is not None:
                            raise RuntimeError("Engine closed during approval.")
                    self.check()
                    os.write(master, b"\n" if self.accept else b"n\n")
                    data += b"\nresponded\n"
                    if not self.accept:
                        raise InterruptedError("Sharing declined.")
                if b"waiting for app window" in buf:
                    self.notify("status", "Waiting for the selected app to redraw…")
                elif b"brain verified:" in buf:
                    self.notify("status", "Working on your request…")
            code = p.wait(timeout=5)
            self.check()
            transcript = data.decode(errors="replace")
            for name in KEYS.values():
                if env.get(name):
                    transcript = transcript.replace(env[name], "[redacted]")
            if "brain not verified:" in transcript:
                raise RuntimeError("Could not verify this engine. Close any other Freefall instance.")
            if candidate is not None and not (
                code == 0 and "brain verified:" in transcript and " ok=true" in transcript
            ):
                if code:
                    summary(code, transcript)
                raise RuntimeError("Could not verify the offline demo. Original engine retained.\n" + transcript[-500:])
            return summary(code, transcript)
        finally:
            stop_group(p)
            os.close(master)


def voice_ready():
    return VOICE.exists() and (ROOT / "voice-ready").is_file()


def summary(code, data):
    lines = [line.strip() for line in data.splitlines() if line.strip()]
    if "GLIBC_" in data and "not found" in data:
        raise RuntimeError("This Linux client requires newer glibc. Use Update X11 client in an X11 session.")
    details = [line for line in lines if line.startswith(("capture: ", "error: "))]
    if code and ("first capture sent no frame" in data or "error: NoTargetWindow:" in data):
        hint = "No usable app frame. Check the app name and keep its window open and visible."
        if any("capture stopped:" in part for part in details):
            hint = "App identity changed. Select the intended app again."
        raise RuntimeError("\n".join([hint] + details[-3:]))
    closed = re.search(r"^error: --private (.{1,40}): no app with a window", data, re.M)
    if closed:
        raise RuntimeError(
            f"“{closed[1]}” is not open. Open it, check the name and try again.\n" + "\n".join(details[-1:])
        )
    if any(
        s.startswith(("log: confirm false: desktop text review", "log: confirm false: desktop review")) for s in lines
    ):
        raise RuntimeError("That step was not approved, so it did not run. Check the request and try again.")
    if "stopped: Esc pressed twice" in data:
        raise RuntimeError("Stopped: you pressed Esc twice. Check the app for anything already done.")
    if "unnamed_control" in data:
        raise RuntimeError(
            "Freefall only clicks controls the app names, and this one has no name. "
            "Ask again and name the button or field."
        )
    if "off_target_window" in data:
        raise RuntimeError(
            "Another window was in front of the app, so Freefall stopped. Keep the app in front while Drive works."
        )
    if "interrupted by the user" in data:
        raise RuntimeError("You took over with the mouse or keyboard, so Freefall stopped. Ask again to carry on.")
    if "drive mode needs an X11 session" in data:
        raise RuntimeError("Drive needs an X11 session. Choose X11 at login.")
    if any(s.startswith("log: confirm false:") for s in lines):
        raise RuntimeError("Freefall blocked an action it could not offer for review.")
    if "background mode on Linux acts on elements only" in data:
        raise RuntimeError(
            "This needs shortcuts or the pointer. Act in app only presses buttons and adds text.\n"
            "Place the cursor where the text should go, then ask to type the exact words. Text is added at the cursor."
        )
    errors = [
        s
        for s in lines
        if re.search(r"ok=false|stopped:|brain error|first capture sent no frame|confirm false|^error:", s)
    ]
    if code or errors:
        useful = errors or [
            line for line in lines if not line.startswith(("brain python:", "brain listening", "note:"))
        ]
        raise RuntimeError("\n".join((useful or lines)[-4:])[-900:] or f"Engine exited with status {code}.")
    speech = [s[5:] for s in lines if s.startswith("say: ")]
    plan = ["Would run: " + s[6:] for s in lines if s.startswith("plan: ")]
    results = [s for s in lines if " ok=true" in s]
    if speech or plan:
        return "\n".join(speech + plan)
    if results:
        return "\n".join(results[-5:])
    return "\n".join(lines[-3:]) or "No response from the engine."
