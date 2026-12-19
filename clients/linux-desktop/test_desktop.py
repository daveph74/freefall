# SPDX-License-Identifier: GPL-3.0-only
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
# Mint's qt5ct theme can initialize GTK and require an X display.
os.environ["QT_QPA_PLATFORMTHEME"] = ""
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import tarfile
import hashlib
import io
import compat
from unittest.mock import patch

from PyQt5.QtTest import QTest
from PyQt5.QtCore import Qt
import app
import confirm
import runtime as rt


class Runtime(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        old = rt.ROOT
        self.addCleanup(setattr, rt, "ROOT", old)
        rt.ROOT = Path(self.dir.name)
        self.job = rt.Job(lambda *_: None)

    def test_request(self):
        text = "hello; $(touch nowhere)\n--yes"
        args, env = rt.request(text, "fake:demo", "dry-run", "")
        self.assertIn(text, args)
        self.assertIn("--fake", args)
        self.assertNotIn("--yes", args)
        self.assertEqual(env["FREEFALL_DECIDER"], "local")
        self.assertEqual(env["FREEFALL_PROVIDER"], "fake:demo")

    def test_target_required(self):
        for mode, target in [("background", " "), ("drive", "Firefox")]:
            with self.assertRaises(ValueError):
                rt.request("run", "chatgpt:", mode, target)
        args, env = rt.request("click", "chatgpt:", "background", "Firefox")
        self.assertEqual(args[-2:], ["--private", "Firefox"])
        self.assertNotIn("--yes", args)
        self.assertNotIn("--fake", args)

    def test_review_only_in_named_x11_action(self):
        with (
            patch.dict(os.environ, {"FREEFALL_DESKTOP_REVIEW": "1"}),
            patch.object(compat, "wayland", return_value=False),
        ):
            key = "FREEFALL_DESKTOP_REVIEW"
            for model in ["fake:demo", "chatgpt:"]:
                self.assertNotIn(key, rt.request("go", model, "dry-run", "xed")[1])
            self.assertEqual(rt.request("go", "chatgpt:", "background", "xed")[1][key], "1")
            with patch.object(compat, "wayland", return_value=True):
                self.assertNotIn(key, rt.request("go", "chatgpt:", "background", "xed")[1])

    def test_named_app_requests_say_what_the_app_can_do(self):
        key = "FREEFALL_DESKTOP_ELEMENTS"
        with patch.dict(os.environ, {key: "1"}), patch.object(compat, "wayland", return_value=False):
            for mode in ("dry-run", "background"):
                args, env = rt.request("type David", "chatgpt:", mode, "xed")
                self.assertEqual(env[key], "1")  # a preview has to match the real run
                self.assertIn("type David", args)
            self.assertNotIn(key, rt.request("type David", "chatgpt:", "dry-run", "")[1])
            self.assertNotIn(key, rt.request("type David", "fake:demo", "dry-run", "xed")[1])

    def test_drive_requests(self):
        with patch.object(compat, "wayland", return_value=False):
            args, env = rt.request("Email Fred", "chatgpt:", "drive", "google-chrome", consent=True)
            self.assertEqual(args[args.index("--mode") + 1], "drive")
            self.assertEqual(args[args.index("--private") + 1], "google-chrome")
            self.assertEqual(args[args.index("--seconds") + 1], "300")
            self.assertIn("--drive-consent", args)
            self.assertEqual((env["FREEFALL_MAX_SECONDS"], env["FREEFALL_DESKTOP_REVIEW"]), ("300", "1"))
            self.assertEqual(rt.deadline_for(args), 390)
            self.assertEqual(env["FREEFALL_CONFIRMATIONS"], "true", "risky steps ask by default")
            _, env = rt.request("Email Fred", "chatgpt:", "drive", "google-chrome", consent=True, ask_steps=False)
            self.assertEqual(env["FREEFALL_CONFIRMATIONS"], "false", "Allow everything")
            for bad in (
                dict(consent=False),
                dict(consent=False, ask_steps=False),
                dict(target=""),
                dict(provider="fake:demo"),
                dict(mode="background", ask_steps=False),
                dict(mode="dry-run", ask_steps=False),
            ):
                call = dict(text="Email Fred", provider="chatgpt:", mode="drive", target="google-chrome", consent=True)
                call.update(bad)
                with self.assertRaises(ValueError, msg=str(bad)):
                    rt.request(**call)
            args, env = rt.request("type David", "chatgpt:", "background", "xed")
            self.assertEqual(args[args.index("--seconds") + 1], "120")
            self.assertNotIn("--drive-consent", args)
            self.assertNotIn("FREEFALL_MAX_SECONDS", env)
            self.assertEqual(rt.deadline_for(args), 210)
        with patch.object(compat, "wayland", return_value=True):
            with self.assertRaisesRegex(ValueError, "X11"):
                rt.request("Email Fred", "chatgpt:", "drive", "google-chrome", consent=True)

    def test_drive_refusals_in_plain_words(self):
        for transcript, words in (
            ("c1 ok=false unnamed_control: press only listed controls", "names"),
            ("c1 ok=false off_target_window", "in front"),
            ("c1 ok=false off_target_window: the target app is not in front", "in front"),
            ("c2 ok=false bad_command: interrupted by the user", "took over"),
            ("stopped: Esc pressed twice", "Esc"),
            ("log: confirm false: desktop review", "not approved"),
        ):
            with self.assertRaisesRegex(RuntimeError, words, msg=transcript):
                rt.summary(0, transcript)

    def test_denial_message(self):
        for msg in ["desktop text review", 'type #8 "secret" (field)']:
            with self.assertRaisesRegex(RuntimeError, "not approved|blocked") as raised:
                rt.summary(1, "log: confirm false: " + msg + "\nerror: task stopped")
            self.assertNotIn("secret", str(raised.exception))

    def test_session_key(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "different", "FREEFALL_OWNER_TOKEN": "bad"}):
            args, env = rt.request("test", "openai:model", "dry-run", "", "sensitive")
        self.assertNotIn("sensitive", args)
        self.assertEqual(env["OPENAI_API_KEY"], "sensitive")
        self.assertNotIn("OPENROUTER_API_KEY", env)
        self.assertNotIn("FREEFALL_OWNER_TOKEN", env)
        msg = self.job.run([sys.executable, "-c", "print('say: sensitive')"], env)
        self.assertEqual(msg, "[redacted]")

    def test_pty(self):
        script = (
            "import sys;assert sys.stdin.isatty();print('brain verified: yes');assert input('Freefall shares with Ollama. '+%r)=='';print('say: Works')"
            % rt.PROMPT
        )
        for answer in (True, False):
            seen, made = [], []

            def respond(k, v, seen=seen, answer=answer, made=made):
                if k == "permission":
                    seen.append(v)
                    made[0].accept = answer
                    made[0].answer.set()

            job = rt.Job(respond)
            made.append(job)

            def execute(job=job):
                return job.run([sys.executable, "-c", script], os.environ.copy())

            if answer:
                self.assertEqual(execute(), "Works")
            else:
                with self.assertRaises(InterruptedError):
                    execute()
            self.assertEqual(seen, ["Freefall shares with Ollama. "])

    def test_cancel(self):
        threading.Timer(0.1, self.job.cancel.set).start()
        with self.assertRaises(InterruptedError):
            self.job.run([sys.executable, "-c", "import time;time.sleep(20)"], os.environ.copy())

    def test_errors(self):
        for msg in [
            "a ok=false blocked",
            "log: brain error bad",
            "first capture sent no frame",
            "log: confirm false: send",
        ]:
            with self.assertRaises(RuntimeError):
                rt.summary(0, msg)
        self.assertEqual(rt.summary(0, "a ok=true dry run"), "a ok=true dry run")
        with self.assertRaises(ValueError):
            self.job.transcribe(bytes(100))

    def test_diagnostics(self):
        with (
            patch.object(self.job, "run", return_value="ok=true") as run,
            patch.object(rt, "voice_ready", return_value=True),
            patch.object(self.job, "command", return_value="Please scroll down the page."),
        ):
            self.assertIn("recognised", self.job.diagnose())
            self.assertIn("--fake", run.call_args.args[0])
            self.assertEqual(run.call_args.args[1]["FREEFALL_PROVIDER"], "fake:demo")

    def test_verify_before_extract(self):
        with patch.object(rt, "ENGINE", rt.ROOT / "engine/AppRun"), patch.object(Path, "home", return_value=rt.ROOT):

            def command(args, **opts):
                self.assertEqual(args[0], "curl")
                Path(args[-2]).write_bytes(b"invalid")

            self.job.command = command
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                self.job.install(False)

    def test_setup_downloads_try_ipv4_first(self):
        # A network can advertise IPv6 that goes nowhere. Python then waits for
        # each IPv6 address to time out, longer than the whole setup may take.
        (rt.ROOT / "numpy.py").touch()
        (rt.ROOT / "faster_whisper.py").write_text(
            "import socket\n"
            "class WhisperModel:\n"
            "    def __init__(self, *a, **k):\n"
            "        print([r[4][0] for r in socket.getaddrinfo('host', 443)])\n"
        )
        (rt.ROOT / "fixed.py").write_text(
            "import runpy, socket, sys\n"
            "def lookup(*a, **k):\n"
            "    return [(f, socket.SOCK_STREAM, 6, '', (ip, 443)) for f, ip in (\n"
            "        (socket.AF_INET6, '::1'), (socket.AF_INET, '127.0.0.1'),\n"
            "        (socket.AF_INET6, '::2'), (socket.AF_INET, '127.0.0.2'))]\n"
            "socket.getaddrinfo = lookup\n"
            "sys.argv = sys.argv[1:]\n"
            "sys.path.insert(0, __import__('os').path.dirname(sys.argv[0]))\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')\n"
        )
        result = self.job.command([sys.executable, str(rt.ROOT / "fixed.py"), str(rt.WORKER), "prepare"])
        self.assertEqual(result, "['127.0.0.1', '127.0.0.2', '::1', '::2']")

    def test_speech_packages_install_through_the_ipv4_first_pip(self):
        engine = rt.ROOT / "engine-0.3.0/AppRun"
        engine.parent.mkdir()
        engine.touch()
        calls = []
        self.job.command = lambda args, *a, **k: calls.append(args)
        with patch.object(rt, "ENGINE", engine), patch.object(rt, "VOICE", rt.ROOT / "whisper/bin/python"):
            self.job.install(True)
        pip = next(c for c in calls if "faster-whisper==1.2.1" in c)
        self.assertEqual(Path(pip[1]).name, "net.py")
        self.assertTrue(Path(pip[1]).is_file())
        self.assertEqual(pip[2], "install")
        self.assertIn("--only-binary=:all:", pip)

    def test_speech_packages_survive_one_failed_download(self):
        # Seen live: one lost index request made pip report "from versions:
        # none" and ended the setup. The same install worked straight after.
        engine = rt.ROOT / "engine-0.3.0/AppRun"
        engine.parent.mkdir()
        engine.touch()
        for failures, error in ((1, None), (2, RuntimeError), ("stop", InterruptedError)):
            tries = []

            def command(args, *a, tries=tries, failures=failures, **k):
                if "faster-whisper==1.2.1" in args:
                    tries.append(args)
                    if failures == "stop":
                        raise InterruptedError("Stopped")
                    if len(tries) <= failures:
                        raise RuntimeError("from versions: none")

            self.job.command = command
            with (
                self.subTest(failures),
                patch.object(rt, "ENGINE", engine),
                patch.object(rt, "VOICE", rt.ROOT / "whisper/bin/python"),
            ):
                if error:
                    with self.assertRaises(error):
                        self.job.install(True)
                else:
                    self.job.install(True)
                self.assertEqual(len(tries), 1 if failures == "stop" else 2)
            (rt.ROOT / "voice-ready").unlink(missing_ok=True)

    def test_closed_app_is_named_plainly(self):
        line = "error: --private xed: no app with a window or accessibility tree has that name"
        with self.assertRaises(RuntimeError) as raised:
            rt.summary(1, "brain python: ok\n" + line)
        first, _, rest = str(raised.exception).partition("\n")
        self.assertEqual(first, "“xed” is not open. Open it, check the name and try again.")
        self.assertLess(len(first), 88)  # longer first lines are hidden on the panel
        self.assertIn(line, rest)

    def test_summary_shows_the_answer_and_the_plan(self):
        out = 'c_1 ok=true\nc_2 ok=true\nplan: type #8 "Alpha"\nplan: press cmd+s\nsay: Line one\nsay: Line two'
        self.assertEqual(rt.summary(0, out), 'Line one\nLine two\nWould run: type #8 "Alpha"\nWould run: press cmd+s')
        self.assertEqual(rt.summary(0, "c_1 ok=true\nsay: A blank editor."), "A blank editor.")

    def test_keyboard_refusal_is_explained(self):
        out = (
            "task 1 stopped: Task stopped: command failed or denied\n"
            "c_1 ok=false bad_command: background mode on Linux acts on elements only (press #N)\nerror: task stopped"
        )
        with self.assertRaises(RuntimeError) as raised:
            rt.summary(1, out)
        first, _, rest = str(raised.exception).partition("\n")
        self.assertEqual(first, "This needs shortcuts or the pointer. Act in app only presses buttons and adds text.")
        self.assertLess(len(first), 88)
        self.assertIn("at the cursor", rest)

    def test_command_data_and_timeout_polling(self):
        result = self.job.command(
            [sys.executable, "-c", "import sys,time;time.sleep(.25);print(len(sys.stdin.buffer.read()))"],
            data=b"a" * 100000,
        )
        self.assertEqual(result, "100000")

    def test_loader_failure_is_first(self):
        with self.assertRaisesRegex(RuntimeError, "Update X11 client"):
            rt.summary(
                1,
                "brain python: ok\nnote: startup\nbrain listening on ws://127.0.0.1:8765\nclient: version GLIBC_2.39 not found",
            )

    def test_ubuntu_2204_and_2404(self):
        engine = rt.ROOT / "engine-0.3.0/AppRun"
        engine.parent.mkdir()
        engine.touch()
        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11", "WAYLAND_DISPLAY": ""}):
            for version, expected in [("2.35", True), ("2.39", False), ("2.40", False)]:
                with patch.object(os, "confstr", return_value="glibc " + version):
                    self.assertEqual(compat.needed(engine), expected)
            with patch.object(compat, "wayland", return_value=True):
                self.assertFalse(compat.needed(engine))

    def test_repair_with_fake_build_and_real_pty(self):
        engine = rt.ROOT / "engine-0.3.0/AppRun"
        engine.parent.mkdir()
        engine.write_text("unmodified")
        (engine.parent / "python").mkdir()
        app = b'#!/bin/sh\nexec "$(dirname "$0")/usr/bin/freefall-linux" "$@"\n'
        rel = "clients/linux/packaging/AppRun"
        hashes = {rel: [hashlib.sha1(b"blob %d\0" % len(app) + app).hexdigest(), len(app)]}

        def download(job, url, path):
            with tarfile.open(path, "w:gz") as tf:
                for key in [rel, "../../unexpected"]:
                    item = tarfile.TarInfo("repo/" + key)
                    item.size = len(app)
                    tf.addfile(item, io.BytesIO(app))

        def build(args, cwd, timeout, env):
            self.assertIn("--locked", args)
            self.assertIn("wait_for_private_frame", (cwd / "clients/core/src/runner.rs").read_text())
            if args[1] == "test":
                return "test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 63 filtered out"
            binary = cwd / "target/release/freefall-linux"
            binary.parent.mkdir(parents=True)
            binary.write_text("#!/bin/sh\necho 'brain verified: ok'\necho 'cmd ok=true dry run'\n")

        with (
            patch.object(compat, "download", download),
            patch.object(compat, "SOURCES", hashes),
            patch.object(compat, "toolchain", return_value={}),
            patch.object(self.job, "command", build),
            patch.object(compat, "wayland", return_value=False),
            patch.object(compat, "older_glibc", return_value=True),
            patch.object(rt, "ENGINE", engine),
            patch.object(rt.socket, "socket") as sock,
        ):
            sock.return_value.__enter__.return_value.connect_ex.return_value = 111
            original = hashes[rel][0]
            hashes[rel][0] = "invalid"
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                self.job.repair()
            hashes[rel][0] = original
            with self.assertRaisesRegex(RuntimeError, "demo failed"):
                compat.build(self.job, rt.ROOT, engine, lambda p: (_ for _ in ()).throw(RuntimeError("demo failed")))
            self.assertFalse(compat.launcher(rt.ROOT).exists())
            with patch.object(self.job, "command", side_effect=RuntimeError("compiler failed")):
                with self.assertRaisesRegex(RuntimeError, "compiler failed"):
                    self.job.repair()
            self.assertFalse(compat.launcher(rt.ROOT).exists())
            self.assertIn("passed", self.job.repair())
            self.assertEqual(engine.read_text(), "unmodified")
            self.assertFalse(compat.needed(engine))
            self.assertIn("ok=true", self.job.run(*rt.request("hi", "fake:demo", "dry-run", "")))
            self.assertFalse(any(rt.ROOT.glob("client-build-*")))

    def test_overlay_puts_each_updated_file_at_its_path(self):
        self.assertEqual(
            set(compat.OVERLAYS),
            {
                "core/src/session.rs",
                "core/src/runner.rs",
                "core/src/backend.rs",
                "core/src/fakes.rs",
                "linux/src/input.rs",
                "linux/src/x11.rs",
                "linux/src/lib.rs",
            },
        )
        clients = Path(compat.__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            compat.overlay(work)
            for rel in compat.OVERLAYS:
                self.assertEqual((work / "clients" / rel).read_bytes(), (clients / rel).read_bytes(), rel)
            with patch.dict(compat.OVERLAYS, {"linux/src/x11.rs": "0" * 64}):
                with self.assertRaisesRegex(RuntimeError, "checksum"):
                    compat.overlay(work)

    def test_self_test_must_run_exactly_one_test(self):
        self.assertTrue(compat.one_passed("test result: ok. 1 passed; 0 failed; 0 ignored"))
        for other in (
            "test result: ok. 11 passed; 0 failed",
            "test result: ok. 0 passed; 0 failed",
            "test result: FAILED. 1 passed; 1 failed",
            "",
        ):
            self.assertFalse(compat.one_passed(other), other)

    def test_build_self_tests_cover_drive(self):
        tests = dict((name, pkg) for pkg, name in compat.SELF_TESTS)
        for name, pkg in [
            ("pointer_input_off_the_target_is_refused", "freefall-linux"),
            ("typing_checks_the_target_before_every_character", "freefall-linux"),
            ("drive_runs_on_x11_only", "freefall-linux"),
            ("an_approval_names_one_exact_step", "freefall-client-core"),
            ("drive_needs_one_app_and_the_users_consent", "freefall-client-core"),
            ("desktop_review_requires_exact_field_command", "freefall-client-core"),
        ]:
            self.assertEqual(tests.get(name), pkg, name)
        self.assertEqual(compat.launcher(rt.ROOT).parent.name, "x11-0.3.0-r7")

    def test_temp_compiler_verification(self):
        with (
            patch.object(self.job, "command", side_effect=FileNotFoundError),
            patch.object(compat, "download", lambda j, u, p: p.write_bytes(b"bad")),
        ):
            with self.assertRaisesRegex(RuntimeError, "compiler|checksum"):
                compat.toolchain(self.job, rt.ROOT)

    def test_overlapping_repairs_share_one_build(self):
        engine = rt.ROOT / "engine" / "AppRun"
        engine.parent.mkdir()
        engine.touch()

        def overlapping_download(job, url, archive):
            with patch.object(compat, "download") as second_download:
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    compat.build(self.job, rt.ROOT, engine, self.fail)
                second_download.assert_not_called()
            raise InterruptedError("stop test build")

        with (
            patch.object(compat, "wayland", return_value=False),
            patch.object(compat, "download", side_effect=overlapping_download),
        ):
            # An interrupted build must release the lock for a later attempt.
            for _ in range(2):
                with self.assertRaisesRegex(InterruptedError, "stop test build"):
                    compat.build(self.job, rt.ROOT, engine, self.fail)
        self.assertFalse(compat.launcher(rt.ROOT).exists())

    def test_update_keeps_previous_full_screen_only(self):
        engine = rt.ROOT / "engine-0.3.0/AppRun"
        engine.parent.mkdir()
        engine.touch()
        old = compat.previous(rt.ROOT)
        old.parent.mkdir()
        old.touch()
        with (
            patch.object(compat, "wayland", return_value=False),
            patch.object(compat, "older_glibc", return_value=True),
        ):
            self.assertTrue(compat.update_available(engine))
            self.assertFalse(compat.needed(engine))
            self.assertTrue(compat.needed(engine, True))
            self.assertEqual(compat.client_for(rt.ROOT, False), old)
            self.assertIsNone(compat.client_for(rt.ROOT, True))
            new = compat.launcher(rt.ROOT)
            new.parent.mkdir()
            new.touch()
            self.assertFalse(compat.needed(engine, True))
            self.assertEqual(compat.client_for(rt.ROOT, True), new)
            self.assertTrue(old.exists())

    def test_private_capture_diagnostics(self):
        transcript = (
            "capture: no frame: NoTargetWindow\nfirst capture sent no frame\n"
            "log: brain error instant: No screen frame yet\nerror: task stopped"
        )
        with self.assertRaisesRegex(RuntimeError, "NoTargetWindow"):
            rt.summary(1, transcript)
        self.assertEqual(rt.summary(0, "capture: no frame: NoTargetWindow\na ok=true dry run"), "a ok=true dry run")
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            rt.summary(1, "capture: capture stopped: owner mismatch\nerror: first capture sent no frame")

    def test_codex_override_is_scoped(self):
        with patch.dict(os.environ, {"FREEFALL_CODEX_BIN": "/opt/bin/codex", "FREEFALL_OWNER_TOKEN": "unsafe"}):
            env = rt.request("hello", "chatgpt:", "dry-run", "")[1]
            self.assertEqual(env["FREEFALL_CODEX_BIN"], "/opt/bin/codex")
            self.assertNotIn("FREEFALL_OWNER_TOKEN", env)
            self.assertNotIn("FREEFALL_CODEX_BIN", rt.request("hi", "fake:demo", "dry-run", "")[1])

    def test_silent_input(self):
        with self.assertRaisesRegex(ValueError, "silent"):
            self.job.transcribe(bytes(16000))


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app.QApplication.instance() or app.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(app.STYLE)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        cfg = app.QSettings(str(self.folder / "test.ini"), app.QSettings.IniFormat)
        cfg.setValue("shortcut", False)
        self.w = app.Desktop(cfg)
        self.w.show()
        self.addCleanup(self.w.close)
        QTest.qWait(20)

    def wait(self, condition):
        for _ in range(160):
            if condition():
                return
            QTest.qWait(20)
        self.fail("timeout: " + self.w.history.toPlainText())

    def review(self, **kwargs):
        data = dict(
            app="xed",
            request="Explain AI in two lines.",
            field=8,
            text="An AI system learns from examples.\nIt can recognise <patterns>.",
            seconds=45,
        )
        data.update(kwargs)
        dialog = confirm.Review(data)
        dialog.show()
        self.addCleanup(dialog.close)
        return dialog

    def test_review_exact_and_explicit(self):
        d = self.review()
        self.assertEqual(d.proposal.toPlainText(), "An AI system learns from examples.\nIt can recognise <patterns>.")
        self.assertTrue(d.proposal.isReadOnly())
        self.assertEqual(d.request.toPlainText(), "Explain AI in two lines.")
        self.assertFalse(d.insert.isEnabled())
        QTest.mouseClick(d.insert, Qt.LeftButton)
        self.assertFalse(d.approved)
        self.wait(d.insert.isEnabled)
        QTest.mouseClick(d.insert, Qt.LeftButton)
        self.assertTrue(d.approved)
        self.assertEqual(d.result(), d.Accepted)

    def step(self, **kwargs):
        data = dict(
            app="google-chrome", request="Email Fred about lunch", step='click 812 640 (button "Send")', seconds=45
        )
        data.update(kwargs)
        dialog = confirm.Review(data)
        dialog.show()
        self.addCleanup(dialog.close)
        return dialog

    def test_step_review_shows_the_step_whole(self):
        step = 'press #12 (button "Send") ' + "x" * 300
        d = self.step(step=step)
        self.assertEqual(d.proposal.toPlainText(), step)
        self.assertTrue(d.proposal.isReadOnly())
        self.assertEqual(d.request.toPlainText(), "Email Fred about lunch")
        self.assertEqual(d.insert.text(), "Allow once")
        self.assertTrue(d.cancel.isDefault())
        self.wait(d.insert.isEnabled)
        QTest.mouseClick(d.insert, Qt.LeftButton)
        self.assertTrue(d.approved)

    def test_step_review_never_defaults_to_yes(self):
        for key in (Qt.Key_Return, Qt.Key_Escape):
            d = self.step()
            self.wait(d.insert.isEnabled)
            QTest.keyClick(d, key)
            self.assertFalse(d.approved)

    def test_step_review_rejects_bad_payloads(self):
        good = dict(app="google-chrome", request="Email Fred", step="press ctrl+return", seconds=45)
        confirm.validate(good)
        for bad in (
            {"step": "press\x1b[2J"},
            {"step": "a\u202eb"},
            {"step": " "},
            {"step": "x" * 2001},
            {"step": 5},
            {"seconds": 99},
        ):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                confirm.validate({**good, **bad})
        with self.assertRaises((ValueError, KeyError, TypeError)):
            confirm.validate({**good, "text": "both kinds"})

    def test_review_refuses_demo_mismatch(self):
        d = self.review(
            text="X11 client passed the offline demo. Try a typed dry run.\n"
            "This is a dry run. I plan every click and key, and post nothing."
        )
        d.arm()
        self.assertFalse(d.insert.isEnabled())
        self.assertIn("demo log", d.message.text())
        QTest.mouseClick(d.cancel, Qt.LeftButton)
        self.assertFalse(d.approved)

    def test_review_never_defaults_to_yes(self):
        for key in (Qt.Key_Return, Qt.Key_Escape):
            d = self.review()
            d.arm()
            QTest.keyClick(d, key)
            self.assertFalse(d.approved)
            self.assertFalse(d.isVisible())
        d = self.review()
        d.arm()
        d.until = time.monotonic() - 1
        QTest.mouseClick(d.insert, Qt.LeftButton)
        d.tick()
        self.assertFalse(d.approved)
        self.assertFalse(d.isVisible())

    def test_review_rejects_invalid_payloads(self):
        for bad in [
            dict(text=" "),
            dict(text="hidden\u202e text"),
            dict(app="xed\nChrome"),
            dict(seconds=0),
            dict(seconds=500),
            dict(field=True),
            dict(field=-1),
        ]:
            with self.assertRaises(ValueError):
                self.review(**bad)

    def drive(self, target, answer="ask"):
        w = self.w
        asked, started = [], []

        def ask_drive(parent, app_name, model):
            asked.append((app_name, app.drive_notice(app_name, model)))
            return answer

        with (
            patch.object(app, "ask_drive", ask_drive),
            patch.object(rt, "ENGINE", Path(app.__file__)),
            patch.object(compat, "needed", return_value=False),
            patch.object(compat, "wayland", return_value=False),
            patch.object(w, "start", lambda *a, **k: started.append(a)),
        ):
            w.target.setText(target)
            w.entry.setText("Scroll down")
            w.submit()
        return asked, started

    def drive_envs(self, target, answer="ask"):
        """Run drive() and return (asked, the FREEFALL_CONFIRMATIONS it ran with or None)."""
        envs = []
        real = rt.request

        def request(*a, **k):
            args, env = real(*a, **k)
            envs.append(env["FREEFALL_CONFIRMATIONS"])
            return args, env

        with patch.object(rt, "request", request):
            asked, started = self.drive(target, answer)
        return len(asked), (envs[-1] if started else None)

    def use_drive(self):
        w = self.w
        w.provider.setCurrentText("ChatGPT · Codex")
        w.mode.setCurrentIndex(2)
        self.assertEqual(w.mode.currentText(), "Drive")
        return w

    def test_drive_asks_once_per_app(self):
        w = self.use_drive()
        asked, started = self.drive("xed")
        self.assertEqual(len(asked), 1)
        name, body = asked[0]
        self.assertEqual(name, "xed")
        for words in ("Esc twice", "move the mouse", "ask you first", "Always allow xed", "until Freefall closes"):
            self.assertIn(words, body)
        self.assertEqual(started[0][3], "drive")
        asked, started = self.drive("xed")
        self.assertEqual((len(asked), len(started)), (0, 1), "no dialog once allowed")
        asked, _ = self.drive("gedit")
        self.assertEqual(len(asked), 1, "another app asks")
        asked, _ = self.drive("xed")
        self.assertEqual(len(asked), 0, "xed stays allowed for the session")
        asked, started = self.drive("mousepad", answer=None)
        self.assertEqual(started, [], "cancel starts nothing")
        asked, _ = self.drive("mousepad")
        self.assertEqual(len(asked), 1)
        w.save()
        saved = Path(w.prefs.fileName()).read_text().lower()
        self.assertNotIn("drive", saved, "session choices are never saved")
        self.assertNotIn("consent", saved)

    def test_drive_choices_set_step_questions_and_what_is_saved(self):
        w = self.use_drive()
        self.assertEqual(self.drive_envs("xed", "ask"), (1, "true"), "Ask before sending")
        self.assertEqual(self.drive_envs("gedit", "session"), (1, "false"), "until Freefall closes")
        self.assertEqual(self.drive_envs("gedit"), (0, "false"))
        self.assertEqual(self.drive_envs("mousepad", "always"), (1, "false"), "always")
        self.assertEqual(self.drive_envs("mousepad"), (0, "false"))
        self.assertEqual(app.drive_apps(w.prefs), {"mousepad": "all"}, "only Always is saved")
        self.assertIn("mousepad", w.drive_list.text())
        # A new panel (Freefall reopened) keeps Always and forgets the session.
        again = app.Desktop(w.prefs)
        self.addCleanup(again.deleteLater)
        self.w = again
        self.use_drive()
        self.assertEqual(self.drive_envs("mousepad"), (0, "false"), "always: no dialog after a restart")
        self.assertEqual(self.drive_envs("gedit", None), (1, None), "session choice is gone")
        self.assertTrue(again.forget.isEnabled())
        again.forget_drive_apps()
        self.assertEqual(app.drive_apps(again.prefs), {})
        self.assertFalse(again.forget.isEnabled())
        self.assertEqual(self.drive_envs("mousepad", None), (1, None), "forgotten: asks again")

    def test_saved_drive_apps_are_checked(self):
        cfg = self.w.prefs
        for bad in ("not json", "[]", '{"xed": "ask"}', '{"": "all"}', '{" xed": "all"}', '{"x": 1}'):
            cfg.setValue("drive-apps", bad)
            self.assertEqual(app.drive_apps(cfg), {}, bad)
        cfg.setValue("drive-apps", '{"xed": "all", "bad": "ask"}')
        self.assertEqual(app.drive_apps(cfg), {"xed": "all"})

    def test_drive_activity(self):
        w = self.w
        w.start("task", lambda j: "c_1 ok=true", "Scroll down", "drive", "xed")
        self.wait(lambda: w.job is None)
        self.assertEqual(
            w.log[0], "Drive · xed\nRequest · Scroll down\nResult · The engine reported success. Check xed to confirm."
        )

    def test_activity_tracks_failed_request_only(self):
        w = self.w

        def fail(job):
            raise RuntimeError("Text insertion was not approved.")

        w.start("task", fail, "Explain AI", "background", "xed")
        self.wait(lambda: w.job is None)
        self.assertEqual(w.log[0], "Act in app · xed\nRequest · Explain AI\nStopped · Text insertion was not approved.")
        w.start("check", fail)
        self.wait(lambda: w.job is None)
        self.assertNotIn("Explain AI", w.log[0])

    def test_activity_says_whether_anything_was_done(self):
        # Seen live: a dry run ended in "ok=true" and read like real typing.
        w = self.w
        acks = "c_000000000001 ok=true\nc_000000000002 ok=true"
        for kind, mode, target, value, expected in (
            (
                "task",
                "dry-run",
                "xed",
                acks,
                "Dry run · xed\nRequest · Type Alpha\nResult · Preview only. Nothing was clicked or typed.",
            ),
            (
                "task",
                "dry-run",
                "",
                "A blank editor.",
                "Dry run · Entire screen\nRequest · Type Alpha\nResult · A blank editor.\nPreview only. Nothing was clicked or typed.",
            ),
            (
                "task",
                "background",
                "xed",
                acks,
                "Act in app · xed\nRequest · Type Alpha\nResult · The engine reported success. Check xed to confirm.",
            ),
        ):
            with self.subTest(mode=mode, value=value):
                w.start(kind, lambda j, value=value: value, "Type Alpha", mode, target)
                self.wait(lambda: w.job is None)
                self.assertEqual(w.log[0], expected)

    def test_compact_and_preferences(self):
        w = self.w
        w.shrink()
        self.assertTrue(w.small_mic.isVisible())
        w.expand()
        w.page_to(1)
        w.provider.setCurrentText("OpenAI")
        w.key.setText("DO_NOT_STORE")
        w.save()
        self.assertNotIn("DO_NOT_STORE", Path(w.prefs.fileName()).read_text())
        self.assertTrue(w.mode.isEnabled())
        w.mode.setCurrentIndex(1)
        self.assertEqual(w.go.text(), "Review")
        w.page_to(1)
        w.provider.setCurrentText("Offline demo")
        w.save()
        self.assertFalse(w.mode.isEnabled())
        self.assertFalse(w.key.text())

    def test_cancel_recording(self):
        mic = self.folder / "parec"
        mic.write_text("#!/usr/bin/python3\nimport os,time\nos.write(1,b'12'*9000)\ntime.sleep(5)\n")
        mic.chmod(0o700)
        w = self.w
        with (
            patch.dict(os.environ, {"PATH": str(self.folder)}),
            patch.object(rt, "ENGINE", mic),
            patch.object(rt, "voice_ready", return_value=True),
        ):
            w.reset()
            w.record()
            self.wait(lambda: len(w.pcm) == 18000)
            w.stop()
            w.release()
            self.assertFalse(w.pcm)
            self.assertIsNone(w.job)
            self.assertFalse(w.entry.text())

    def test_microphone_test_never_submits(self):
        w = self.w
        w.auto.setChecked(True)
        w.job = rt.Job(lambda *_: None)
        with patch.object(w, "submit") as submit:
            w.receive(w.job, "mic-test", "Testing speech")
            submit.assert_not_called()
            self.assertFalse(w.entry.text())
            self.assertIn("Testing speech", w.log[0])

    def test_listener_to_engine(self):
        # Simulate the physical microphone, model and engine. Run actual Qt,
        # audio buffering, voice worker I/O, subprocess launch and terminal I/O.
        mic = self.folder / "parec"
        mic.write_text("#!/usr/bin/python3\nimport os,time\nos.write(1,b'12'*9000)\ntime.sleep(5)\n")
        mic.chmod(0o700)
        worker = self.folder / "transcribe.py"
        worker.write_text("import sys\nassert len(sys.stdin.buffer.read())==18000\nprint('scroll down')\n")
        engine = self.folder / "AppRun"
        engine.write_text(
            "#!/usr/bin/python3\nimport sys,os\nassert '--fake' in sys.argv and 'scroll down' in sys.argv\nassert os.getenv('FREEFALL_PROVIDER')=='fake:demo'\nprint('say: simulated scroll')\n"
        )
        engine.chmod(0o700)
        w = self.w
        with (
            patch.dict(os.environ, {"PATH": str(self.folder) + ":" + os.environ["PATH"]}),
            patch.multiple(rt, ROOT=self.folder, ENGINE=engine, VOICE=Path(sys.executable), WORKER=worker),
            patch.object(compat, "older_glibc", return_value=False),
            patch.object(rt, "voice_ready", return_value=True),
            patch.object(rt.socket, "socket") as sock,
        ):
            sock.return_value.__enter__.return_value.connect_ex.return_value = 111
            w.reset()
            QTest.mousePress(w.mic, Qt.LeftButton)
            self.wait(lambda: len(w.pcm) == 18000)
            self.assertEqual(w.pulse.state, "listening")
            QTest.mouseRelease(w.mic, Qt.LeftButton)
            self.wait(lambda: w.job is None)
            self.assertEqual(w.entry.text(), "scroll down")
            self.assertFalse(w.log)
            QTest.mouseClick(w.go, Qt.LeftButton)
            self.wait(lambda: w.job is None)
            self.assertIn("simulated scroll", w.history.toPlainText())
            self.assertFalse(w.entry.text())


if __name__ == "__main__":
    unittest.main()
