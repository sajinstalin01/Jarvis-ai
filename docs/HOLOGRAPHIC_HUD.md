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

## Theme collection

Open **Settings → Theme Collection**, or use the grid button in the title bar. Each card previews the artwork, reactor position, navigation and panel arrangement. Select a card to apply it immediately. The command field, open conversation and pinned shortcuts follow you across themes. The same ten names are available in **Settings → HUD appearance**.

| Theme | Desktop layout |
| --- | --- |
| Neon Command | Cyan triangular reactor in the center over a holographic Earth. The left column shows the clock, system meters, network and power. The right column holds AI models, Quick Apps and PC power controls. |
| Crimson Citadel | Red industrial chamber with a hexagonal reactor on the left, telemetry in the middle and navigation on the right. |
| Violet Nexus | Violet observatory with an orbital reactor on the right and a horizontal navigation bar above the dashboard. |
| Advanced Holographic HUD | Central reactor flanked by the greeting, circular gauges, AI models and current tasks. |
| Classic JARVIS UI | Original animated face with a left rail and a subdued palette. |
| Iron Red HUD | Right navigation, quick actions below the central reactor and a red industrial backdrop. |
| Cyber Blue HUD | Top dock, left navigation and bar meters alongside a central triangular reactor. |
| Purple Neural HUD | Top dock, left navigation and an orbital reactor on the right. |
| Minimal Professional UI | Horizontal navigation, flat panels and a still background. |
| Custom User Theme | Right navigation and a central reactor with user-selected accent and background colors. |

The three new environments ship with the application and load offline. Their original ImageGen artwork is in [assets/themes](../assets/themes). The art direction was a dark cyan command chamber with a holographic Earth for Neon, a crimson industrial chamber with a left-side reactor plinth for Citadel, and a violet observatory with a right-side lens for Nexus. Qt draws the controls, state indicators and animated instruments. If an artwork file is missing, the dashboard uses the theme background color.

## Configure your dashboard

- Use **Settings → HUD appearance** to adjust panel transparency, glow, reactor speed, font size and animation quality. **Reduced motion** disables continuous decoration.
- The central reactor and microphone capture one voice command. Enable **Always-on mic** in **Desktop & Branding** for continuous listening across launches. Mute pauses the microphone, and JARVIS waits for its reply before listening again. Recognized speech runs directly. Sensitive actions keep their normal confirmations.
- The message box and microphone share the same request handling. Try “Could you open Notepad?”, “What apps are running?”, or “Bring Calculator to the front”. **Enter** sends and **Shift+Enter** adds a line. JARVIS asks for approval before executing an app action suggested by your chat provider.
- Say “Open WhatsApp and find contact Alex and draft message ‘I’m on my way’” to get a panel with the contact and draft in separate fields. Use the app’s search box to verify the person, then copy the draft or approve typing into the selected chat. Browser searches such as “Open Chrome and search for trains” use the web search route.
- The microphone and supported WAV/PCM playback provide real waveform and FFT data. System voices that render directly through the operating system still report actual playback state. The spectrum idles when an engine supplies no PCM.
- Open **API Management** to save or replace masked keys and check provider credentials. Use **Engine & Voice** to select the chat provider, model and speech engine. New key saves use Windows user-scoped DPAPI. Existing keys and supported environment variables remain readable. DPAPI credentials are tied to the Windows account that saved them.
- Select an installed Windows English (United Kingdom) voice for British delivery. Voice Settings lists the available system voices and supports rate and volume. Gemini Studio and authorized ElevenLabs voice IDs use their existing or optional transport and fall back to system speech on failures.
- In **Settings → HUD appearance**, enable **Speak a startup greeting** and edit the morning, afternoon, and evening messages. You can use `{greeting}`, `{assistant}`, `{address}`, `{time}`, and `{timezone}`. Leave **Clock and greeting time zone** blank to follow Windows, or enter a zone such as `Asia/Kolkata`. Morning starts at 05:00, afternoon at 12:00, and evening at 18:00 and continues overnight.
- **Startup speech engine** defaults to Gemini Studio and uses the model and voice saved in **Engine & Voice**. Windows speech plays the greeting if the Gemini key is missing or synthesis fails. You can also choose **Follow Engine & Voice** or **Windows system voice**.
- Use the dock’s **+** to pin a Windows app or website and choose an optional icon. Drag shortcuts and quick actions in HUD appearance to reorder them. Application launches continue through the existing permission checks.
- To inspect recent execution, open **Reminders**. For workflow editing, enter the existing workflow name and its replacement steps in **Automation**. Scheduled workflows can run once or recur and keep the repository's read-only restrictions.
- Screen recording uses the installed Qt Multimedia screen-capture backend and asks for confirmation and a destination before it starts. Click **Record** again to stop. Availability depends on the Windows and Qt installation.

