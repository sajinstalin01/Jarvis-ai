"""WhatsApp Web helper. Contact/message selection is explicit and sending requires confirmation."""
import re, webbrowser
from urllib.parse import quote

def open_whatsapp():
    webbrowser.open("https://web.whatsapp.com/")
    return "WhatsApp Web opened. Use the in-app search bar to find the exact contact."

def search_contact(name):
    name=name.strip()
    if not name: return "Tell me the contact name to search for."
    webbrowser.open("https://web.whatsapp.com/")
    return f"WhatsApp Web opened. Search for '{name}' in WhatsApp's own search bar and verify the exact person before messaging. This helper does not read your private contacts."

def prepare_message(contact, message):
    contact=contact.strip(); message=message.strip()
    if not contact or not message: return "Usage: whatsapp message <contact name> | <message>"
    # Contact names cannot be resolved reliably via a public URL; never guess a recipient.
    return ("Draft prepared, not sent. Open WhatsApp Web, search for the exact contact "
            f"'{contact}', verify the recipient, then paste this message:\n\n{message}\n\n"
            "For direct wa.me links, use a verified international phone number and ask for confirmation first.")

def open_number_chat(number, message=""):
    url = number_chat_url(number, message)
    if not url:
        return False, "Use a verified international phone number including country code."
    if not webbrowser.open(url):
        return False, "The browser could not open the WhatsApp chat link."
    return True,"Opened a WhatsApp draft link. Review recipient and message, then press Send yourself."


def number_chat_url(number, message=""):
    if not re.fullmatch(r"\+?[0-9 ()-]+", number.strip()):
        return ""
    digits = re.sub(r"\D", "", number)
    if not re.fullmatch(r"[1-9][0-9]{7,14}", digits):
        return ""
    return f"https://wa.me/{digits}" + ("?text=" + quote(message, safe="") if message else "")
