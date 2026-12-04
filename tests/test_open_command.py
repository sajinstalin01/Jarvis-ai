import unittest

from open_command import AppFollowup, has_app_followup, parse_app_followup, parse_open_payload, safe_website_url


class OpenCommandTests(unittest.TestCase):
    def test_parse_application_with_search_query(self):
        self.assertEqual(
            parse_open_payload("Chrome search Android Studio"),
            ("Chrome", "Android Studio"),
        )

    def test_plain_application_has_no_query(self):
        self.assertEqual(parse_open_payload("Android Studio"), ("Android Studio", None))
        self.assertEqual(parse_open_payload('"Research and Search Tools"'), ("Research and Search Tools", None))
        self.assertEqual(parse_open_payload("Research and Search Tools"), ("Research and Search Tools", None))
        self.assertFalse(has_app_followup("open Research and Search Tools"))

    def test_reproduced_whatsapp_request_parses_contact_and_draft(self):
        request = 'open whatsapp and search contact name "example"  and type message "any"'
        self.assertEqual(parse_app_followup(request), AppFollowup("whatsapp", "example", "any", contact=True))
        self.assertEqual(parse_open_payload(request.removeprefix("open ")), (request.removeprefix("open "), None))

    def test_in_app_and_browser_search_are_distinct(self):
        self.assertEqual(parse_app_followup('open Outlook and search for "Budget 2026"'),
                         AppFollowup("Outlook", "Budget 2026"))
        self.assertEqual(parse_app_followup('open Microsoft Edge and search for "find and then close"'),
                         AppFollowup("Microsoft Edge", "find and then close", web=True))
        self.assertEqual(parse_app_followup('launch Gmail search invoice 14'),
                         AppFollowup("Gmail", "invoice 14", web=True))

    def test_quoted_names_and_message_are_literal(self):
        self.assertEqual(
            parse_app_followup('open "Research and Search Tools" and search contact name “O’Connor” '
                               'and write message “Bring the receipt and then send it.”'),
            AppFollowup("Research and Search Tools", "O’Connor", "Bring the receipt and then send it.", contact=True),
        )

    def test_extra_action_is_not_executed_as_a_search(self):
        for request in ('open WhatsApp, send message bad',
                        'open WhatsApp and search contact Alex and draft message "Hi", then send it',
                        'open Chrome and search for chess and then open Notepad'):
            self.assertTrue(has_app_followup(request))
            self.assertIsNone(parse_app_followup(request))

    def test_named_website_aliases_are_supported(self):
        self.assertEqual(safe_website_url("gmail"), "https://mail.google.com")
        self.assertEqual(safe_website_url("https://www.google.com/"), "https://www.google.com")
        self.assertEqual(safe_website_url("github.com", "open pull request"), "https://github.com/search?q=open+pull+request")
        self.assertEqual(safe_website_url("youtube", "JARVIS tutorial"), "https://www.youtube.com/results?search_query=JARVIS+tutorial")

    def test_arbitrary_urls_are_not_opened_by_the_site_shortcut_router(self):
        self.assertIsNone(safe_website_url("https://example.org"))
        self.assertIsNone(safe_website_url("https://google.com.example.org"))
        self.assertIsNone(safe_website_url("javascript://google.com"))
        self.assertIsNone(safe_website_url("https://google.com:8443"))


if __name__ == "__main__":
    unittest.main()