## Speech recognition and Gemini voice

1. Open **Voice Mode → Audio Devices**, select your microphone, and run the input test. If the test detects no input, check that Windows microphone privacy settings allow desktop apps.
2. In **Engine & Voice**, set the Google recognition language to match your voice, such as `en-IN`, `en-GB`, or `ml-IN`. Google processes detected speech phrases. To transcribe locally, install `faster-whisper` in the JARVIS environment, then select **Whisper (local)**. The first use may download the speech model.
3. For Gemini replies spoken aloud, add a Gemini key in **API Management**, then select **Gemini Studio voice** in **Engine & Voice**. Start with the default Flash-Lite speech model and click **Preview voice**. JARVIS can try supported speech models when a configured one is unavailable. [Google Gemini speech documentation](https://ai.google.dev/gemini-api/docs/speech-generation)

## Optional weather

1. Create a key for either provider. **WeatherAPI.com** supplies current conditions, up to three days of forecast in JARVIS, and air quality when available. **OpenWeather** supplies current conditions and forecasts in three-hour intervals over five days. [WeatherAPI.com account](https://www.weatherapi.com/) · [WeatherAPI.com docs](https://www.weatherapi.com/docs/) · [OpenWeather account](https://home.openweathermap.org/)
2. Open **API Management**, select the provider that issued your key, and save it. **Save & check keys** verifies authentication. You can also set `WEATHERAPI_API_KEY` or `OPENWEATHER_API_KEY` in a local `.env`.
3. Open **Settings → HUD appearance**. Enter a city such as `Kochi` or coordinates such as `9.93,76.27`, enable **Show weather forecast**, and save. **Automatic** tries WeatherAPI.com first if it has a key and can fall back to OpenWeather. Selecting a named provider uses that provider.
4. Select **Forecast** on the desktop to see conditions, a temperature chart, and daily forecast readings. Click **Refresh** after changing a key or location, or **Read aloud** for a spoken summary. Paired browsers also show the conditions and temperature chart.

If a new OpenWeather key is rejected, verify it in your account and allow time for activation. JARVIS keeps the last available report if a refresh fails and labels it. If the city is ambiguous or missing, enter coordinates to use the same location with both providers. [OpenWeather API key guide](https://openweathermap.org/appid)

## Phone companion setup

On the PC, open **Controls → Remote Access** and approve phone access when prompted. Scan the displayed QR code with your phone camera and open the link to pair automatically. You can also open the address and enter the key manually. Each browser gets its own session credential. Keep JARVIS open during the session, which lasts ten minutes.

On Android 8.0 and newer, install JARVIS Remote and choose **Scan desktop QR** to open a native control panel. Confirm the desktop address after scanning. The app receives its own device credential. **Enter address and key** also works without camera access. [Android download and installation](../android/README.md)

Choose a route in **Settings → Desktop & Branding → Phone network**.

- **Direct local Wi-Fi** works without a VPN or a certificate. Connect the PC and phone to the same trusted local network. The PC can use Ethernet if it shares the phone's Wi-Fi subnet. This option uses unencrypted HTTP for companion controls. File sharing requires HTTPS or a private VPN. If Windows asks, allow Python on the **Private** network profile. Pairing may fail on guest Wi-Fi that blocks traffic between devices.
- **Private Tailscale VPN** works from Wi-Fi or mobile data when your phone and PC are signed in to the same private Tailscale network and its access rules allow the connection. Install and connect Tailscale on both devices. **Automatic** can detect the PC's Tailscale connection. If JARVIS displays an `http://100.x.x.x` address, it listens on the Tailscale adapter and Tailscale encrypts traffic inside the tunnel. [Tailscale quickstart](https://tailscale.com/docs/how-to/quickstart)
- **Private HTTPS relay** can use Tailscale Serve. On the PC, run `tailscale serve --bg http://127.0.0.1:8765` and follow its prompts. **Automatic** detects an existing private Serve address that points to the configured JARVIS port. For a different private relay, forward to the same loopback address and save its HTTPS origin in **Private phone access URL**. Keep relay access restricted to the intended devices. [Tailscale Serve setup](https://tailscale.com/docs/reference/tailscale-cli/serve)
- **Direct Wi-Fi HTTPS** needs both devices on a network that permits devices to connect to one another. Set `JARVIS_TLS_CERT` and `JARVIS_TLS_KEY` in `.env` to a certificate and key trusted by the phone, and set `JARVIS_LAN_HOST` to the certificate’s hostname. Restart JARVIS and approve remote access. If required, allow the chosen port on your Windows Private network profile. The default is 8765.

**Check link** verifies the address from the PC and reports common port, relay, or certificate failures. If it passes and a phone still gets a refusal, check the Windows Private firewall profile and confirm both devices have joined the same network. If the phone upgrades HTTP automatically, use the displayed `http://` address or select an HTTPS route. On a PC with several adapters, set `JARVIS_LOCAL_IP` to the private IPv4 address shared with your phone and restart JARVIS. A `127.0.0.1` preview opens on the JARVIS PC. Reopen Remote Access after switching networks.

**Stop Session** ends remote access. **Rotate Key** invalidates the previous pairing credentials. Start a new session after changing routes.

## Files and installed apps

Open **File Manager → Drives** on the desktop to browse folders and drives available to your Windows account. Double-click an accessible file to open it in its default application. **Apps & Tools** lists installed desktop and Microsoft Store apps when app-list permission is enabled, and launches them through the existing Windows controls.

**Open Apps** on the desktop and phone shows applications whose visible windows Windows attributes to their own process. With **Read Apps** and **Window Control** enabled, choose an open app to bring it forward, minimize it, maximize it, restore it, or ask its windows to close. Confirm a close request in the interface. The app can ask you to save on the PC. Opening an already identified app tries to bring its existing window forward. The phone also shows system readings, voice controls, speaker volume, and permitted desktop actions.

For a paired phone, click **Share folder** on the PC before using **Shared files** on the companion. Phones can browse that folder and download supported files up to 32 MiB each. Use **Stop sharing** to revoke access immediately. The companion’s **Installed apps** list uses the desktop’s app-list permission. Remote app launches use the existing allowlist.

## Changed components

| Files | Responsibility |
| --- | --- |
| **command_dashboard.py**, **hud_graphics.py**, **hud_effects.py**, **hud_preferences.py** | Dashboard layout, reactor, animation clock, boot overlay, themes, and editable controls |
| **hud_themes.py**, **hud_theme_gallery.py**, **assets/themes/** | Theme catalog, layout definitions, visual selector and bundled artwork |
| **assets/hologram-portrait.svg**, **assets/hologram-helmet.svg**, **assets/hologram-globe.svg** | Original editable vector artwork. The existing command-horizon artwork is a static fallback |
| **hud_audio.py**, **hud_services.py**, **hud_recording.py** | FFT analysis, system and provider data, and user-initiated screen capture |
| **openweather.py**, **weather_api.py**, **hud_weather.py** | Weather providers, plotted forecast, air quality, and spoken weather briefing |
| **hud_chat.py**, **jarvis_ai.py**, **providers/openai_chat.py** | Conversation UI, threaded streaming, cancellations, and optional OpenAI transport |
| **jarvis.py**, **ui.py**, **voice_control.py**, **core/audio_devices.py** | Existing Windows application, Qt signals, recordings, and speech integration |
| **startup_greeting.py**, **hud_preferences.py** | Time-zone selection, startup messages, and startup voice preferences |
| **remote_network.py**, **jarvis_remote.py**, **remote_files.py**, **assets/remote/** | Companion address selection, link checks, browser pairing, and session-scoped file sharing |
| **pc_library.py**, **app_control_manager.py** | Local drive browser and installed Windows app discovery |
| **core/api_key_manager.py**, **core/windows_credentials.py**, **core/elevenlabs_speech.py**, **providers/registry.py**, **settings_hub.py** | Provider configuration, encrypted key saves, authentic health checks, and ElevenLabs speech |
| **jarvis_services.py**, **desktop_settings.py**, **features/hub.py** | Additive database migration, memory management, task status, and recurring workflows |

## Checks

Run **python -m unittest discover -s tests** and **python -m compileall -q .** from the repository root. The HUD supports a static rendering setting for low-motion use or benchmarking. Test your microphone, installed speech voice, GPU metrics, and recorder on the device you intend to use.
