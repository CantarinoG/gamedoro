"""Play/block cycle state machine. Pure logic: no I/O, time is injected."""

from dataclasses import dataclass
from enum import Enum

# A tick longer than this (e.g. after suspend) is clamped so sleeping the
# laptop doesn't burn the play budget.
MAX_TICK = 5.0


class Phase(Enum):
    PLAYING = "playing"
    BLOCKED = "blocked"
    # Block time is over; games stay frozen until resume() is called.
    READY = "ready"


@dataclass
class Cycle:
    play_seconds: float
    block_seconds: float
    phase: Phase = Phase.PLAYING
    # Remaining play budget while PLAYING, remaining block time while BLOCKED
    # (0 while READY).
    remaining: float = 0.0
    # "game" spends the budget only while a configured game is running;
    # "always" spends it whenever the daemon is running.
    mode: str = "game"

    def __post_init__(self):
        if self.remaining == 0.0:
            self.remaining = self.play_seconds

    def tick(self, dt: float, game_running: bool) -> Phase | None:
        """Advance by dt seconds. Returns the new phase if it changed.

        In "game" mode, play time only advances while `game_running`; in
        "always" mode it advances on every tick.
        """
        dt = min(max(dt, 0.0), MAX_TICK)
        if self.phase is Phase.PLAYING:
            if self.mode == "game" and not game_running:
                return None  # budget only drains while a game is running
            self.remaining -= dt
            if self.remaining <= 0:
                self.phase = Phase.BLOCKED
                self.remaining = self.block_seconds
                return self.phase
        elif self.phase is Phase.BLOCKED:
            self.remaining -= dt
            if self.remaining <= 0:
                self.phase = Phase.READY
                self.remaining = 0.0
                return self.phase
        return None  # READY just waits for resume()

    def launch_bonus(self, seconds: float) -> float:
        """Top up the play budget by `seconds` because a game just launched
        (loading screens aren't play time). Capped at play_seconds + seconds,
        so repeated launches can't stack up more than one bonus. Only applies
        while PLAYING. Returns the seconds actually added."""
        if self.phase is not Phase.PLAYING:
            return 0.0
        topped_up = min(self.remaining + seconds, self.play_seconds + seconds)
        added = max(0.0, topped_up - self.remaining)
        self.remaining += added
        return added

    def resume(self, mode: str | None = None) -> bool:
        """Leave READY and start a fresh play budget. False if not READY.

        The optional mode takes effect with the new play cycle.
        """
        if self.phase is not Phase.READY:
            return False
        if mode is not None:
            self.mode = mode
        self.phase = Phase.PLAYING
        self.remaining = self.play_seconds
        return True
