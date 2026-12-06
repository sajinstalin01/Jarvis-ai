"""Install the release APK on a disposable emulator and pair with a real desktop server."""
from pathlib import Path
import re
import subprocess
import sys
import time
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from jarvis_remote import JarvisRemoteServer

PACKAGE = "dev.rolexkey.jarvisremote"


def adb(*args):
    return subprocess.check_output(["adb", *args], text=True, timeout=25).strip()


def wait_for(probe, message, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = probe()
        if value:
            return value
        time.sleep(0.5)
    raise AssertionError(message)


def node(label):
    adb("shell", "uiautomator", "dump", "/data/local/tmp/jarvis-ui.xml")
    xml = adb("shell", "cat", "/data/local/tmp/jarvis-ui.xml")
    for el in ET.fromstring(xml).iter("node"):
        if el.get("text", "").casefold() == label.casefold():
            return el.get("bounds")
    return None


def tap(label):
    box = wait_for(lambda: node(label), "Missing control " + label)
    x0, y0, x1, y1 = map(int, re.findall(r"\d+", box))
    adb("shell", "input", "tap", str((x0 + x1) // 2), str((y0 + y1) // 2))


def main():
    if not adb("get-serialno").startswith("emulator-"):
        raise RuntimeError("This smoke test requires a disposable Android emulator")
    commands = []
    server = JarvisRemoteServer(lambda cmd: commands.append(cmd) or "Command received.",
                                lambda: {"host": "Test PC", "voice_state": "Ready", "capabilities": {}})
    key = server.start(port=0)
    try:
        adb("install", "-r", str(ROOT / "android/downloads/JarvisRemote.apk"))
        adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
        adb("shell", "pm", "grant", PACKAGE, "android.permission.CAMERA")
        tap("Scan desktop QR")
        wait_for(lambda: node("Cancel scan"), "Scanner did not open")
        tap("Cancel scan")
        tap("Enter address and key")
        tap("Desktop address or full pairing link")
        adb("shell", "input", "text", f"http://10.0.2.2:{server.port}")
        tap("Pairing key (for address only)")
        adb("shell", "input", "text", key)
        tap("Continue")
        tap("Pair")
        wait_for(lambda: any(d["platform"] == "Android" for d in server.devices()), "Device failed to pair")
        tap("Show dashboard")
        wait_for(lambda: "dashboard" in commands, "Desktop did not receive the command")
        server.rotate()
        wait_for(lambda: node("Scan desktop QR"), "App failed to leave a revoked session")
        print("APK installation, camera screen, pairing, dashboard command and revocation passed.")
    finally:
        server.stop()


if __name__ == "__main__":
    main()
