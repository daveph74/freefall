# SPDX-License-Identifier: GPL-3.0-only
"""One-shot X11 field approval. Only an explicit click returns 42."""
import json
import sys
import time
import unicodedata
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QApplication, QDialog, QPlainTextEdit
from panel import STYLE, button, column, label, row


def validate(data):
    for name, limit in (("text", 2000), ("request", 2000), ("app", 128)):
        value = data[name]
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(name)
        for c in value:
            if c in "\n\t" and name != "app":
                continue
            if unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
                raise ValueError(name)
    if type(data["field"]) is not int or not 1 <= data["field"] <= 4294967295:
        raise ValueError("field")
    if type(data["seconds"]) is not int or not 3 <= data["seconds"] <= 45:
        raise ValueError("seconds")


class Review(QDialog):
    def __init__(self, data):
        validate(data)
        super().__init__()
        self.setWindowTitle("Freefall Desktop")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.resize(480, 480)
        self.approved = False
        self.until = time.monotonic() + data["seconds"]
        layout = column(self, 20)
        layout.addWidget(label("Review text before inserting", "brand"))
        target = label(f'{data["app"]}   ·   Field #{data["field"]}', "tag")
        target.setWordWrap(True)
        layout.addWidget(target)
        layout.addWidget(label("YOUR REQUEST", "caption"))
        self.request = QPlainTextEdit()
        self.request.setReadOnly(True)
        self.request.setPlainText(data["request"])
        self.request.setFixedHeight(78)
        layout.addWidget(self.request)
        layout.addWidget(label("PROPOSED TEXT", "caption"))
        self.proposal = QPlainTextEdit()
        self.proposal.setReadOnly(True)
        self.proposal.setPlainText(data["text"])
        layout.addWidget(self.proposal, 1)
        self.message = label("")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.cancel = button("Cancel", self.reject)
        self.cancel.setDefault(True)
        self.cancel.setFocus()
        self.insert = button("Insert once", self.approve_once, "run")
        self.insert.setFocusPolicy(Qt.NoFocus)
        self.insert.setEnabled(False)
        self.clock = label("")
        layout.addLayout(row(self.clock, None, self.cancel, self.insert))
        demo = ("X11 client passed the offline demo.", "I plan every click and key, and post nothing.")
        self.mismatch = any(part in data["text"] and part not in data["request"] for part in demo)
        if self.mismatch:
            self.message.setText("This looks like Freefall’s demo log. Cancel and check your request.")
            self.message.setStyleSheet("color: #ffbd86")
        else:
            self.message.setText("Cancel if the text or destination looks wrong.")
            QTimer.singleShot(650, self.arm)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(200)
        self.tick()

    def arm(self):
        if self.isVisible() and not self.mismatch and time.monotonic() < self.until:
            self.insert.setEnabled(True)

    def tick(self):
        remaining = self.until - time.monotonic()
        if remaining <= 0:
            self.reject()
        else:
            self.clock.setText(f"Closes in {int(remaining)+1}s")

    def approve_once(self):
        if self.insert.isEnabled() and not self.mismatch and time.monotonic() < self.until:
            self.approved = True
            self.accept()


def main():
    try:
        payload = sys.stdin.buffer.read(4097)
        if len(payload) > 4096:
            return 1
        data = json.loads(payload)
        validate(data)
        app = QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet(STYLE)
        dialog = Review(data)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        if dialog.exec_() == QDialog.Accepted and dialog.approved:
            return 42
        return 0
    except (ValueError, KeyError, TypeError, OSError):
        return 1


if __name__ == "__main__":
    sys.exit(main())
