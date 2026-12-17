# SPDX-License-Identifier: GPL-3.0-only
"""Grab Ctrl+Space on X11 only. Do not select ordinary keyboard events."""

import os
from PyQt5.QtCore import QSocketNotifier, QTimer


class Shortcut:
    def __init__(self, down, up):
        if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
            raise RuntimeError("Wayland")
        from Xlib import X, XK, display

        self.d = display.Display()
        self.root = self.d.screen().root
        self.code = self.d.keysym_to_keycode(XK.string_to_keysym("space"))
        self.masks = [X.ControlMask | m for m in (0, X.LockMask, X.Mod2Mask, X.Mod2Mask | X.LockMask)]
        errors = []
        for mask in self.masks:
            self.root.grab_key(
                self.code, mask, False, X.GrabModeAsync, X.GrabModeAsync, onerror=lambda *a: errors.append(a) or 1
            )
        self.d.sync()
        if errors:
            self.d.close()
            raise RuntimeError("Shortcut in use")
        self.active = False
        self.release = QTimer()
        self.release.setSingleShot(True)

        def finish():
            self.active = False
            up()

        def read(*_):
            while self.d.pending_events():
                e = self.d.next_event()
                if getattr(e, "detail", None) != self.code:
                    continue
                if e.type == X.KeyPress:
                    self.release.stop()
                    if not self.active:
                        self.active = True
                        down()
                elif e.type == X.KeyRelease:
                    self.release.start(45)  # ignore X11 auto-repeat release/press pairs

        self.release.timeout.connect(finish)
        self.socket = QSocketNotifier(self.d.fileno(), QSocketNotifier.Read)
        self.socket.activated.connect(read)

    def close(self):
        self.release.stop()
        self.socket.setEnabled(False)
        self.d.close()
