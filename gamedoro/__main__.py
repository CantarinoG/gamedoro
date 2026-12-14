"""Play for X minutes, then your Steam games are frozen for Y minutes."""

import argparse
import sys
import time
from pathlib import Path

from . import config, ctl, games, state, sway
from .cycle import Cycle
from .daemon import Daemon
from .overlay import Overlay
from .overlay_ui import bindings_available


def build_overlay(enabled: bool, check=bindings_available):
    """The overlay manager, or None if disabled or its bindings are missing.

    Deliberately does NOT test for a live compositor: started as a service at
    login, the display may not exist yet, and giving up then would disable the
    overlay for good. The overlay process checks when it actually launches.
    """
    if not enabled:
        return None
    ok, reason = check()
    if not ok:
        print(f"gamedoro: warning: overlay unavailable ({reason}); blocks will "
              "end without waiting for Enter", file=sys.stderr)
        return None
    return Overlay()


def test_pause(settings, delay: float) -> None:
    """Rehearse the start of a block: focus check, key press, wait. Freezes nothing."""
    if not settings.pause_key:
        print("pause_key is empty in your settings, so nothing would be pressed.")
        return
    print(f"Switch to the game and click into it. In {delay:g}s I'll press "
          f"{settings.pause_key!r} if it has focus. (Nothing is frozen.)", flush=True)
    for left in range(int(delay), 0, -1):
        print(f"  {left}...", flush=True)
        time.sleep(1)
    daemon = Daemon(Cycle(60, 60), locate=sway.query_game_view,
                    pause_key=settings.pause_key, pause_wait=settings.pause_wait_seconds,
                    log=print)
    if daemon.pause_now():
        print("Done. Did the game show its pause menu? (Press Esc again to close it.)")


SETTING_FLAGS = ("play", "block", "mode", "launch_bonus", "overlay", "overlay_style", "freeze", "sound")


def run_daemon(config_path: Path) -> None:
    settings = config.resolve(config_path)
    overlay = build_overlay(settings.overlay)
    path = state.default_path()
    cycle = state.load(settings.play * 60, settings.block * 60, path,
                       launch_bonus_seconds=settings.launch_bonus * 60,
                       mode=settings.mode)
    Daemon(cycle, state_path=path, overlay=overlay, locate=sway.query_game_view,
           watcher=config.Watcher(config_path),
           launch_bonus_seconds=settings.launch_bonus * 60,
           pulse_every=settings.pulse_every_seconds,
           pulse_for=settings.pulse_for_seconds,
           pause_key=settings.pause_key,
           pause_wait=settings.pause_wait_seconds,
           freeze_games=settings.freeze,
           corner=settings.overlay_style == "corner", sound=settings.sound,
           programs=settings.programs, mode=settings.mode).run()


def status_report(config_path: Path, restarted: bool = False) -> str:
    settings = config.resolve(config_path)
    running = ctl.is_running()
    line = ctl.progress(settings, state.default_path(), running,
                        bool(games.find_game_pids(programs=settings.programs)),
                        restarted=restarted)
    return ctl.describe(settings, running, line)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="gamedoro", description=__doc__,
        epilog="Settings are saved to the config file and picked up by the running "
               "daemon from the next cycle; --start applies them right away.")
    ap.add_argument("--config", type=Path, default=config.default_path(), metavar="FILE",
                    help="settings file (default: %(default)s)")
    ap.add_argument("--play", type=float, metavar="MIN",
                    help="save: minutes of play allowed per cycle")
    ap.add_argument("--block", type=float, metavar="MIN",
                    help="save: minutes games stay blocked")
    ap.add_argument("--mode", choices=("game", "always"),
                    help="save: game = count only while a game runs; "
                         "always = count whenever the daemon runs")
    ap.add_argument("--launch-bonus", "--first-bonus", dest="launch_bonus", type=float,
                    metavar="MIN",
                    help="save: extra play minutes each time a game launches "
                         "(0 disables)")
    ap.add_argument("--overlay", action=argparse.BooleanOptionalAction,
                    help="save: show the countdown overlay and wait for Enter")
    ap.add_argument("--overlay-style", dest="overlay_style", choices=("full", "corner"),
                    help="save: full = cover the screen; corner = transparent, info in a "
                         "corner, nothing frozen (for games that can't pause)")
    ap.add_argument("--freeze", action=argparse.BooleanOptionalAction,
                    help="save: stop the game during a block (--no-freeze = overlay only)")
    ap.add_argument("--sound", metavar="FILE",
                    help='save: sound when a block ends ("default", a file, or "" for none)')
    control = ap.add_mutually_exclusive_group()
    control.add_argument("--start", action="store_true",
                         help="start the background service (restarts it if running)")
    control.add_argument("--stop", action="store_true",
                         help="stop the background service")
    ap.add_argument("--run", action="store_true",
                    help="run the daemon in the foreground (what the service does)")
    ap.add_argument("--test-pause", nargs="?", const=8.0, type=float, metavar="SECONDS",
                    help="try the pause-key step on your running game and exit, "
                         "freezing nothing: wait SECONDS (default 8) for you to "
                         "focus the game, then press the key")
    args = ap.parse_args(argv)

    updates = {name: getattr(args, name) for name in SETTING_FLAGS
               if getattr(args, name) is not None}
    acting = bool(updates or args.start or args.stop)
    if (args.run or args.test_pause is not None) and (acting or (args.run and args.test_pause is not None)):
        ap.error("--run and --test-pause can't be combined with other options")
    if not (acting or args.run or args.test_pause is not None):
        try:
            print(status_report(args.config), end="\n\n")
        except config.ConfigError as e:
            print(f"gamedoro: {e}\n", file=sys.stderr)
        ap.print_help()
        return 0

    try:
        if args.run:
            run_daemon(args.config)
            return 0
        if args.test_pause is not None:
            test_pause(config.resolve(args.config), args.test_pause)
            return 0
        if updates:
            after = ctl.set_values(args.config, updates)
            print(f"Saved to {args.config}.")
            if not (args.start or args.stop):
                print("The running daemon applies it from the next cycle "
                      "(`gamedoro --start` applies it now).")
    except config.ConfigError as e:
        ap.error(str(e))

    if args.start or args.stop:
        ok, message = ctl.service("restart" if args.start else "stop")
        if not ok:
            print(f"gamedoro: {message}", file=sys.stderr)
            return 1
    print(status_report(args.config, restarted=args.start))
    return 0


if __name__ == "__main__":
    sys.exit(main())
