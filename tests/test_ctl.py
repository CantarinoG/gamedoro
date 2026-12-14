import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from gamedoro import config, ctl


class SetValuesTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "gamedoro" / "config.toml"

    def write(self, text):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text)

    def test_replaces_a_value_and_keeps_comments_and_other_lines(self):
        self.write("# my notes\nplay = 10  # minutes\n\n# block\nblock = 5\n")
        new = ctl.set_values(self.path, {"play": 30.0})
        self.assertEqual(new.play, 30)
        self.assertEqual(self.path.read_text(),
                         "# my notes\nplay = 30  # minutes\n\n# block\nblock = 5\n")

    def test_appends_a_missing_value(self):
        self.write("play = 10")
        ctl.set_values(self.path, {"block": 7.5, "freeze": False, "mode": "always"})
        self.assertEqual(self.path.read_text(),
                         'play = 10\nblock = 7.5\nfreeze = false\nmode = "always"\n')

    def test_creates_the_file_if_missing(self):
        ctl.set_values(self.path, {"play": 20.0})
        self.assertEqual(self.path.read_text(), "play = 20\n")

    def test_old_name_is_rewritten_to_the_new_one(self):
        self.write("first_bonus = 3\n")
        ctl.set_values(self.path, {"launch_bonus": 5.0})
        self.assertEqual(self.path.read_text(), "launch_bonus = 5\n")
        self.assertEqual(config.resolve(self.path).launch_bonus, 5)

    def test_does_not_touch_a_longer_key_with_the_same_prefix(self):
        self.write("pause_key = \"Escape\"\npause_wait_seconds = 4\n")
        ctl.set_values(self.path, {"sound": "x.wav"})
        self.assertEqual(self.path.read_text(),
                         "pause_key = \"Escape\"\npause_wait_seconds = 4\nsound = \"x.wav\"\n")

    def test_invalid_value_writes_nothing(self):
        self.write("play = 10\n")
        with self.assertRaises(config.ConfigError):
            ctl.set_values(self.path, {"play": 0.0})
        self.assertEqual(self.path.read_text(), "play = 10\n")

    def test_broken_file_is_not_overwritten(self):
        self.write("play = = 10\n")
        with self.assertRaises(config.ConfigError):
            ctl.set_values(self.path, {"play": 20.0})
        self.assertEqual(self.path.read_text(), "play = = 10\n")


class ServiceTest(unittest.TestCase):
    def run_with(self, code, stderr=""):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, code, "", stderr)
        return calls, ctl.service("restart", run=run)

    def test_runs_systemctl_for_the_user_service(self):
        calls, result = self.run_with(0)
        self.assertEqual(calls, [["systemctl", "--user", "restart", "gamedoro.service"]])
        self.assertEqual(result, (True, ""))

    def test_failure_is_reported_with_a_hint_when_not_installed(self):
        _, (ok, message) = self.run_with(5, "Unit gamedoro.service not found.")
        self.assertFalse(ok)
        self.assertIn("install.sh", message)

    def test_missing_systemctl_is_a_failure_not_a_crash(self):
        def run(*a, **kw):
            raise FileNotFoundError("systemctl")
        ok, message = ctl.service("stop", run=run)
        self.assertFalse(ok)


class DescribeTest(unittest.TestCase):
    def test_lists_every_setting_under_the_service_status(self):
        text = ctl.describe(config.Settings(play=10, block=5, launch_bonus=0,
                                            freeze=False, programs=("pcsx2-qt",)), True)
        lines = text.splitlines()
        self.assertEqual(lines[0], "gamedoro is running")
        self.assertIn("play", lines[1])
        self.assertTrue(lines[1].endswith("10 min"))
        self.assertIn("freeze         off", text)
        self.assertIn("programs       pcsx2-qt", text)
        self.assertIn("mode           game", text)

    def test_says_when_stopped_and_when_sound_is_off(self):
        text = ctl.describe(config.Settings(sound=""), False)
        self.assertEqual(text.splitlines()[0], "gamedoro is stopped")
        self.assertIn("sound          off", text)

    def test_is_running_follows_systemctl(self):
        ok = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0)
        no = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 3)
        self.assertTrue(ctl.is_running(run=ok))
        self.assertFalse(ctl.is_running(run=no))


class ProgressTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "state.json"
        self.settings = config.Settings(play=10, block=5, launch_bonus=0)

    def line(self, phase, remaining, age=0, running=True, game=True, **kw):
        self.path.write_text(json.dumps(
            {"phase": phase, "remaining": remaining, "saved_at": 1000 - age}))
        return ctl.progress(self.settings, self.path, running, game, now=1000, **kw)

    def test_playing_counts_down_to_the_break(self):
        self.assertEqual(self.line("playing", 125, age=5),
                         "playing: 02:00 until the next break")

    def test_playing_never_subtracts_more_than_one_save_interval(self):
        self.assertIn("01:50", self.line("playing", 120, age=500))

    def test_play_is_paused_without_a_game_or_daemon(self):
        self.assertEqual(self.line("playing", 120, age=500, game=False),
                         "paused (no game open): 02:00 of play until the next break")
        self.assertIn("gamedoro is stopped", self.line("playing", 120, running=False))

    def test_always_mode_counts_down_without_a_game(self):
        self.settings = config.Settings(play=10, block=5, launch_bonus=0, mode="always")
        self.assertEqual(self.line("playing", 120, age=5, game=False),
                         "playing: 01:55 until the next break")

    def test_break_runs_on_the_wall_clock(self):
        self.assertEqual(self.line("blocked", 200, age=20, running=False),
                         "on a break: 03:00 until you can play")
        self.assertIn("you can play again", self.line("blocked", 200, age=300))

    def test_ready_asks_for_enter(self):
        self.assertIn("press Enter", self.line("ready", 0))

    def test_after_a_restart_the_new_limits_apply(self):
        self.assertIn("10:00", self.line("playing", 1500, restarted=True))

    def test_missing_or_broken_state(self):
        self.assertEqual(ctl.progress(self.settings, self.path, True, True),
                         "no cycle saved yet")


if __name__ == "__main__":
    unittest.main()
