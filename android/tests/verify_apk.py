"""Verify package inputs and the published APK contain equivalent compiled outputs."""
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
with ZipFile(ROOT / "downloads/JarvisRemote.apk") as signed, ZipFile(ROOT / "build/JarvisRemote-unsigned.apk") as built:
    entries = {name for name in signed.namelist() if not name.startswith("META-INF/")}
    if entries != set(built.namelist()):
        raise SystemExit("Signed and built APKs contain different entries")
    for name in sorted(entries):
        if signed.read(name) != built.read(name):
            raise SystemExit(f"Signed APK differs from the source build in {name}")
print("Packaged manifest, DEX, resources and assets match the source build.")
