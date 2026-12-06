# JARVIS Remote for Android

JARVIS Remote pairs an Android 8.0 or newer phone with a running JARVIS desktop. The camera reads the QR code on the phone. Camera permission is optional for manual pairing.

## Install and pair

1. Download the signed APK on the phone and open it. If Android asks, allow the browser or Files app you used to install this APK. You can turn that permission off after installation. [Download JARVIS Remote 1.0.0](https://github.com/sajinstalin01/Jarvis-ai/raw/refs/heads/main/android/downloads/JarvisRemote.apk)
2. For local pairing, connect the PC and phone to the same trusted network and choose **Settings → Desktop & Branding → Phone network → Direct local Wi-Fi** on the PC. For mobile data, configure the desktop's private VPN or trusted HTTPS route. [Network setup and troubleshooting](../docs/HOLOGRAPHIC_HUD.md#phone-companion-setup)
3. On the PC, open **Controls → Remote Access** and approve the session. On the phone, tap **Scan desktop QR**, allow the camera and point it at the code. Check the displayed PC address and tap **Pair**. You can also choose **Enter address and key** and use the values shown on the PC.
4. Keep JARVIS open. Each session lasts ten minutes. **Disconnect** removes the phone from the session. On the PC, **Rotate Key** revokes paired devices and **Stop Session** closes the server.

The app displays desktop CPU, memory and disk readings, voice state, connected-device count and time remaining. It can show the dashboard, request a briefing, pause or resume commands and speech, and control microphone mute. Desktop permissions determine which app, window, volume and lock controls are available. Closing an app or locking the PC asks for confirmation. With a folder shared by the desktop over private VPN or HTTPS, you can browse it and save a file using Android’s file picker.

Direct Wi-Fi uses HTTP on a private IPv4 subnet. Use it on a trusted LAN. Android verifies certificates for HTTPS routes. A PC-only preview address cannot be used from a phone. If a camera scan fails, try **Enter address and key**. If pairing is refused, use **Check link** on the PC, check for Wi-Fi client isolation, and open a fresh session.

## Release verification

| Version 1.0.0 | SHA-256 |
|---|---|
| APK file | `6acbb68f5b3138d1e2bdcf61f189311fdf17c2d19d76ddefab5bfe5d000946f3` |
| Signing certificate | `28c98e55d70ca4f6a92cc41b4ee75f92058599ea726e2b3174c1775b7b26ff9c` |

## Build from source

Install Python 3.10+, a JDK (the release uses Java 25), and the Android SDK. Set `JAVA_HOME` and `ANDROID_HOME` to those installations. From the repository root, run the following commands with the SDK command-line tools on your path.

```sh
sdkmanager "platforms;android-35" "build-tools;35.0.0"
python -m pip install "qrcode[pil]>=7,<9"
python android/test.py
python android/build.py
```

The build produces `android/build/JarvisRemote-unsigned.apk`. It downloads ZXing Core 3.5.0 once and verifies its SHA-256 digest. Both scripts accept `--zxing PATH` for offline builds. QR decoding also works offline. [ZXing source and license](https://github.com/zxing/zxing/tree/zxing-3.5.0)

To build an installable APK from your checkout, set `JARVIS_SIGNING_PASSWORD` in your environment and provide a keystore with a matching key password. Keep its backup outside the repository. Future updates installed over this release require the same signing identity and an increased version code. [Android app signing](https://developer.android.com/studio/publish/app-signing)

```sh
python android/build.py --keystore PATH_TO_KEYSTORE --alias jarvis-remote --out android/build/JarvisRemote.apk
```

The emulator smoke test installs the published APK and exercises the scanner screen, manual pairing, a dashboard command, and desktop-side revocation against a real JARVIS remote server with a test command handler. With one disposable Android emulator running and `adb` on your path, run `python android/tests/emulator_smoke.py`.
