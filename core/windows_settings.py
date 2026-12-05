"""Local Windows Settings page names and commands. Page IDs follow Microsoft Learn."""
import re

# Navigation targets only. Windows selects the page available for its build and hardware.
PAGE_IDS = frozenset("""
about activation apps-volume appsfeatures appsfeatures-app appsforwebsites assignedaccess
autoplay backup batterysaver batterysaver-settings batterysaver-usagedetails bluetooth camera
clipboard colors connecteddevices controlcenter crossdevice dateandtime defaultapps
defaultbrowsersettings delivery-optimization delivery-optimization-activity
delivery-optimization-advanced developers deviceencryption devices-touch devices-touchpad
devicestyping-hwkbtextsuggestions deviceusage disksandvolumes display display-advanced
display-advancedgraphics display-advancedgraphics-default easeofaccess-audio
easeofaccess-closedcaptioning easeofaccess-colorfilter
easeofaccess-colorfilter-adaptivecolorlink easeofaccess-colorfilter-bluelightlink
easeofaccess-cursor easeofaccess-display easeofaccess-eyecontrol easeofaccess-hearingaids
easeofaccess-highcontrast easeofaccess-keyboard easeofaccess-magnifier easeofaccess-mouse
easeofaccess-mousepointer easeofaccess-narrator easeofaccess-narrator-isautostartenabled
easeofaccess-speechrecognition easeofaccess-visualeffects emailandaccounts
energyrecommendations extras family-group findmydevice fonts gaming-fullscreen gaming-gamebar
gaming-gamedvr gaming-gamemode gaming-trueplay holographic-audio holographic-headset
holographic-management holographic-startupandesktop keyboard keyboard-advanced lockscreen maps
maps-downloadmaps mobile-devices mousetouchpad multitasking multitasking-sgupdate
network-advancedsettings network-airplanemode network-cellular network-dialup
network-directaccess network-ethernet network-mobilehotspot network-proxy network-status
network-vpn network-wifi network-wifisettings nightlight notifications optionalfeatures
otherusers pen pen-button personalization personalization-background personalization-colors
personalization-glance personalization-lighting personalization-navbar personalization-start
personalization-start-places personalization-textinput
personalization-textinput-copilot-hardwarekey personalization-touchkeyboard phone powersleep
presence printers privacy privacy-accessoryapps privacy-accountinfo privacy-activityhistory
privacy-advertisingid privacy-appdiagnostics privacy-automaticfiledownloads
privacy-backgroundapps privacy-backgroundspatialperception privacy-broadfilesystemaccess
privacy-calendar privacy-callhistory privacy-contacts privacy-customdevices privacy-documents
privacy-downloadsfolder privacy-email privacy-eyetracker privacy-feedback privacy-general
privacy-graphicscaptureprogrammatic privacy-graphicscapturewithoutborder
privacy-holographic-environment privacy-location privacy-messaging privacy-microphone
privacy-motion privacy-musiclibrary privacy-notifications privacy-phonecalls privacy-pictures
privacy-radios privacy-speech privacy-speechtyping privacy-tasks privacy-videos
privacy-voiceactivation privacy-webcam project proximity quiethours quietmomentsgame
quietmomentspresentation quietmomentsscheduled recovery regionformatting regionlanguage
regionlanguage-bpmfime regionlanguage-cangjieime regionlanguage-chsime-pinyin
regionlanguage-chsime-pinyin-domainlexicon regionlanguage-chsime-pinyin-keyconfig
regionlanguage-chsime-pinyin-udp regionlanguage-chsime-wubi regionlanguage-chsime-wubi-udp
regionlanguage-jpnime regionlanguage-korime regionlanguage-quickime remotedesktop savelocations
screenrotation search search-moredetails search-permissions signinoptions
signinoptions-dynamiclock sound sound-defaultinputproperties sound-defaultoutputproperties
sound-devices sound-properties speech startupapps storagepolicies storagerecommendations
storagesense sync tabletmode taskbar themes troubleshoot typing usb videoplayback wheel
windowsanywhere windowsdefender windowsinsider windowsupdate windowsupdate-activehours
windowsupdate-history windowsupdate-optionalupdates windowsupdate-options
windowsupdate-restartoptions workplace yourinfo
""".split())

