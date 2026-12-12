import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "controller"))
import settings_ui


class SettingsUiTests(unittest.TestCase):
    def test_running_popup_models_on_every_ready_screen(self):
        state = {"lifecycle": {"owner": "mine", "ready": True},
                 "surfaces": [{"settingControls": [1]}, {"settingControls": [1]}]}
        def result():
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, json.dumps(state))):
                return settings_ui.ui_state("mine")

        self.assertEqual(result(), "stale")  # Fully cached service.
        state["settingsUi"] = [settings_ui.EXPECTED_CHOICES, {
            "floatingPreviewInteraction": settings_ui.EXPECTED_CHOICES["floatingPreviewInteraction"]}]
        self.assertEqual(result(), "stale")  # Fresh service, cached surface on one screen.
        state["settingsUi"][1] = settings_ui.EXPECTED_CHOICES
        self.assertEqual(result(), "current")
        for surface in state["surfaces"]:
            surface["settingControls"] = []
        self.assertEqual(result(), "current")
        for key, value in (("ready", False), ("owner", "replacement")):
            with patch.dict(state["lifecycle"], {key: value}):
                self.assertEqual(result(), "waiting")
        state["surfaces"] = []
        self.assertEqual(result(), "waiting")

    def test_only_confirmed_stale_generation_can_reload(self):
        for states, answer, notify, reload in [
                (["stale", "waiting", "current"], "", False, False),
                (["waiting", "stale", "stale", "stale"], "reload", True, True),
                (["stale", "stale", "current"], "reload", True, False),
                (["stale", "stale", "waiting"], "reload", True, False),
                (["stale", "stale"], "later", True, False),
                (["stale", "stale"], "", True, False),
                (["waiting"] * 20, "", False, False)]:
            with self.subTest(states=states, answer=answer), \
                    patch.object(settings_ui, "ui_state", side_effect=states), \
                    patch.object(settings_ui.time, "sleep"), \
                    patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, answer)) as prompt, \
                    patch.object(subprocess, "Popen") as restart:
                settings_ui.check_on_start("mine")
                self.assertEqual(prompt.called, notify)
                self.assertEqual(restart.called, reload)
                if reload:
                    self.assertEqual(restart.call_args.args[0], ["omarchy", "restart", "shell"])
