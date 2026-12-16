"""Ties the cycle to the real world: detect games, freeze them, notify."""

import signal
import subprocess
import sys
import time
from pathlib import Path

from . import freezer, games, keys, state
from . import sound as sounds
from .cycle import Cycle, Phase
from .env import session_env

# SIGHUP matters: closing the terminal the daemon runs in sends it, and dying
# without thawing would leave the game frozen.
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
WARN_AT = 60.0  # seconds of play left when the warning goes out
SAVE_EVERY = 10.0  # seconds between state saves
CONFIG_EVERY = 5.0  # seconds between config file checks
# The overlay's clock runs a little past the daemon's, so that when it reads
# 00:00 the daemon is already waiting for Enter.
OVERLAY_MARGIN = 1.5
# While blocked we poll faster so the overlay follows workspace switches.
FAST_INTERVAL = 0.5
# A game's window can take a while to appear. Until it does we freeze nothing
# (so helpers aren't stopped needlessly); after this long we give up waiting
# and freeze the whole process tree instead.
WINDOW_GRACE = 15.0


_pending: list = []  # notify-send processes we haven't reaped yet


def notify(title: str, body: str = "") -> None:
    """Fire and forget. notify-send can hang for seconds when the notification
    daemon misbehaves, and nothing here may wait on that."""
    for proc in _pending[:]:
        if proc.poll() is not None:
            _pending.remove(proc)
    try:
        _pending.append(subprocess.Popen(
            ["notify-send", "-a", "gamedoro", title, body],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL))
    except OSError:
        pass  # notifications are best-effort


def log(message: str) -> None:
    """To stderr, which systemd sends to the journal (journalctl --user -u gamedoro)."""
    print(f"gamedoro: {message}", file=sys.stderr, flush=True)


