#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
import array
import json
import math
import sys
import threading
from PyQt5.QtCore import Qt, QTimer, QProcess, QSettings, pyqtSignal, QLockFile, QStandardPaths
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QSizePolicy,
    QApplication,
    QCheckBox,
    QComboBox,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

import runtime as rt
import compat
import subprocess
from panel import Floating, Pulse, STYLE, button, label, logo, column, row
from shortcut import Shortcut


def ask(parent, title, body, yes):
    box = QMessageBox(parent)
    box.setWindowTitle("Freefall Desktop")
    box.setTextFormat(Qt.PlainText)
    box.setText(title)
    box.setInformativeText(body)
    ok = box.addButton(yes, QMessageBox.AcceptRole)
    cancel = box.addButton("Cancel", QMessageBox.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec_()
    return box.clickedButton() == ok


MODES = ("dry-run", "background", "drive")


def drive_apps(prefs):
    """The saved Drive apps. Anything unreadable counts as none allowed."""
    try:
        saved = json.loads(prefs.value("drive-apps", "{}") or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    return {
        app: how
        for app, how in saved.items()
        if isinstance(app, str) and app.strip() == app and 0 < len(app) <= 128 and how == "all"
    }


def drive_notice(target, model):
    return (
        f"App: {target}\nModel: {model}\n\n"
        "The model sees this app's window. Clicks, scrolling, typing and shortcuts go to this app only, "
        "and stop if another window comes in front.\n\n"
        f"Always allow {target}: Freefall works in it without asking, now and every time, "
        "including sending, deleting and paying. Remove it in Settings.\n"
        "Allow until Freefall closes: the same, for this session only.\n"
        "Ask before sending: for this session; sending, deleting, paying and closing windows "
        "ask you first, every time.\n\n"
        "Closing or quitting the app always asks, and steps the safety rules block are always refused.\n\n"
        "Stop: press Esc twice.\nTake over: move the mouse or press a key."
    )


def ask_drive(parent, target, model):
    """Drive consent for one app: None (cancelled), "always" (no step asks,
    saved), "session" (no step asks, until the panel closes) or "ask" (risky
    steps ask first, until the panel closes). Cancel is the default and
    Escape."""
    box = QMessageBox(parent)
    box.setWindowTitle("Freefall Desktop")
    box.setTextFormat(Qt.PlainText)
    box.setText(f"Let Freefall use {target}?")
    box.setInformativeText(drive_notice(target, model))
    choices = {
        box.addButton("Always allow " + target, QMessageBox.AcceptRole): "always",
        box.addButton("Allow until Freefall closes", QMessageBox.AcceptRole): "session",
        box.addButton("Ask before sending", QMessageBox.AcceptRole): "ask",
    }
    cancel = box.addButton("Cancel", QMessageBox.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec_()
    return choices.get(box.clickedButton())


class Desktop(Floating):
    event_received = pyqtSignal(object, str, str)

    def __init__(self, prefs):
        super().__init__()
        self.prefs = prefs
        self.job = self.worker = self.recorder = self.hotkey = None
        self.speaker = QProcess(self)
        self.speaker.stateChanged.connect(self.speech_state)
        self.event_received.connect(self.receive)
        self.log = []
        self.compact = False
        # The apps Drive is allowed in, saved: app -> "all" (no step asks)
        # or "ask" (risky steps ask first). Forget them in Settings.
        self.drive_apps = drive_apps(prefs)
        # This session only, never saved: app -> "all" or "ask".
        self.drive_session = {}
        self.pages = QStackedWidget()
        column(self.frame, 18).addWidget(self.pages)
        self.home = self.page()
        self.settings = self.page()
        self.mini = self.page()
        self.build_home()
        self.build_settings()
        self.build_mini()
        self.model_changed()
        self.tray = QSystemTrayIcon(QIcon(logo(64)), self)
        self.menu = QMenu()
        self.menu.addAction("Open Freefall", self.expand)
        self.menu.addAction("Stop", self.stop)
        self.menu.addAction("Quit", self.close)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda reason: self.expand() if reason == QSystemTrayIcon.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.release)
        self.apply_shortcut()
        self.page_to(0)
        self.reset()

    def page(self):
        w = QWidget()
        self.pages.addWidget(w)
        return column(w)

    def build_home(self):
        mark = label("")
        mark.setPixmap(logo(27))
        self.badge = label("Demo", "tag")
        self.options = button("Settings", lambda: self.page_to(1), "flat")
        self.home.addLayout(
            row(
                mark,
                label("Freefall", "brand"),
                None,
                self.badge,
                self.options,
                button("–", self.shrink, "flat", "Compact mode"),
                button("×", self.close, "flat", "Quit"),
            )
        )
        self.pulse = Pulse()
        self.home.addWidget(self.pulse)
        self.title = label("", "title", True)
        self.detail = label("", "detail", True)
        self.detail.setWordWrap(True)
        self.detail.setFixedHeight(42)
        self.home.addWidget(self.title)
        self.home.addWidget(self.detail)
        self.fix = button("Update X11 client", self.repair, "run")
        self.home.addWidget(self.fix)
        self.mic = self.talk_button("Hold to talk")
        self.stopper = button("Stop", self.stop, "stop")
        self.home.addLayout(row(self.mic, self.stopper))
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Ask Freefall to do something…")
        self.entry.setAccessibleName("Command or transcript")
        self.entry.setMaxLength(2000)
        self.entry.returnPressed.connect(self.submit)
        self.go = button("Run  ↗", self.submit, "run")
        self.go.setToolTip("Set up the engine or run the command")
        self.home.addLayout(row(self.entry, self.go))
        self.mode = QComboBox()
        self.mode.addItems(["Dry run", "Act in app", "Drive"])
        self.mode.setAccessibleName("Control mode")
        self.target = QLineEdit()
        self.target.setAccessibleName("Target app name")
        self.target.setPlaceholderText("App name or full screen")
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.home.addLayout(row(self.mode, self.target))
        self.home.addLayout(row(label("ACTIVITY", "caption"), None, button("Clear", self.clear, "flat")))
        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setMinimumHeight(54)
        self.history.setAccessibleName("Session activity")
        self.home.addWidget(self.history, 1)

    def build_settings(self):
        s = self.settings
        s.addLayout(row(label("Settings", "brand"), None, button("Done", self.save, "run")))
        s.addWidget(label("SCREEN MODEL", "caption"))
        self.provider = QComboBox()
        self.provider.addItems(list(rt.PROVIDERS))
        self.provider.setCurrentText(self.prefs.value("provider", "Offline demo"))
        self.provider.currentIndexChanged.connect(self.model_changed)
        s.addWidget(self.provider)
        self.model = QLineEdit()
        self.model.setPlaceholderText("Model ID")
        self.model.setAccessibleName("Model ID")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setAccessibleName("Session API key")
        self.key.setPlaceholderText("API key for this session only")
        s.addWidget(self.model)
        s.addWidget(self.key)
        self.hint = label("")
        self.hint.setWordWrap(True)
        s.addWidget(self.hint)
        s.addWidget(label("VOICE & SHORTCUTS", "caption"))
        self.input_device = QComboBox()
        self.input_device.setAccessibleName("Microphone")
        self.input_device.setToolTip("Microphone for push-to-talk")
        self.input_device.setMinimumWidth(100)
        self.input_device.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.input_device.setMinimumContentsLength(10)
        s.addWidget(self.input_device)
        self.sources()
        self.global_key = QCheckBox("Hold Ctrl + Space from any app (X11)")
        self.auto = QCheckBox("Start dry run on release")
        self.read = QCheckBox("Speak responses with eSpeak NG")
        for name, check in [("shortcut", self.global_key), ("auto", self.auto), ("read", self.read)]:
            check.setChecked(self.prefs.value(name, name == "shortcut", type=bool))
            s.addWidget(check)
        self.keyinfo = label("")
        self.keyinfo.setWordWrap(True)
        s.addWidget(self.keyinfo)
        s.addWidget(label("DRIVE", "caption"))
        self.drive_list = label("")
        self.drive_list.setWordWrap(True)
        s.addWidget(self.drive_list)
        self.forget = button("Forget allowed apps", self.forget_drive_apps)
        s.addWidget(self.forget)
        self.show_drive_apps()
        s.addStretch()
        self.setup_info = label("")
        self.setup_info.setWordWrap(True)
        s.addWidget(self.setup_info)
        self.install_btn = button("Set up local voice", lambda: self.setup(True))
        s.addWidget(self.install_btn)
        self.check = button("Test engine and voice", self.diagnose)
        self.mic_test = button("Test mic", self.test_input)
        s.addLayout(row(self.check, self.mic_test))

    def show_drive_apps(self):
        if self.drive_apps:
            self.drive_list.setText("Always allowed: " + ", ".join(sorted(self.drive_apps)))
        else:
            self.drive_list.setText("No app is always allowed. Drive asks the first time you use an app.")
        self.forget.setEnabled(bool(self.drive_apps or self.drive_session))

    def drive_steps(self, target):
        """How Drive may act in `target`: "all", "ask" or None (not allowed)."""
        return self.drive_apps.get(target) or self.drive_session.get(target)

    def save_drive_apps(self):
        self.prefs.setValue("drive-apps", json.dumps(self.drive_apps, sort_keys=True))
        self.prefs.sync()
        self.show_drive_apps()

    def forget_drive_apps(self):
        self.drive_apps, self.drive_session = {}, {}
        self.prefs.remove("drive-apps")
        self.prefs.sync()
        self.show_drive_apps()

    def sources(self):
        pick = self.prefs.value("microphone", "")
        self.input_device.clear()
        self.input_device.addItem("Microphone · System default", "")
        try:
            listing = subprocess.run(
                ["pactl", "list", "short", "sources"], timeout=1, capture_output=True, text=True, check=True
            ).stdout
            for line in listing.splitlines():
                fields = line.split()
                if len(fields) >= 2 and not fields[1].endswith(".monitor"):
                    self.input_device.addItem(fields[1], fields[1])
        except (OSError, subprocess.SubprocessError):
            pass
        if pick and self.input_device.findData(pick) < 0:
            self.input_device.addItem("Unavailable · " + pick, pick)
        self.input_device.setCurrentIndex(max(0, self.input_device.findData(pick)))

    def build_mini(self):
        self.small_status = label("Ready")
        self.small_status.setFixedWidth(105)
        self.small_mic = self.talk_button("Hold")
        icon = label("")
        icon.setPixmap(logo(30))
        self.small_stop = button("Stop", self.stop, "stop")
        self.mini.addLayout(
            row(
                icon,
                self.small_status,
                self.small_mic,
                self.small_stop,
                button("↗", self.expand, "flat", "Open command panel"),
            )
        )

    def talk_button(self, text):
        b = button(text, style="mic", tip="Hold to record. Release to transcribe.")
        b.pressed.connect(self.record)
        b.released.connect(self.release)
        return b

    def mode_changed(self):
        self.target.setPlaceholderText("Required app name" if self.mode.currentIndex() else "App name or full screen")
        self.go.setText(("Run  ↗", "Review", "Drive  ↗")[self.mode.currentIndex()])

    def model_changed(self):
        name = self.provider.currentText()
        vendor, model = rt.PROVIDERS[name].split(":", 1)
        self.key.clear()
        self.key.setVisible(vendor in rt.KEYS)
        self.model.setVisible(vendor != "fake")
        self.model.setText(self.prefs.value("model-" + vendor, model))
        self.hint.setText(
            {
                "fake": "A simulated screen and a scripted response. No account or API key needed.",
                "chatgpt": "Uses your installed Codex CLI. Run codex login first. Leave the model blank for the plan default.",
                "ollama": "Start Ollama and pull the vision model shown above. Check your server configuration before sharing.",
            }.get(vendor, "Use a vision model. The key stays in memory. A matching environment variable works too.")
        )
        self.badge.setText("Demo" if vendor == "fake" else name.split(" ·")[0])
        self.mode.setCurrentIndex(0)
        self.target.clear()

    def save(self):
        vendor = self.spec().split(":")[0]
        self.prefs.setValue("microphone", self.input_device.currentData())
        self.prefs.setValue("provider", self.provider.currentText())
        self.prefs.setValue("model-" + vendor, self.model.text().strip())
        for name, check in [("shortcut", self.global_key), ("auto", self.auto), ("read", self.read)]:
            self.prefs.setValue(name, check.isChecked())
        self.prefs.sync()
        self.apply_shortcut()
        self.expand()
        self.reset()

    def spec(self):
        return rt.PROVIDERS[self.provider.currentText()].split(":")[0] + ":" + self.model.text().strip()

    def apply_shortcut(self):
        if self.hotkey:
            self.hotkey.close()
            self.hotkey = None
        self.keyinfo.setText("Install local voice first." if not rt.voice_ready() else "Use the on-screen microphone.")
        if self.global_key.isChecked() and rt.voice_ready():
            try:
                self.hotkey = Shortcut(self.hot_start, self.release)
                self.keyinfo.setText("Ctrl + Space is registered on X11.")
            except Exception:
                self.keyinfo.setText(
                    "Global shortcut unavailable. Use Hold to talk on Wayland or if Ctrl + Space is taken."
                )

    def page_to(self, index):
        self.compact = index == 2
        self.pages.setCurrentIndex(index)
        for n in range(self.pages.count()):
            w = self.pages.widget(n)
            w.setMinimumSize(0, 0)
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setFixedSize(348 if self.compact else 448, 88 if self.compact else 636)
        if index == 1:
            self.sources()
            self.setup_info.setText(
                "Speech runs locally with Whisper base.en. Recordings stay in memory. "
                "Only the final command goes to Freefall."
            )
            self.check.setEnabled(rt.ENGINE.is_file())
            self.mic_test.setEnabled(rt.voice_ready())
            self.install_btn.setEnabled(not rt.voice_ready() or not rt.ENGINE.exists())
            self.install_btn.setText("Local voice ready" if rt.voice_ready() else "Set up local voice")
        screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
        r = screen.availableGeometry()
        if self.isVisible():
            self.move(
                max(r.left(), min(self.x(), r.right() - self.width() + 1)),
                max(r.top(), min(self.y(), r.bottom() - self.height() + 1)),
            )

    def shrink(self):
        self.page_to(2)

    def expand(self):
        self.page_to(0)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def status(self, title, text, state="idle"):
        self.title.setText(title)
        mic = "Hold to talk" if rt.voice_ready() else "Set up local voice"
        if not rt.ENGINE.exists():
            mic = "Set up Freefall"
        if state == "listening":
            mic = "Release to finish"
        elif state == "working":
            mic = "Please wait…"
        self.mic.setText(mic)
        self.mic.setToolTip(
            "Hold to record. Release to transcribe." if rt.voice_ready() else "Install the local speech model"
        )
        short = {
            "Set up Freefall": "Set up",
            "Opening mic…": "Opening…",
            "Task finished": "Finished",
            "Review your request": "Review",
            "Starting Freefall": "Working…",
            "Setting up": "Installing",
        }
        self.small_status.setText(short.get(title, title.split()[0]))
        self.detail.setText(text)
        self.pulse.state = state
        self.pulse.update()

    def reset(self):
        self.fix.setVisible(compat.update_available(rt.ENGINE))
        if compat.needed(rt.ENGINE):
            self.status("Client update needed", "Build an X11 client for your installed version of Linux.")
        elif not rt.ENGINE.is_file():
            self.status("Set up Freefall", "Install local voice and the engine, or use Run for text only.")
        elif compat.update_available(rt.ENGINE) and compat.previous(rt.ROOT).is_file():
            self.status("X11 client update", "Update X11 to work in a named app and to see its answers.")
        elif not rt.voice_ready():
            self.status("Ready to type", "Add local voice to use the microphone.")
        else:
            hint = (
                "Hold Ctrl + Space or the microphone button."
                if self.hotkey
                else "Hold the microphone button while speaking."
            )
            self.status("Ready to listen", hint)

        self.lock(False)
        if not self.log:
            self.history.setPlainText(
                "Demo uses a simulated screen. Choose a model in Settings to work with a real app."
                if self.spec() == "fake:demo"
                else "No tasks yet. Dry run previews actions without clicking."
            )

    def lock(self, busy):
        for w in [self.fix, self.options, self.entry, self.go, self.mode, self.target]:
            w.setEnabled(not busy)
        for w in [self.mic, self.small_mic]:
            w.setEnabled(not busy or self.recorder is not None)
        self.stopper.setVisible(busy)
        self.small_stop.setVisible(busy)
        self.small_mic.setVisible(not busy or self.recorder is not None)
        self.small_mic.setText("Hold" if rt.voice_ready() else "Set up")
        if not busy and self.spec() == "fake:demo":
            self.mode.setEnabled(False)
            self.target.setEnabled(False)

    def repair(self):
        if self.job or self.recorder:
            return
        if ask(
            self,
            "Update X11 client?",
            "Build the capture and text review changes with verified Freefall source from GitHub and locked dependencies from crates.io. "
            "If needed, download a temporary compiler from rust-lang.org. Allow several minutes and 2.5 GB of temporary space. "
            "The new client must pass an offline demo. System glibc and the original engine stay unchanged.",
            "Build and test",
        ):
            self.start("repair", lambda j: j.repair())

    def diagnose(self):
        self.save()
        if compat.needed(rt.ENGINE):
            self.repair()
            return
        self.start("check", lambda job: job.diagnose())

    def setup(self, voice):
        if self.job or self.recorder:
            return
        if self.pages.currentIndex() == 1:
            self.save()
        else:
            self.expand()
        desc = "Download and verify the upstream Freefall 0.3.0 Linux engine from GitHub if missing."
        if voice:
            desc += " Install faster-whisper in an isolated Python environment from PyPI and download base.en from Hugging Face. Allow about 1 GB of free space."
        if ask(self, "Set up Freefall on this computer?", desc, "Install"):
            self.start("install", lambda j: j.install(voice))

    def hot_start(self):
        if rt.voice_ready() and rt.ENGINE.exists():
            self.record()

    def test_input(self):
        if not ask(
            self,
            "Test this microphone?",
            "Speak for up to five seconds. The transcript will appear in Activity. It stays on this computer and will not run as a command.",
            "Start test",
        ):
            return
        self.save()
        self.record(test=True)

    def record(self, test=False):
        if self.job or self.recorder or self.pages.currentIndex() == 1 or QApplication.activeModalWidget():
            return
        if not rt.voice_ready() or (not test and not rt.ENGINE.exists()):
            QTimer.singleShot(0, lambda: self.setup(True))
            return
        self.speaker.kill()
        if self.isMinimized():
            self.showNormal()
        self.testing_input = test
        self.pcm = bytearray()
        p = self.recorder = QProcess(self)
        p.readyReadStandardOutput.connect(lambda: self.audio(p))
        p.errorOccurred.connect(lambda _: self.mic_error(p))
        p.finished.connect(lambda *_: self.mic_error(p))
        params = ["--raw", "--rate=16000", "--channels=1", "--format=s16le", "--latency-msec=50"]
        if self.input_device.currentData():
            params.append("--device=" + self.input_device.currentData())
        p.start("parec", params)
        self.lock(True)
        self.status("Opening mic…", "Waiting for the default input device.")
        self.timer.start(5000 if test else 30000)

    def audio(self, p):
        if p is not self.recorder:
            return
        data = bytes(p.readAllStandardOutput())
        self.pcm.extend(data)
        if self.pulse.state != "listening":
            if self.testing_input:
                self.status("Listening", "Five-second microphone test. Say a short sentence.", "listening")
                self.mic.setText("Microphone test")
            else:
                self.status("Listening", "Release to transcribe locally. Maximum 30 seconds.", "listening")
        values = array.array("h", data[: len(data) // 2 * 2])
        self.pulse.level = min(1.0, math.sqrt(sum(i * i for i in values) / max(1, len(values))) / 3000)
        if len(self.pcm) >= 960000:
            self.release()

    def mic_error(self, p):
        if p is self.recorder:
            self.stop()
            self.expand()
            self.status("Microphone unavailable", "Check the default input in your Linux sound settings.")

    def detach(self):
        self.timer.stop()
        p, self.recorder = self.recorder, None
        if p:
            p.kill()
            p.waitForFinished(500)
            p.deleteLater()
        pcm, self.pcm = self.pcm, bytearray()
        self.pulse.level = 0
        return pcm

    def release(self):
        if self.recorder:
            pcm = self.detach()
            if len(pcm) % 2:
                pcm.pop()
            self.start("mic-test" if self.testing_input else "voice", lambda j: j.transcribe(bytes(pcm)))

    def submit(self):
        if self.job or self.recorder:
            return
        if not rt.ENGINE.exists():
            self.setup(False)
            return
        if compat.needed(rt.ENGINE, bool(self.target.text().strip()) and self.spec() != "fake:demo"):
            self.expand()
            self.repair()
            return
        text = self.entry.text().strip()
        target = self.target.text().strip()
        mode = MODES[self.mode.currentIndex()]
        if mode == "drive" and target and self.drive_steps(target) is None:
            try:
                rt.request(text, self.spec(), mode, target, self.key.text(), consent=True)
            except ValueError as e:
                self.status("Check request", str(e))
                return
            self.expand()
            steps = ask_drive(self, target, self.spec())
            if steps is None:
                return
            if steps == "always":
                self.drive_apps[target] = "all"
                self.save_drive_apps()
            else:
                self.drive_session[target] = "all" if steps == "session" else "ask"
                self.show_drive_apps()
        steps = self.drive_steps(target)
        try:
            args, env = rt.request(
                text,
                self.spec(),
                mode,
                target,
                self.key.text(),
                consent=steps is not None,
                ask_steps=not (mode == "drive" and steps == "all"),
            )
        except ValueError as e:
            self.status("Check request", str(e))
            return
        if mode == "drive":
            self.shrink()  # out of the way of the app; Esc twice stops
        elif "--fake" not in args:
            self.expand()
            info = "Model: " + self.spec() + "\nShared view: " + (target or "Entire screen") + "\nRequest: " + text
            if mode == "background":
                info += "\n\nFreefall can interact with this app through accessibility. Check the target and request carefully."
            else:
                info += "\n\nThe model will receive this view and request. Dry run does not click."
            if not ask(
                self, "Allow app control?" if mode == "background" else "Share for a dry run?", info, "Continue"
            ):
                return
            self.shrink()
        self.start("task", lambda j: j.run(args, env), text, mode, "" if "--fake" in args else target, "--fake" in args)

    def start(self, kind, fn, request=None, mode="dry-run", target="", demo=False):
        if self.job:
            return
        j = self.job = rt.Job(lambda k, v: self.event_received.emit(j, k, v))
        j.request = request
        j.mode = mode
        j.target = target
        j.demo = demo
        self.lock(True)
        self.status(
            {
                "install": "Setting up",
                "voice": "Transcribing",
                "task": "Starting Freefall",
                "check": "Testing setup",
                "repair": "Repairing client",
                "mic-test": "Testing microphone",
            }[kind],
            "Please wait. You can stop at any time.",
            "working",
        )

        def work():
            try:
                result = fn(j)
                j.notify(kind, result)
            except InterruptedError as e:
                j.notify("cancel", str(e))
            except Exception as e:
                j.notify("error", str(e))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def receive(self, j, kind, value):
        if self.job is not j:
            return
        if kind in ("permission", "status"):
            if j.cancel.is_set():
                return
            if kind == "permission":
                j.accept = ask(
                    self, "Allow Freefall to share?", value + "\nThe engine remembers accepted recipients.", "Allow"
                )
                j.answer.set()
            else:
                self.detail.setText(value)
            return
        self.job = None
        self.reset()
        if kind == "cancel" or j.cancel.is_set():
            self.status("Stopped", "Check the target app for any completed actions.")
            return
        if kind == "error":
            self.expand()
            first = value.partition("\n")[0]
            self.status("Couldn’t finish", first if 0 < len(first) < 88 else "See Activity for details.")
            self.append(self.entry_for(j, "Stopped", value) if j.request else value)
        elif kind == "mic-test":
            self.expand()
            self.status("Microphone test", "See Activity for your local transcript.")
            self.append("Microphone test · " + value)
        elif kind == "voice":
            if len(value) > self.entry.maxLength():
                self.expand()
                self.status("Command too long", "Try a shorter voice request.")
                return
            self.entry.setText(value)
            allowed = (
                MODES[self.mode.currentIndex()] == "drive" and self.drive_steps(self.target.text().strip()) is not None
            )
            if self.auto.isChecked() and (not self.mode.currentIndex() or allowed):
                self.submit()
            else:
                self.expand()
                self.status("Review your request", "Check the transcript before continuing.")
                self.entry.setFocus()
        elif kind == "task":
            self.expand()
            if all(" ok=true" in line for line in value.splitlines()):
                # Acknowledgements alone say nothing about the visible effect.
                value = "" if j.mode == "dry-run" else f"The engine reported success. Check {j.target} to confirm."
            if j.mode == "dry-run" and not j.demo:
                value = (value + "\nPreview only. Nothing was clicked or typed.").strip()
            self.append(self.entry_for(j, "Result", value))
            self.entry.clear()
            self.status("Task finished", "See Activity for the response.")
            if self.read.isChecked() and rt.shutil.which("espeak-ng"):
                self.speaker.start("espeak-ng", ["--stdin"])
                self.speaker.write(value[:800].encode())
                self.speaker.closeWriteChannel()
        elif kind == "repair":
            self.expand()
            self.status("X11 client ready", "Client tests and offline demo passed. Try a named app in Dry run.")
            self.append(value)
        elif kind == "check":
            self.status("Test complete", "See Activity for results. No microphone or screen was used.")
            self.append(value)
        elif kind == "install":
            self.apply_shortcut()
            self.reset()
            self.append("Setup complete. Select Update X11 client." if compat.needed(rt.ENGINE) else value)

    def entry_for(self, j, outcome, value):
        mode = "Offline demo" if j.demo else {"dry-run": "Dry run", "drive": "Drive"}.get(j.mode, "Act in app")
        view = "Simulated screen" if j.demo else j.target or "Entire screen"
        return f"{mode} · {view}\nRequest · {j.request}\n{outcome} · {value}"

    def append(self, text):
        self.log.insert(0, text)
        self.log = self.log[:12]
        self.history.setPlainText("\n\n".join(self.log))

    def clear(self):
        self.log.clear()
        self.history.clear()

    def speech_state(self, state):
        if not self.job and not self.recorder:
            self.stopper.setVisible(bool(state))
            self.small_stop.setVisible(bool(state))

    def stop(self):
        self.speaker.kill()
        if self.recorder:
            self.detach()
            self.reset()
        if self.job:
            self.job.cancel.set()
            self.status("Stopping", "Waiting for Freefall to close.")
        else:
            self.status("Stopped", "Ready for another request.")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self.pages.currentIndex() == 1:
                self.save()
            elif self.job or self.recorder or self.speaker.state():
                self.stop()
            else:
                self.expand() if self.compact else self.shrink()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.stop()
        if self.worker and self.worker.is_alive():
            self.worker.join(3)
        if self.hotkey:
            self.hotkey.close()
        self.tray.hide()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Freefall Desktop")
    app.setWindowIcon(QIcon(logo(128)))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    lock = QLockFile(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation) + "/freefall-desktop.lock")
    if not lock.tryLock(100):
        QMessageBox.information(None, "Freefall", "Freefall is already open. Check your panel or system tray.")
        return 1
    win = Desktop(QSettings("FreefallDesktop", "Preferences"))
    screen = app.primaryScreen().availableGeometry()
    win.move(screen.center() - win.rect().center())
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
