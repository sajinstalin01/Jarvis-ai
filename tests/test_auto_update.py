from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from auto_update import _check_clean_tree


class UpdateTests(TestCase):
    @staticmethod
    def _git(fail_signature=False):
        calls = []
        def git(_exe, *args):
            calls.append(args)
            if args[:2] == ("remote", "get-url"):
                return SimpleNamespace(returncode=0, stdout="https://github.com/sajinstalin01/Jarvis-ai.git\n", stderr="")
            if args[0] == "rev-parse":
                found = "a" * 40 if args[1] == "HEAD" and not any(call[0] == "merge" for call in calls) else "b" * 40
                return SimpleNamespace(returncode=0, stdout=found, stderr="")
            return SimpleNamespace(returncode=int(fail_signature and args[0] == "verify-commit"), stdout="", stderr="")
        return calls, git

    def test_updater_merges_the_exact_checked_commit(self):
        config = {"branch": "main", "repository": "sajinstalin01/Jarvis-ai", "require_signed_commit": True}
        calls, git = self._git()
        with patch("auto_update.git", side_effect=git), patch("auto_update.save_state") as save, patch("auto_update.log"):
            self.assertTrue(_check_clean_tree(config, "git"))
        self.assertIn(("verify-commit", "b" * 40), calls)
        self.assertIn(("merge", "--ff-only", "b" * 40), calls)
        self.assertFalse(any(call[0] == "pull" for call in calls))
        save.assert_called_once_with("b" * 40)

    def test_wrong_origin_or_invalid_signature_stops_before_merging(self):
        for wrong_origin in (True, False):
            config = {"branch": "main", "repository": "example/project" if wrong_origin else "sajinstalin01/Jarvis-ai",
                      "require_signed_commit": True}
            calls, git = self._git(fail_signature=True)
            with patch("auto_update.git", side_effect=git), patch("auto_update.save_state") as save, patch("auto_update.log"):
                self.assertFalse(_check_clean_tree(config, "git"))
            self.assertFalse(any(call[0] == "merge" for call in calls))
            save.assert_not_called()
