"""Build JARVIS Remote with the Android SDK command-line tools and a JDK."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_STORED, ZipInfo

ROOT = Path(__file__).resolve().parent
ZXING_URL = "https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.0/core-3.5.0.jar"
ZXING_HASH = "9be8c1e5d2d2a155da6f64d3071128bb54d2c7725913079a3f7ca530bc9baedc"


def dependency(path=None):
    jar = Path(path) if path else ROOT / "build/cache/zxing-core-3.5.0.jar"
    if not path and not jar.is_file():
        jar.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(ZXING_URL, timeout=30) as source:
            content = source.read()
        if hashlib.sha256(content).hexdigest() != ZXING_HASH:
            raise ValueError("Downloaded ZXing digest differs from the pinned artifact")
        jar.write_bytes(content)
    if hashlib.sha256(jar.read_bytes()).hexdigest() != ZXING_HASH:
        raise ValueError("Incorrect ZXing JAR digest")
    return jar.resolve()


def tool(directory, name):
    return str(directory / (name + (".exe" if os.name == "nt" else "")))


def run(*args):
    subprocess.run([str(x) for x in args], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", default=os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT"))
    parser.add_argument("--jdk", default=os.getenv("JAVA_HOME"))
    parser.add_argument("--zxing", help="Local copy of the pinned Maven artifact for offline builds")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--keystore", type=Path)
    parser.add_argument("--alias", default="jarvis-remote")
    args = parser.parse_args()
    if not args.sdk or not args.jdk:
        parser.error("Set ANDROID_HOME and JAVA_HOME or supply --sdk and --jdk")
    if args.keystore and not os.getenv("JARVIS_SIGNING_PASSWORD"):
        parser.error("Set JARVIS_SIGNING_PASSWORD to sign")
    sdk, jdk = Path(args.sdk), Path(args.jdk) / "bin"
    bt = sdk / "build-tools/35.0.0"
    platform = sdk / "platforms/android-35/android.jar"
    java, aapt = tool(jdk, "java"), tool(bt, "aapt2")
    zxing = dependency(args.zxing)
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    name = "JarvisRemote.apk" if args.keystore else "JarvisRemote-unsigned.apk"
    output = (args.out or build / name).resolve()
    with tempfile.TemporaryDirectory(dir=build) as temp:
        t = Path(temp)
        for folder in ("gen", "classes", "dex"):
            (t / folder).mkdir()
        run(aapt, "compile", "--dir", ROOT / "res", "-o", t / "resources.zip")
        run(aapt, "link", "-I", platform, "--manifest", ROOT / "AndroidManifest.xml",
            "--java", t / "gen", "-A", ROOT / "assets", "-o", t / "resources.apk", t / "resources.zip")
        sources = sorted((ROOT / "src").rglob("*.java")) + sorted((t / "gen").rglob("*.java"))
        run(tool(jdk, "javac"), "--release", "8", "-encoding", "UTF-8", "-classpath",
            os.pathsep.join(map(str, (platform, zxing))), "-d", t / "classes", *sources)
        with ZipFile(t / "app.jar", "w") as archive:
            for item in sorted((t / "classes").rglob("*.class")):
                archive.writestr(ZipInfo(item.relative_to(t / "classes").as_posix()), item.read_bytes())
        run(java, "-cp", bt / "lib/d8.jar", "com.android.tools.r8.D8", "--release", "--min-api", "26",
            "--lib", platform, "--output", t / "dex", t / "app.jar", zxing)
        with ZipFile(t / "resources.apk", "a") as archive:
            for dex in sorted((t / "dex").glob("*.dex")):
                archive.writestr(ZipInfo(dex.name), dex.read_bytes(), compress_type=ZIP_STORED)
        artifact = t / "aligned.apk"
        run(tool(bt, "zipalign"), "-f", "4", t / "resources.apk", artifact)
        if args.keystore:
            signer = [java, "-jar", bt / "lib/apksigner.jar"]
            signed = t / "signed.apk"
            run(*signer, "sign", "--ks", args.keystore, "--ks-key-alias", args.alias,
                "--ks-pass", "env:JARVIS_SIGNING_PASSWORD", "--key-pass", "env:JARVIS_SIGNING_PASSWORD",
                "--v4-signing-enabled", "false", "--out", signed, artifact)
            run(*signer, "verify", "--verbose", "--print-certs", signed)
            artifact = signed
        run(tool(bt, "zipalign"), "-c", "4", artifact)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as dest:
            pending = Path(dest.name)
            with artifact.open("rb") as source:
                shutil.copyfileobj(source, dest)
        try:
            pending.replace(output)
        finally:
            pending.unlink(missing_ok=True)
    print(f"{output}  SHA-256 {hashlib.sha256(output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