class Daemon:
    def __init__(self, cycle: Cycle, find=games.find_game_pids,
                 freeze=freezer.freeze, thaw=freezer.thaw, notify=notify,
                 state_path: Path | None = None, overlay=None,
                 clock=time.time, locate=None, watcher=None,
                 launch_bonus_seconds: float = 0.0,
                 pulse_every: float = 0.0, pulse_for: float = 0.0,
                 sleep=time.sleep, pause_key: str = "", pause_wait: float = 0.0,
                 press=None, log=log, freeze_games: bool = True,
                 sound: str = "", chime=sounds.play, programs=(),
                 mode: str | None = None, corner: bool = False):
        """`overlay` is optional; without one, blocks end by themselves.

        `locate(pids, app_ids)` returns a sway.GameView (the screens currently
        showing the game, empty if it's not on screen), or None if that can't be
        known, in which case the overlay covers every screen.

        `watcher` (a config.Watcher) is polled to pick up edited settings.

        Each time a game launches (none was running before), the play budget is
        topped up by `launch_bonus_seconds`, since loading isn't play time. A
        game that is already running when the daemon starts doesn't count.

        While frozen, the game is thawed for `pulse_for` seconds every
        `pulse_every` seconds (0 = never). A game that is stopped for minutes
        sees its clock jump in one frame and can come back stuck; pulsing keeps
        every stall short.

        Just before freezing, if the game window has the keyboard focus,
        `pause_key` is pressed in it (the game's own pause) and we wait
        `pause_wait` seconds, so the game isn't mid-action when it stops.

        With `freeze_games` False nothing is ever stopped: a block is just the
        overlay (and the pause key, if set), and the game runs on underneath.

        When a block ends and the overlay waits for Enter, `chime(sound)` is
        called once so you notice even with your back to the screen.

        Besides Steam games, any process whose executable is named in
        `programs` (e.g. "pcsx2-qt") counts as a game.

        With `corner` True the overlay is see-through with the message and
        timer in a screen corner; nothing is frozen and no pause key is sent
        (for games that can't pause), but Enter is still awaited.

        `mode` selects the timing behavior for the next play cycle: "game"
        waits for a configured game to run; "always" counts whenever the
        daemon runs.
        """
        self.cycle = cycle
        # Keep the active cycle's mode across config edits; changes are used
        # when resume() starts the next play cycle.
        self.next_mode = cycle.mode if mode is None else mode
        self.state_path = state_path
        self._find, self._freeze, self._thaw, self._notify = find, freeze, thaw, notify
        self._overlay, self._clock, self._locate = overlay, clock, locate
        self._watcher = watcher
        self.launch_bonus_seconds = launch_bonus_seconds
        self.pulse_every, self.pulse_for, self._sleep = pulse_every, pulse_for, sleep
        self._since_pulse = 0.0
        self.pause_key, self.pause_wait = pause_key, pause_wait
        self._press = press or self._press_key
        self._log = log
        self.freeze_games = freeze_games
        # Corner style: transparent overlay, info in a corner, for games that
        # can't be paused. Nothing is frozen or key-pressed.
        self.corner = corner
        self.sound, self._chime = sound, chime
        self.programs = tuple(programs)
        self._had_game: bool | None = None  # None until the first look
        self._windowless = 0.0   # seconds a game has had no window yet
        self._fell_back = False  # froze the whole tree while waiting for a window
        self._frozen: set[int] = set()
        self._warned = False
        self._warned_overlay = False
        self._app_ids: set[str] = set()

    def step(self, dt: float) -> None:
        groups = self._find(programs=self.programs)
        pids = {pid for group in groups.values() for pid in group}
        self._app_ids = set(groups)
        launched = self._had_game is False and bool(pids)
        self._had_game = bool(pids)
        if launched and self.launch_bonus_seconds and self.cycle.mode == "game":
            self.cycle.launch_bonus(self.launch_bonus_seconds)
        changed = self.cycle.tick(dt, game_running=bool(pids))

        if changed is Phase.BLOCKED:
            self._warned = False
            self._log(f"block started ({self.cycle.block_seconds / 60:g} min), "
                      f"game pids {sorted(pids)}, "
                      f"{'freezing' if self.freeze_games else 'overlay only, not freezing'}")
            self._pause_game(pids)
            minutes = f"{self.cycle.block_seconds / 60:g} min"
            body = (f"Games frozen for {minutes}."
                    if self.freeze_games and pids and not self.corner
                    else f"Take a {minutes} break.")
            self._notify("Time's up!", body)
        elif changed is Phase.READY and self._ui_wanted(pids):
            self._notify("Block over", "Press Enter on the overlay to resume.")
            self._chime(self.sound)

        if (self._overlay is not None and not self._overlay.available
                and not self._warned_overlay):
            self._warned_overlay = True
            self._notify("Overlay unavailable", "Blocks will end without waiting for Enter.")

        if self.cycle.phase is Phase.READY:
            self._step_ready(pids, dt)
        elif self.cycle.phase is Phase.BLOCKED:
            self._step_blocked(pids, dt)
        elif (not self._warned and (pids or self.cycle.mode == "always")
              and self.cycle.remaining <= WARN_AT < self.cycle.play_seconds):
            self._warned = True
            self._notify("1 minute of play left", "Save your game.")

    def _ui_wanted(self, pids) -> bool:
        """Show it when a game is running, or always mode has an active block."""
        return (self._overlay is not None and self._overlay.available
                and (bool(pids) or self.cycle.mode == "always"))

    def _view(self, pids):
        """What sway says about the game, or None if we can't ask."""
        return self._locate(pids, self._app_ids) if self._locate else None

    def _targets(self, pids, view, dt: float) -> set[int]:
        """The processes to freeze.

        Just the one(s) owning the game's window, not the whole process tree:
        a Proton game's tree includes helpers like Social Club's embedded
        Chromium, whose watchdogs and network sessions don't survive a long
        stall, leaving the game hung on resume. Without sway we can't tell, so
        we freeze everything.
        """
        if view is None or not pids:
            self._windowless = 0.0
            return set(pids)
        if view.window_pids:
            self._windowless = 0.0
            return set(view.window_pids)
        self._windowless += dt
        if self._windowless > WINDOW_GRACE:
            self._fell_back = True
            return set(pids)
        return set()  # window not up yet; try again next tick

    def _hold(self, targets: set[int]) -> None:
        if not self.freeze_games or self.corner:
            return
        # Re-freeze every tick so games launched mid-block get caught too.
        if self._fell_back and targets and targets < self._frozen:
            # The window appeared after we froze everything: let the helpers go.
            self._thaw(self._frozen - targets)
            self._frozen &= targets
            self._fell_back = False
        self._freeze(targets)
        self._frozen |= targets

    @staticmethod
    def _press_key(keysym: str) -> bool:
        return keys.press_key(keysym, display=session_env().get("DISPLAY"))

    def _pause_game(self, pids) -> None:
        """Use the game's own pause before freezing it.

        Only when its window has the keyboard focus: the key goes to whatever is
        focused, so if you've switched away it must not be sent (and a game that
        lost focus has usually paused itself anyway). Pause keys toggle, so a
        game that is already paused would be resumed; that's the price of not
        knowing the game's state.
        """
        if not self.pause_key or not pids or self.corner:
            return
        view = self._view(pids)
        if view is None:
            self._log("pause: sway can't be queried, not pressing a key")
        elif not view.focused:
            self._log("pause: game window isn't focused, not pressing a key")
        elif not self._press(self.pause_key):
            self._log(f"pause: couldn't send {self.pause_key!r} (no X display or XTEST?)")
        else:
            self._log(f"pause: pressed {self.pause_key!r} in the focused game, "
                      f"waiting {self.pause_wait:g}s before freezing")
            self._sleep(self.pause_wait)

    def pause_now(self) -> bool:
        """Do just the pause step for whatever game is running, without freezing
        anything. For `gamedoro --test-pause`. Returns whether a game was found."""
        groups = self._find(programs=self.programs)
        pids = {pid for group in groups.values() for pid in group}
        self._app_ids = set(groups)
        if not pids:
            self._log("pause: no game is running")
            return False
        self._pause_game(pids)
        return True

    def _maybe_pulse(self, dt: float) -> None:
        """Briefly let the frozen game run, so no single stall gets long."""
        if not self.pulse_every or not self._frozen:
            self._since_pulse = 0.0
            return
        self._since_pulse += dt
        if self._since_pulse < self.pulse_every:
            return
        self._since_pulse = 0.0
        self._thaw(self._frozen)
        self._sleep(self.pulse_for)
        self._freeze(self._frozen)

    def _step_blocked(self, pids, dt: float) -> None:
        view = self._view(pids)
        self._hold(self._targets(pids, view, dt))
        self._maybe_pulse(dt)
        if self._overlay is None:
            return
        if pids or self.cycle.mode == "always":
            until = self._clock() + self.cycle.remaining + OVERLAY_MARGIN
            # In always mode the block is independent of the game's workspace,
            # so cover every screen even when a game exists but is elsewhere.
            self._show_overlay(view if self.cycle.mode == "game" else None, until)
            self._overlay.confirmed()  # Enter pressed early doesn't count
        else:
            self._overlay.hide()  # game quit: don't blank the desktop for nothing

    def _step_ready(self, pids, dt: float) -> None:
        if self._ui_wanted(pids):
            view = self._view(pids) if pids else None
            self._hold(self._targets(pids, view, dt))
            self._maybe_pulse(dt)
            if self.cycle.mode == "always":
                view = None  # keep the overlay up regardless of game visibility
            self._show_overlay(view, self._clock())
            if not self._overlay.confirmed() and self._overlay.available:
                return  # keep waiting for Enter
        self.resume()  # confirmed, or there is nothing (or no way) to wait on

    def _show_overlay(self, view, until: float) -> None:
        """Cover the screen(s) showing the game; nothing if you're elsewhere."""
        areas = None if view is None else view.areas
        if areas is not None and not areas:
            self._overlay.hide()  # game isn't on screen: leave the user alone
        else:
            self._overlay.show(until, areas, self.corner)

    def interval(self, slow: float = 1.0) -> float:
        """Seconds to sleep between steps."""
        waiting = self.cycle.phase is not Phase.PLAYING and self._overlay is not None
        return FAST_INTERVAL if waiting else slow

    def reload_config(self) -> None:
        """Apply edited settings. They take effect from the next cycle: a block
        or play budget already running keeps the length it started with, so
        editing the file can't shorten a block you're in."""
        if self._watcher is None:
            return
        new, error = self._watcher.poll()
        if error:
            self._notify("gamedoro: bad config", f"{error}\nKeeping the old settings.")
        elif new is not None:
            self.cycle.play_seconds = new.play * 60
            self.cycle.block_seconds = new.block * 60
            self.launch_bonus_seconds = new.launch_bonus * 60
            self.pulse_every, self.pulse_for = new.pulse_every_seconds, new.pulse_for_seconds
            self.pause_key, self.pause_wait = new.pause_key, new.pause_wait_seconds
            self.sound = new.sound
            self.programs = new.programs
            self.next_mode = new.mode
            self.cycle.mode = new.mode  # unlike lengths, a mode switch is immediate
            self.freeze_games = new.freeze
            self.corner = new.overlay_style == "corner"
            if not new.freeze:
                self._thaw(self._frozen)  # turned off mid-block: let go of the game
                self._frozen.clear()
            self._notify("gamedoro: settings reloaded",
                         f"play {new.play:g} min, block {new.block:g} min "
                         "(from the next cycle)")

    def resume(self) -> None:
        """End a finished block: thaw the games and start a new play cycle."""
        if self.cycle.resume(mode=self.next_mode):
            self._log("resumed: games thawed, new play cycle")
            self.release()
            self._notify("Block over", "Games resumed. Have fun!")

    def release(self) -> None:
        """Thaw everything we froze and drop the overlay. Runs on every exit path."""
        if self._overlay is not None:
            self._overlay.hide()
        self._thaw(self._frozen)
        self._frozen.clear()
        self._since_pulse = 0.0

    def save(self) -> None:
        if self.state_path is not None:
            try:
                state.save(self.cycle, self.state_path)
            except OSError:
                pass  # losing a save is better than crashing mid-block

    def run(self) -> None:
        def stop(*_):
            raise SystemExit(0)
        for sig in STOP_SIGNALS:
            signal.signal(sig, stop)
        if self.cycle.phase is Phase.PLAYING:
            # A previous run may have died (SIGKILL) mid-block, leaving games frozen.
            self._thaw({pid for g in self._find(programs=self.programs).values() for pid in g})
        last = last_save = last_config = time.monotonic()
        try:
            while True:
                time.sleep(self.interval())
                now = time.monotonic()
                phase_before = self.cycle.phase
                self.step(now - last)
                last = now
                if self.cycle.phase is not phase_before or now - last_save >= SAVE_EVERY:
                    self.save()
                    last_save = now
                if now - last_config >= CONFIG_EVERY:
                    self.reload_config()
                    last_config = now
        finally:
            self.release()
            self.save()
