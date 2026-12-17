"""The command-line control side: save settings to the config file, and
start/stop the systemd user service."""

import json
import re
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from . import config, state
from .cycle import Phase
from .daemon import SAVE_EVERY
from .overlay_ui import clock

SERVICE = "gamedoro.service"


def format_value(value) -> str:
    """A Python value as TOML text."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(json.dumps(v) for v in value) + "]"
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def _set_line(text: str, key: str, value) -> str:
    """Set `key` in the TOML text, keeping its comment, or append it."""
    names = [key] + [old for old, new in config.ALIASES.items() if new == key]
    pattern = re.compile(
        rf"^(?:{'|'.join(map(re.escape, names))})[ \t]*=[ \t]*(?P<value>[^#\n]*?)"
        r"(?P<comment>[ \t]+#.*)?$", re.M)
    line = f"{key} = {format_value(value)}"
    match = pattern.search(text)
    if match:
        return text[:match.start()] + line + (match["comment"] or "") + text[match.end():]
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n"


def set_values(path: Path, updates: dict) -> config.Settings:
    """Save `updates` (setting name -> value) to the config file and return the
    resulting settings. Nothing is written if they, or the file, are invalid."""
    new = replace(config.resolve(path), **updates).validate()
    try:
        text = path.read_text()
    except FileNotFoundError:
        text = ""
    for key, value in updates.items():
        text = _set_line(text, key, value)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)
    return new


def service(action: str, run=subprocess.run) -> tuple[bool, str]:
    """`action` is "restart" (starts it if it isn't running) or "stop"."""
    try:
        result = run(["systemctl", "--user", action, SERVICE],
                     capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"couldn't run systemctl: {e}"
    if result.returncode == 0:
        return True, ""
    detail = (result.stderr or result.stdout or "").strip()
    hint = " Is the service installed? Run ./install.sh from the repo." \
        if "not found" in detail or "not be found" in detail else ""
    return False, f"systemctl {action} failed: {detail}{hint}"


def is_running(run=subprocess.run) -> bool:
    try:
        return run(["systemctl", "--user", "is-active", "--quiet", SERVICE],
                   timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def progress(settings: config.Settings, path: Path, running: bool,
             game_open: bool, restarted: bool = False,
             now: float | None = None) -> str:
    """Where the cycle stands, from the state the daemon saves.

    `restarted`: the service was just restarted and may not have saved yet, so
    read the file the way the daemon does on startup (limited to new settings).
    """
    now = time.time() if now is None else now
    try:
        data = json.loads(path.read_text())
        phase, left = Phase(data["phase"]), float(data["remaining"])
        age = max(0.0, now - float(data["saved_at"]))
        active_mode = data.get("mode", settings.mode)
    except (OSError, ValueError, KeyError, TypeError):
        return "no cycle saved yet"
    if active_mode not in ("game", "always"):
        active_mode = settings.mode
    if restarted:
        cycle = state.load(settings.play * 60, settings.block * 60, path, now=now,
                           launch_bonus_seconds=settings.launch_bonus * 60,
                           mode=settings.mode)
        phase, left, age = cycle.phase, cycle.remaining, 0.0
        active_mode = cycle.mode
    if phase is Phase.READY:
        return "break is over: press Enter on the overlay to play"
    if phase is Phase.BLOCKED:
        left -= age  # a block runs on the wall clock, daemon or not
        if left <= 0:
            return "break is over: you can play again"
        return f"on a break: {clock(left)} until you can play"
    if running and (game_open or active_mode == "always"):
        left -= min(age, SAVE_EVERY)  # play time used since the last save
        return f"playing: {clock(left)} until the next break"
    why = "gamedoro is stopped" if not running else "no game open"
    return f"paused ({why}): {clock(left)} of play until the next break"


def describe(settings: config.Settings, running: bool, now_line: str = "") -> str:
    """The service's status, where the cycle stands, then the settings."""
    on = lambda flag: "on" if flag else "off"
    rows = [("play", f"{settings.play:g} min"),
            ("block", f"{settings.block:g} min"),
            ("mode", settings.mode),
            ("launch bonus", f"{settings.launch_bonus:g} min"
             + ("" if settings.mode == "game" else " (game mode only)")),
            ("overlay", on(settings.overlay)),
            ("overlay opacity", f"{settings.overlay_opacity:g}"),
            ("freeze", on(settings.freeze)),
            ("sound", settings.sound or "off"),
            ("programs", ", ".join(settings.programs) or "-")]
    head = "gamedoro is running" if running else "gamedoro is stopped"
    top = [head] + ([f"  {now_line}", ""] if now_line else [])
    return "\n".join(top + [f"  {name:<15}{value}" for name, value in rows])
