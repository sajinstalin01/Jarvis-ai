"""Exercise gallery selection and live widget reparenting in an isolated Qt process."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ThemeCollectionTests(unittest.TestCase):
    def test_switch_themes_with_an_active_draft(self):
        result = subprocess.run(
            [sys.executable, "-X", "faulthandler", str(Path(__file__).resolve()), "--gallery"],
            cwd=ROOT, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            capture_output=True, text=True, timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def exercise_gallery():
    from contextlib import ExitStack
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    sys.path.insert(0, str(ROOT))
    from PyQt6.QtWidgets import QApplication, QToolButton
    from PyQt6.QtTest import QTest
    import ui
    from hud_preferences import HudPreferences
    from hud_themes import THEMES
    from memory import config_manager

    app = QApplication([])
    ui.apply_realistic_theme(ui, app)
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        stack.enter_context(patch.object(config_manager, "FILE", root / "prefs.json"))
        stack.enter_context(patch.object(ui, "API_FILE", root / "identity.json"))
        stack.enter_context(patch("hud_services.get_api_keys", return_value=[]))
        stack.enter_context(patch("command_dashboard.CommandDashboard.scan_dock"))
        handle = ui.JarvisUI("")
        window = handle._win
        deck = window._dashboard
        window.resize(1600, 900)
        chat = window.chat_workspace
        chat.stream("reply", chat.current, "A live draft", True)
        try:
            for key, theme in THEMES.items():
                deck.open_theme_gallery()
                cards = deck._theme_gallery.findChildren(QToolButton)
                card = next(card for card in cards if card.text() == theme.name)
                assert not card.icon().isNull()
                card.click()
                QTest.qWait(35)
                assert deck._theme_gallery is None
                assert HudPreferences.load().theme == key
                spec = theme.layout
                assert deck._home_layout.itemAtPosition(0, spec.reactor_column).widget() is deck._center_column
                rail_position = (0, 1) if spec.navigation == "right" else (0, 0)
                assert deck._body.itemAtPosition(*rail_position).widget() is deck._rail
                stack_position = {"top": (1, 0), "right": (0, 0), "left": (0, 1)}[spec.navigation]
                assert deck._body.itemAtPosition(*stack_position).widget() is deck._stack
                assert deck._root.indexOf(deck._dock) == (1 if spec.dock_on_top else deck._root.count() - 1)
                for layout, roles in ((deck._left_panels, spec.left), (deck._right_panels, spec.right)):
                    assert [layout.itemAt(i).widget() for i in range(layout.count())] == [
                        deck._home_panels[role] for role in roles
                    ]
                if theme.artwork:
                    assert not deck._backdrop.isNull(), theme.artwork
                assert window.hud._core_shape == theme.core
                assert not window.grab().isNull()
                deck.go("chat")
                assert deck._dock_row.indexOf(deck._dock_apps) >= 0
                assert "A live draft" in chat.transcript.toPlainText()
                deck.go("home")
                if "shortcuts" in spec.right:
                    assert deck._shortcut_box.indexOf(deck._dock_apps) >= 0
                assert window.chat_workspace is chat
        finally:
            deck._clock.stop()
            window.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--gallery"]:
        exercise_gallery()
    else:
        unittest.main()
