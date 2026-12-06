"""Exercise the actual desktop QR format against the Android decoder on a host JVM."""
import argparse
import os
from pathlib import Path
import secrets
import tempfile

import qrcode

from build import ROOT, dependency, run, tool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", default=os.getenv("JAVA_HOME"))
    parser.add_argument("--zxing")
    args = parser.parse_args()
    if not args.jdk:
        parser.error("Set JAVA_HOME or use --jdk")
    jdk = Path(args.jdk) / "bin"
    zxing = dependency(args.zxing)
    src = ROOT / "src/dev/rolexkey/jarvisremote"
    with tempfile.TemporaryDirectory() as temp:
        t = Path(temp)
        origin = "http://192.168.1.7:8765"
        key = secrets.token_urlsafe(32)
        image = qrcode.make(origin + "/#pair=" + key).convert("L")
        (t / "qr.luma").write_bytes(image.tobytes())
        run(tool(jdk, "javac"), "--release", "8", "-encoding", "UTF-8", "-cp", zxing, "-d", t,
            src / "Invite.java", src / "Qr.java", ROOT / "tests/PairingTest.java")
        run(tool(jdk, "java"), "-cp", os.pathsep.join(map(str, (zxing, t))),
            "dev.rolexkey.jarvisremote.PairingTest", t / "qr.luma", origin, key)


if __name__ == "__main__":
    main()
