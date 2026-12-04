"""Regression tests for the WhatsApp draft-link helper."""
import unittest
from unittest.mock import patch

import whatsapp_control


class WhatsAppControlTests(unittest.TestCase):
    def test_search_and_draft_commands(self):
        parse = whatsapp_control.parse_whatsapp_command
        command = whatsapp_control.WhatsAppCommand
        self.assertEqual(parse("Open WhatsApp Desktop"), command("open"))
        self.assertEqual(parse("Search WhatsApp for contact name “Alex Chen”"), command("search", "Alex Chen"))
        self.assertEqual(parse("Find O’Connor in WhatsApp."), command("search", "O’Connor"))
        self.assertEqual(parse("Message Alex on WhatsApp: Meet at three."), command("search", "Alex", "Meet at three."))
        self.assertIsNone(parse("Search for contact Alex"))
        self.assertEqual(parse("Search for contact Alex", active=True), command("search", "Alex"))
        self.assertIsNone(parse("Search for a laptop", active=True))
        self.assertEqual(parse("Draft message ‘Call at 12’", active=True), command("draft", "Call at 12"))
        self.assertIsNone(parse("Open WhatsApp and search contact Alex and type message 'Hi'"))
        self.assertIsNone(parse("Send this message", active=True))

    def test_voice_number_and_chat_selection(self):
        select = whatsapp_control.parse_whatsapp_command(
            "Select contact number plus nine one 98765 four three two one oh.", active=True)
        self.assertEqual(select.action, "number")
        self.assertEqual(whatsapp_control.international_number(select.value), "+919876543210")
        chat = whatsapp_control.parse_whatsapp_command("Open selected chat", active=True)
        self.assertEqual(chat.action, "chat")
        self.assertIsNone(whatsapp_control.parse_whatsapp_command("Open selected chat"))
        self.assertEqual(whatsapp_control.international_number("plus nine one alice 123456789"), "")

    def test_assistant_prefix_does_not_change_the_message(self):
        from core.intent_router import request_body

        body = request_body("Hey JARVIS, message Alex on WhatsApp: Send me the address please.")
        self.assertEqual(whatsapp_control.parse_whatsapp_command(body).message, "Send me the address please.")

    @patch("whatsapp_control.webbrowser.open", return_value=True)
    def test_formatted_international_phone_is_normalized(self, open_url):
        ok, message = whatsapp_control.open_number_chat("+91 (98765) 43210")
        self.assertTrue(ok, message)
        self.assertEqual(open_url.call_args.args[0], "https://wa.me/919876543210")

    @patch("whatsapp_control.webbrowser.open", return_value=True)
    def test_message_text_is_url_encoded(self, open_url):
        ok, message = whatsapp_control.open_number_chat("+91 98765 43210", "Hello world!")
        self.assertTrue(ok, message)
        self.assertIn("?text=Hello%20world%21", open_url.call_args.args[0])

    @patch("whatsapp_control.webbrowser.open")
    def test_invalid_number_is_rejected_without_opening_browser(self, open_url):
        ok, _message = whatsapp_control.open_number_chat("123-45")
        self.assertFalse(ok)
        open_url.assert_not_called()

    def test_link_requires_an_actual_phone_number(self):
        for value in ("Example 919876543210", "0123456789", "+1 234 567 8901 ext 4"):
            self.assertEqual(whatsapp_control.number_chat_url(value, "Hi"), "")
        self.assertEqual(whatsapp_control.number_chat_url("+91 98765 43210", "a/b & c"),
                         "https://wa.me/919876543210?text=a%2Fb%20%26%20c")


if __name__ == "__main__":
    unittest.main()
