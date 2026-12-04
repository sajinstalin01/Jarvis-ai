import unittest
from core.action_suggestions import is_suggestion_candidate, parse_suggestion
from core.intent_router import is_compound_app_request, normalize_natural_command, request_body


class NaturalIntentRouterTests(unittest.TestCase):
    def test_prefix_and_polite_open(self):
        self.assertEqual(normalize_natural_command("Jarvis, could you open Chrome for me?"), "open Chrome")

    def test_system_commands(self):
        self.assertEqual(normalize_natural_command("Please check my PC"), "pc status")
        self.assertEqual(normalize_natural_command("take a screenshot"), "pc screenshot")
        self.assertEqual(normalize_natural_command("lock my computer"), "pc lock")

    def test_tasks(self):
        self.assertEqual(normalize_natural_command("Jarvis, show my tasks"), "tasks list")
        self.assertEqual(normalize_natural_command("mark task 12 as complete"), "tasks done 12")
        self.assertEqual(normalize_natural_command("delete task 5"), "tasks delete 5")
        self.assertEqual(normalize_natural_command("add a new task: prepare the demo"), "tasks add prepare the demo")

    def test_search_and_calculation(self):
        self.assertEqual(normalize_natural_command("look up Python tutorials"), "search Python tutorials")
        self.assertEqual(normalize_natural_command("calculate 12 * (8 + 2)"), "calculate 12 * (8 + 2)")

    def test_ambiguous_or_arbitrary_shell_is_not_routed(self):
        self.assertIsNone(normalize_natural_command("run this powershell command: Remove-Item C:\\"))
        self.assertIsNone(normalize_natural_command("clean up my downloads"))
        self.assertIsNone(normalize_natural_command("do something clever"))

    def test_app_requests_use_names_and_preserve_intent(self):
        examples = {
            "RolexSir, please could you open the app called Visual Studio Code?": "app launch Visual Studio Code",
            "Would you mind opening Notepad for me?": "open Notepad",
            "Is Chrome already open?": "app status Chrome",
            "Show me open apps.": "app running",
            "Can you bring Calculator to the front?": "app window focus Calculator",
            "Minimise my editor.": "app window minimize my editor",
            "I'd like you to close the Calculator app.": "app window close Calculator",
            "Close the window Untitled - Notepad.": "pc window close Untitled - Notepad",
            "Please shut down my PC.": "pc power shutdown",
            "Could you check my API keys?": "api status",
        }
        for wording, command in examples.items():
            with self.subTest(wording=wording):
                self.assertEqual(normalize_natural_command(wording, assistant="RolexSir"), command)
        self.assertIsNone(normalize_natural_command("How do I close a browser tab?"))
        self.assertIsNone(normalize_natural_command("Do not close Notepad."))
        self.assertTrue(is_compound_app_request("open Chrome and then close Notepad"))
        self.assertFalse(is_compound_app_request("open Paint and Sketch Edition"))

    def test_model_suggestion_requires_one_recognized_action_and_a_mentioned_app(self):
        prompt = "I need Visual Studio Code in front."
        self.assertTrue(is_suggestion_candidate(prompt))
        self.assertFalse(is_suggestion_candidate("How do I put Notepad in front?"))
        self.assertFalse(is_suggestion_candidate("I need Notepad to stay closed, do not open it."))
        result = parse_suggestion('{"action":"focus","app":"Visual Studio Code"}', prompt)
        self.assertEqual(result.command, "app window focus Visual Studio Code")
        for result in (
            '{"action":"close","app":"Visual Studio Code"}',
            '{"action":"focus","app":"Notepad"}',
            '{"action":"focus","app":"Visual Studio Code; stop"}',
            '{"action":"focus","app":"Visual Studio Code","extra":"run"}',
            'I have opened Visual Studio Code.',
        ):
            self.assertIsNone(parse_suggestion(result, prompt))

    def test_literal_content_is_preserved_when_removing_request_framing(self):
        self.assertEqual(request_body("Jarvis, could you type text Reply when you can, please!"),
                         "type text Reply when you can, please!")
        self.assertEqual(request_body("Could you remind me in 10 minutes to stretch, please?"),
                         "remind me in 10 minutes to stretch")


if __name__ == "__main__":
    unittest.main()
