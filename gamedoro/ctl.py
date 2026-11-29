"""The command-line control side: save settings to the config file, and
start/stop the systemd user service."""

import json
import re
import subprocess
from dataclasses import replace
from pathlib import Path

from . import config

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


def describe(settings: config.Settings, running: bool) -> str:
    """The current settings, one per line, under the service's status."""
    on = lambda flag: "on" if flag else "off"
    rows = [("play", f"{settings.play:g} min"),
            ("block", f"{settings.block:g} min"),
            ("launch bonus", f"{settings.launch_bonus:g} min"),
            ("overlay", on(settings.overlay)),
            ("freeze", on(settings.freeze)),
            ("sound", settings.sound or "off"),
            ("programs", ", ".join(settings.programs) or "-")]
    head = "gamedoro is running" if running else "gamedoro is stopped"
    return "\n".join([head] + [f"  {name:<13}{value}" for name, value in rows])
