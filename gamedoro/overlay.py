"""Manage the overlay process (overlay_ui.py) shown while games are frozen."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .env import session_env

UI_SCRIPT = Path(__file__).with_name("overlay_ui.py")
# An overlay that dies this soon after launch never really appeared (e.g. no
# Wayland display). After MAX_QUICK_DEATHS in a row we pause for COOL_OFF
# seconds, then try again: a hiccup must not switch the overlay off for good.
QUICK_DEATH = 3.0
MAX_QUICK_DEATHS = 3
COOL_OFF = 30.0


def log(message: str) -> None:
    print(f"gamedoro: {message}", file=sys.stderr, flush=True)


def default_confirm_file() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return Path(base) / "gamedoro" / "confirmed"


class Overlay:
    def __init__(self, confirm_file: Path | None = None,
                 spawn=subprocess.Popen, clock=time.time,
                 retry_after: float = 2.0):
        self.confirm_file = confirm_file or default_confirm_file()
        self._spawn, self._clock, self._retry_after = spawn, clock, retry_after
        self._proc = None
        self._last_spawn = float("-inf")
        self._quick_deaths = 0
        self._cool_until = float("-inf")
        self._areas = None  # areas the running overlay was started for
        self._opacity = None  # opacity it was started with
        # Turns False if the overlay can't be launched at all.
        self.available = True

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def show(self, until: float, areas=None, opacity: float = 0.96) -> None:
        """Make sure the overlay is up, counting down to `until` (epoch).

        `areas` is a set of (x, y, w, h) screens to cover; None means all of
        them. If it differs from what is currently showing, the overlay is
        restarted on the new screens right away.

        If the user closes it, it is brought back (at most every retry_after
        seconds, so a broken overlay can't cause a spawn storm).
        """
        now = self._clock()
        self._account_for_exit(now)
        areas = None if areas is None else frozenset(areas)
        if self.running and (areas != self._areas or opacity != self._opacity):
            self.hide()
            self._last_spawn = float("-inf")  # deliberate restart, not a failure
        if (not self.available or self.running or now < self._cool_until
                or now - self._last_spawn < self._retry_after):
            return
        self._last_spawn = now
        self._areas = areas
        self._opacity = opacity
        self.confirm_file.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(UI_SCRIPT),
               "--until", str(until), "--confirm-file", str(self.confirm_file),
               "--opacity", str(opacity)]
        for x, y, w, h in sorted(areas or ()):
            cmd += ["--area", f"{x},{y},{w},{h}"]
        try:
            self._proc = self._spawn(cmd, stdin=subprocess.DEVNULL, env=session_env())
            log(f"overlay started (until {until:.0f}, areas {sorted(areas or [])})")
        except OSError as error:
            log(f"overlay can't be launched: {error}")
            self.available = False

    def _account_for_exit(self, now: float) -> None:
        """Notice an overlay that exited on its own, and count instant failures."""
        if self._proc is None or self.running:
            return
        self._proc = None
        if now - self._last_spawn < QUICK_DEATH:
            self._quick_deaths += 1
            log(f"overlay died right after starting ({self._quick_deaths}/{MAX_QUICK_DEATHS})")
            if self._quick_deaths >= MAX_QUICK_DEATHS:
                log(f"overlay keeps dying, pausing {COOL_OFF:g}s before trying again")
                self._quick_deaths = 0
                self._cool_until = now + COOL_OFF
        else:
            self._quick_deaths = 0

    def hide(self) -> None:
        if self.running:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
        self._proc = None

    def confirmed(self) -> bool:
        """True once, if the user pressed Enter at the prompt."""
        try:
            self.confirm_file.unlink()
        except FileNotFoundError:
            return False
        return True
