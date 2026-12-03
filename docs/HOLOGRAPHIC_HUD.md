# JARVIS AI Holographic HUD

The primary entry point remains **jarvis.py**. The Windows launcher and its GitHub automatic updater continue to use the existing update configuration.

## Install or update on Windows

For a fresh install, open PowerShell and run:

    git clone https://github.com/sajinstalin01/Jarvis-ai.git
    cd Jarvis-ai
    .\run_windows.bat

The launcher creates the virtual environment, installs dependencies, checks for GitHub updates, and starts JARVIS. If you already have a clone on **main**, run the launcher again or pull the update with **git pull --ff-only**.

To launch directly from an existing virtual environment:

    .\.venv\Scripts\python.exe jarvis.py

Python 3.11 was used to test the HUD. The **hud-next-generation** branch is available for development. The automatic updater follows **main**.

## Configure your dashboard

- Open **Settings → HUD appearance** to switch between Advanced Holographic, Classic, Iron Red, Cyber Blue, Purple Neural, Minimal Professional, and Custom. Classic uses the preserved animated face and subdued original palette. All interfaces share the same live capabilities and saved data.
- The central reactor and microphone capture one voice command. Enable **Always-on mic** in **Desktop & Branding** for continuous listening across launches. Mute pauses the microphone, and JARVIS waits for its reply before listening again. Recognized speech runs directly. Sensitive actions keep their normal confirmations.
- The microphone and supported WAV/PCM playback provide real waveform and FFT data. System voices that render directly through the operating system still report actual playback state. The spectrum idles when an engine supplies no PCM.
- Open **API Management** to save or replace masked keys and check provider credentials. Use **Engine & Voice** to select the chat provider, model and speech engine. New key saves use Windows user-scoped DPAPI. Existing keys and supported environment variables remain readable. DPAPI credentials are tied to the Windows account that saved them.
- Select an installed Windows English (United Kingdom) voice for British delivery. Voice Settings lists the available system voices and supports rate and volume. Gemini Studio and authorized ElevenLabs voice IDs use their existing or optional transport and fall back to system speech on failures.
- In **HUD appearance**, use **Speak a startup greeting** to play a morning, afternoon, or evening greeting using your PC’s local time and time zone. It uses the local system voice.
- Use the dock’s **+** to pin a Windows app or website and choose an optional icon. Drag shortcuts and quick actions in HUD appearance to reorder them. Application launches continue through the existing permission checks.
- To inspect recent execution, open **Reminders**. For workflow editing, enter the existing workflow name and its replacement steps in **Automation**. Scheduled workflows can run once or recur and keep the repository's read-only restrictions.
- Screen recording uses the installed Qt Multimedia screen-capture backend and asks for confirmation and a destination before it starts. Click **Record** again to stop. Availability depends on the Windows and Qt installation.

## Speech recognition and Gemini voice

1. Open **Voice Mode → Audio Devices**, select your microphone, and run the input test. If the test detects no input, check that Windows microphone privacy settings allow desktop apps.
2. In **Engine & Voice**, set the Google recognition language to match your voice, such as `en-IN`, `en-GB`, or `ml-IN`. Google processes detected speech phrases. To transcribe locally, install `faster-whisper` in the JARVIS environment, then select **Whisper (local)**. The first use may download the speech model.
3. For Gemini replies spoken aloud, add a Gemini key in **API Management**, then select **Gemini Studio voice** in **Engine & Voice**. Start with the default Flash-Lite speech model and click **Preview voice**. JARVIS can try supported speech models when a configured one is unavailable. [Google Gemini speech documentation](https://ai.google.dev/gemini-api/docs/speech-generation)

## Optional weather

1. Open **Settings → HUD appearance**.
2. Enter a **Weather city** such as `Kochi` and enable **Show weather for the configured city**.
3. Save. JARVIS looks up the city and caches the Open-Meteo result. This needs internet access. The weather panel works without a separate install or API key.

Turn the switch off to stop weather lookups. [Open-Meteo API documentation](https://open-meteo.com/en/docs)

## Phone companion setup

Use the phone camera to scan the QR code from **Controls → Remote Access**, then tap **Pair this device**. Each phone receives its own credential and the session expires after ten minutes. Choose one way to make the desktop reachable:

- **Private VPN or HTTPS relay.** Join the same Tailscale network on the PC and phone. On the PC run `tailscale serve http://127.0.0.1:8765`, or configure an equivalent private HTTPS relay to that loopback address. Paste the displayed HTTPS origin into **Desktop & Branding → Private phone access URL**. Start a new remote session and approve it on the desktop. The PC keeps the JARVIS service on loopback while the relay supplies HTTPS to your authorized devices. [Tailscale Serve setup](https://tailscale.com/docs/reference/tailscale-cli/serve)
- **Direct Wi-Fi.** Put both devices on the same private network. Set `JARVIS_TLS_CERT` and `JARVIS_TLS_KEY` in `.env` to a certificate and key trusted by the phone. Set `JARVIS_LAN_HOST` to the certificate’s hostname, restart JARVIS, and approve remote access. Allow the selected port on the Windows Private network profile if prompted. The default is port 8765.

**Stop Session** ends remote access. **Rotate Key** replaces the pairing QR and disconnects existing devices.

## Changed components

| Files | Responsibility |
| --- | --- |
| **command_dashboard.py**, **hud_graphics.py**, **hud_effects.py**, **hud_preferences.py** | Dashboard layout, reactor, animation clock, boot overlay, themes, and editable controls |
| **assets/hologram-portrait.svg**, **assets/hologram-helmet.svg**, **assets/hologram-globe.svg** | Original editable vector artwork. The existing command-horizon artwork is a static fallback |
| **hud_audio.py**, **hud_services.py**, **hud_recording.py** | FFT analysis, system and provider data, weather, and user-initiated screen capture |
| **hud_chat.py**, **jarvis_ai.py**, **providers/openai_chat.py** | Conversation UI, threaded streaming, cancellations, and optional OpenAI transport |
| **jarvis.py**, **ui.py**, **voice_control.py**, **core/audio_devices.py** | Existing Windows application, Qt signals, recordings, and speech integration |
| **core/api_key_manager.py**, **core/windows_credentials.py**, **core/elevenlabs_speech.py**, **providers/registry.py**, **settings_hub.py** | Provider configuration, encrypted key saves, authentic health checks, and ElevenLabs speech |
| **jarvis_services.py**, **desktop_settings.py**, **features/hub.py** | Additive database migration, memory management, task status, and recurring workflows |

## Checks

Run **python -m unittest discover -s tests** and **python -m compileall -q .** from the repository root. The HUD supports a static rendering setting for low-motion use or benchmarking. Test your microphone, installed speech voice, GPU metrics, and recorder on the device you intend to use.