# Natural names that differ from the Windows URI, including common speech transcripts.
ALIASES = {
    "home": "", "windows settings": "", "system settings": "", "system": "display",
    "bluetooth and devices": "bluetooth", "bluetooth and dev": "bluetooth",
    "bluetooth and other devices": "bluetooth",
    "bluetooth and device": "bluetooth", "bluetooth devices": "bluetooth", "devices": "connecteddevices", "dev": "developers",
    "developer options": "developers", "for developers": "developers",
    "display settings": "display", "brightness": "display", "night light": "nightlight",
    "graphics": "display-advancedgraphics", "advanced display": "display-advanced",
    "power": "powersleep", "power and battery": "powersleep", "battery": "batterysaver",
    "storage": "storagesense", "storage sense": "storagepolicies", "volume mixer": "apps-volume",
    "audio": "sound", "microphone": "privacy-microphone", "camera privacy": "privacy-webcam",
    "network": "network-status", "network and internet": "network-status", "internet": "network-status",
    "wi fi": "network-wifi", "wifi": "network-wifi", "wireless": "network-wifi",
    "ethernet": "network-ethernet", "vpn": "network-vpn", "proxy": "network-proxy",
    "mobile hotspot": "network-mobilehotspot", "airplane mode": "network-airplanemode",
    "known networks": "network-wifisettings", "printers and scanners": "printers",
    "touchpad": "devices-touchpad", "mouse": "mousetouchpad", "apps": "appsfeatures",
    "installed apps": "appsfeatures", "apps and features": "appsfeatures",
    "default apps": "defaultapps", "startup apps": "startupapps", "optional features": "optionalfeatures",
    "accounts": "yourinfo", "your info": "yourinfo", "sign in options": "signinoptions",
    "other users": "otherusers", "work or school": "workplace", "windows backup": "backup",
    "background": "personalization-background", "colours": "colors", "lock screen": "lockscreen",
    "start menu": "personalization-start", "accessibility": "easeofaccess-display",
    "text size": "easeofaccess-display", "magnifier": "easeofaccess-magnifier",
    "contrast themes": "easeofaccess-highcontrast", "narrator": "easeofaccess-narrator",
    "privacy and security": "privacy", "location": "privacy-location", "file system": "privacy-broadfilesystemaccess",
    "background apps": "privacy-backgroundapps", "windows security": "windowsdefender",
    "windows update": "windowsupdate", "update history": "windowsupdate-history",
    "optional updates": "windowsupdate-optionalupdates", "active hours": "windowsupdate-activehours",
    "date and time": "dateandtime", "time and language": "dateandtime", "time zone": "dateandtime",
    "language and region": "regionlanguage", "region": "regionformatting", "game mode": "gaming-gamemode",
    "gaming": "gaming-gamebar", "game bar": "gaming-gamebar", "remote desktop": "remotedesktop",
    "device encryption": "deviceencryption", "about my pc": "about",
}


def normalized(value):
    return " ".join(value.casefold().replace("&", " and ").replace("-", " ").split())


def page_id(label):
    raw = label.strip().casefold()
    if raw.startswith("ms-settings:"):
        slug = raw[len("ms-settings:"):]
        return slug if slug in PAGE_IDS or not slug else None
    words = normalized(raw)
    if words in ALIASES:
        return ALIASES[words]
    return next((slug for slug in PAGE_IDS if normalized(slug) == words), None)


def settings_target(text):
    """Return a requested page label, including unknown explicitly named Windows pages."""
    raw = text.strip().rstrip(" .!?")
    command = re.sub(r"^(?:open|launch|show|go to|take me to|bring up)\s+(?:the\s+)?", "", raw, flags=re.I)
    if command.casefold() == "settings" and raw != command:
        return "home"
    if command.casefold() in {"windows settings", "window settings", "system settings", "pc settings"}:
        return "home"
    explicit = re.fullmatch(r"(?:windows?|system|pc)\s+settings?\s*(?:[:>/]\s*|\s+)(.+)", command, re.I)
    if explicit:
        return explicit[1].strip()
    plain = re.fullmatch(r"settings\s+(.+)", command, re.I)
    if plain and raw != command and page_id(plain[1]) is not None:
        return plain[1]
    suffix = re.fullmatch(r"(.+?)\s+(?:(?:windows?|system)\s+)?settings", command, re.I)
    if suffix and page_id(suffix[1]) is not None:
        return suffix[1]
    if raw != command and (command.lower().startswith("ms-settings:") or normalized(command) in {
        "bluetooth", "bluetooth and devices", "bluetooth and dev", "windows update", "developer options"
    }):
        return command
    return None


def setting_switch(text):
    raw = text.strip().rstrip(".!?")
    explicit = re.fullmatch(r"(?:set|turn)\s+(?:the\s+)?(?:windows?\s+)?setting\s+(.+?)\s+(?:to\s+)?(on|off)\s+(?:in|on)\s+(.+)", raw, re.I)
    if explicit:
        return explicit[3], explicit[1].strip(' "“”'), explicit[2].lower() == "on"
    known = r"(bluetooth|wi[ -]?fi|night light|airplane mode|mobile hotspot)"
    m = re.fullmatch(rf"(?:turn|switch)\s+(on|off)\s+(?:the\s+)?{known}", raw, re.I)
    if m:
        name, state = m[2], m[1]
    else:
        m = re.fullmatch(rf"(?:turn|switch|set)\s+(?:the\s+)?{known}\s+(?:to\s+)?(on|off)", raw, re.I)
        if not m:
            return None
        name, state = m.groups()
    return name, ("Wi-Fi" if page_id(name) == "network-wifi" else name), state.lower() == "on"
