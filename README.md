# J.A.R.V.I.S. — Unified Iron Man-inspired desktop assistant

**One main application: `jarvis.py`.** The original V1 and V2 features are integrated into this file. The separate `jarvis_v2.py` compatibility file has been removed.

The [Holographic HUD guide](docs/HOLOGRAPHIC_HUD.md) covers Windows setup, themes, voice, credentials, and the files behind the dashboard.

Open **Settings → Theme Collection** to preview ten desktop layouts. Choose **Neon Command** for the cyan triangular reactor, **Crimson Citadel** for a red left-side reactor and right navigation, or **Violet Nexus** for an orbital core and top navigation. Selecting a card applies the layout immediately and saves it for the next launch.

## Features
- Redesigned professional dark HUD: deep navy panels, restrained teal/blue accents, refined typography, consistent borders, a cleaner dashboard, animated reactor, loading splash, live clock/date, system telemetry, quick links and clear-chat button.
- The command dashboard brings live CPU, memory, GPU, and disk readings, API setup status, and open tasks into the HUD. Its reactor shows listening, thinking, playback, pause, and mute states. Click the microphone or use the message box to ask a question or request an action. The dock also gives you pause, stop, mute, and fullscreen controls.
- **Font collection:** open **Appearance → Font collection…** to preview and select an interface font, import personal `.ttf`, `.otf`, or `.ttc` files, remove custom font files, and save your choice. Imported fonts are stored locally in `custom_fonts/`; `config/ui_settings.json` stores the selected font family. Custom font binaries and personal settings are excluded from Git.
- **Improved open commands:** `open <app name>` tries the safe app launcher, exact/unique Start Menu shortcuts, and Windows' registered Apps list (`Get-StartApps`) for Microsoft Store apps. Store applications are started by their AppUserModel ID through `explorer.exe shell:AppsFolder\\<AppID>`, including Microsoft Store installs of WhatsApp Desktop and Telegram Desktop. If an alias is not installed, JARVIS reports a failure instead of claiming `cmd start` succeeded. Examples: `open whatsapp`, `open telegram`, `open chrome`, `open android studio`, `open notepad`, `open word`, `open photoshop`, `open gmail`, and `open google.com`. Named site searches work with `open google search <query>`, `open youtube search <query>`, and `open github search <query>`.
- Animated HUD with a rotating/pulsing reactor, refined high-contrast panels, loading splash and live telemetry.
- Sound toggle, optional spoken responses, push-to-talk and **continuous turn-by-turn Voice Chat** with microphone listening, AI responses and spoken replies. Voice Chat listens again after the response finishes; click the toggle to stop.
- **Calendar & Briefings** reads local `.ics` exports and shows today's events and due tasks. Use the optional daily schedule for a briefing while JARVIS is running.
- **System tray** can show or hide the dashboard, mute the microphone and speech, open a briefing, or quit JARVIS.
- Groq AI with Gemini fallback using keys from local `.env`; requests include recent conversation turns and saved user memories to support natural follow-ups.
- Local commands: time/date/system info, safe arithmetic calculator, browser search and website shortcuts.
- **Expanded PC operator:** mouse click/move/scroll/drag, restricted keyboard keys/hotkeys, app-window focus/minimize/maximize/restore/close/move across monitors, monitor enumeration, CPU/RAM/disk/network/GPU telemetry, Windows Wi-Fi/Bluetooth/display/sound settings, master volume and supported brightness, power-plan selection, and shutdown/restart/sleep/logout. Desktop input, window control, system settings and system power are enabled by default inside JARVIS; window placement and other reversible controls run directly. Closing windows, sending input that can change app data, and power actions ask for confirmation. This does not bypass Windows/UAC or third-party app permissions. Messaging, calls and literal typing remain opt-in. Natural-language shortcuts include “show PC resources”, “open Wi-Fi settings”, “set volume to 50%”, “click at 500,300”, “minimize window Notepad”, and “shut down computer”.
- **Authenticated remote control:** start/stop from the sidebar. Supports remote status, launching an allow-listed app and locking the session. No arbitrary shell, remote file browsing or remote power commands.
- **Expanded Windows shortcuts:** Notepad, Calculator, Paint, File Explorer, Task Manager, Settings, Snipping Tool, PowerShell, Terminal, Command Prompt, Control Panel, Device Manager, Disk Management, Services, Event Viewer, Task Scheduler, System Information, Resource Monitor, Registry Editor, Windows Security, Magnifier, On-Screen Keyboard, Remote Desktop, Character Map, System Configuration, Computer Management, Performance Monitor, Disk Cleanup, DirectX Diagnostic, Windows Memory Diagnostic, Programs and Features, Network Connections, Windows Firewall, Sound Settings, Mouse Settings, Internet Properties, System Properties, Power Options, Local Users and Groups, Group Policy Editor, Certificate Manager and Steps Recorder.
- **Expanded third-party shortcuts:** Chrome, Edge, Firefox, Brave, Opera, Vivaldi, Arc, VS Code, Visual Studio, Android Studio, PyCharm, IntelliJ IDEA, Git Bash, GitHub Desktop, Cursor, Windsurf, Sublime Text, Postman, Docker Desktop, Jupyter Notebook, Anaconda Navigator, MySQL Workbench, DBeaver, FileZilla, VLC, OBS Studio, Discord, Telegram, WhatsApp Desktop, Spotify, Zoom, Microsoft Teams, Slack, Notion, Obsidian, Dropbox, OneDrive, Google Drive, Steam, Epic Games Launcher, 7-Zip, WinRAR, Notepad++, Photoshop, Premiere Pro, After Effects, GIMP, Blender, Audacity, HandBrake, DaVinci Resolve and Figma.
- GUI app shortcut panel now includes Windows Security, Settings, Zoom and Notion in addition to the existing quick-launch buttons. Use commands like `launch computer management`, `launch network connections`, `launch zoom`, `launch teams`, `launch notion`, `launch cursor`, `launch docker desktop`, `launch blender`, `launch gimp`, `launch figma`, `launch postman` or `launch filezilla`. Apps must be installed. JARVIS checks allow-listed aliases, Start Menu shortcuts and registered Store app IDs; it only reports success when a launch target could be handed off. Custom executable paths can still be added to `APP_ALIASES`.
- Optional microphone input with SpeechRecognition and PyAudio; optional spoken responses with pyttsx3.
- JARVIS can prepare WhatsApp and Telegram drafts. The separate **WhatsApp sending** tool submits one confirmed message to an international number or a contact you saved in JARVIS. Call preparation opens the calling app.
- Safe GitHub fast-forward updater and GitHub Actions syntax checks.

## Central Settings Hub

### Daily topic news

Use voice or text to watch a public news topic. JARVIS checks DuckDuckGo News when you add a topic and once per local calendar day while the desktop app is running. After a restart it checks any topics due that day. A new leading headline appears in the HUD with its source and a short excerpt when available. A hidden dashboard can also notify through the system tray.

| Say or type | Result |
| --- | --- |
| `watch news about space exploration` | Subscribe to daily headlines for this topic. |
| `list monitored topics` | Show your subscriptions. |
| `show topic alerts` | Read the latest 20 saved alerts. |
| `stop watching news about space exploration` | Remove the subscription and its saved alerts. |

You can also open **All Settings & Features → Automation & Tasks** to see your topics and recent headlines. Subscriptions start empty. Each lookup sends the chosen topic to DuckDuckGo. The monitor filters crypto and financial keywords and stores subscriptions and headline history in local SQLite. A failed lookup is reported in the activity log and the topic becomes eligible again the next day.

Install the updated dependencies with `python -m pip install -r requirements.txt` and restart JARVIS. News lookup uses the DuckDuckGo backend of the [DDGS news client](https://pypi.org/project/ddgs/9.16.1/).

### Long-term memory and session summaries

JARVIS keeps saved facts in the desktop memory database. Use the chat box or microphone to save a note, update a named fact, or recall it offline.

| Say or type | Result |
| --- | --- |
| `remember projects/calendar = Review the layout on Friday` | Save a named fact. Reuse the same category and key to update it. |
| `remember I left the spare cable in the drawer` | Save a free-form note. |
| `recall memory calendar` or `what do you remember about the cable?` | Find matching keys, categories and values, including older entries. |
| `forget memory projects/calendar` or `forget memory 12` | Delete the named fact or numbered record. |
| `save session summary Finish the calendar layout` | Keep a handoff for a later session. JARVIS retains the latest three, up to 280 characters each. |
| `resume last session` | Read and consume the newest saved handoff once. |

Open **Memory Brain** to search, edit, import or export facts. On startup JARVIS imports an existing `memory/long_term.json` once. It understands the original list and the categorized format with `identity`, `preferences`, `projects`, `relationships`, `wishes`, `notes` and optional `sessions`. You can also select a categorized JSON file under **Import**. Import preserves existing named facts on conflicts. The source file stays on disk.

Chat selects up to 900 characters of identity, relevant and recent facts plus a 420-character key index for the selected AI provider. The model can request one additional keyword lookup for a missing detail. Saved values retain their full length in SQLite, even after the database passes 200,000 characters. Use `memory auto off` to disable automatic learning and keep saving facts explicitly.

**Keyboard Command Palette.** Press **Ctrl+K** in the Windows desktop app, or open **Settings → Command palette**. Type to find a page or quick action, use the arrow keys to select it, and press Enter. Select **Run typed command** to send your own text through the normal JARVIS command handler. Escape dismisses the palette.

**AI Provider Latency and Cost.** Open **API Management → Provider latency and cost** or find it with **Ctrl+K**. Compare Groq, Gemini, OpenAI and local Ollama across today, seven days or thirty days (UTC). Each row shows attempts, failures, cancellations, average completed-response latency and reported token totals. Retries handled by JARVIS count separately.

Select a cloud model and choose **Edit model rates** to enter your plan's input and output prices in USD per million tokens. Estimates apply those rates to historical reported usage. A dash means usage or pricing is unavailable. Coverage shows how many attempts supplied complete token counts. Local Ollama has zero cloud API cost. This dashboard measures desktop chat requests, including streamed replies and requests the assistant makes to interpret commands. Daily totals and rates are saved locally in `jarvis_data/provider_usage.sqlite3`. Prompts, replies and API keys are excluded.

### Windows and WhatsApp voice commands

The microphone and text box accept the same commands. Open **Settings → Tool permissions** to enable or disable individual capabilities. You can also say `enable JARVIS tool process control`, `disable JARVIS tool app launching`, or `disable plugin <installed plugin ID>`.

| What you want | Say or type |
| --- | --- |
| Open Bluetooth & devices | `open window settings Bluetooth and Dev` |
| Find another Windows page | `open Windows settings startup apps` or `list Windows settings` |
| Change a switch | `turn Bluetooth off` or `set Windows setting Night light to on in Display` |
| Change a value | `set volume to 35 percent` or `set brightness to 60 percent` |
| Manage apps and processes | `open Windows app Notepad`, `close Windows app Notepad`, `show background processes`, `suspend process <PID>`, `resume process <PID>`, `end process <PID>` |
| Pause or resume JARVIS | `JARVIS off` or `JARVIS on` |
| Quit JARVIS | `shutdown JARVIS`, then confirm |
| Send a WhatsApp text | `send WhatsApp message to Alex saying I’ll be there at six` |

Windows Settings opens at the requested page when the installed Windows build supports its URI. For an unknown page JARVIS opens Settings home, where you can use Windows search. Switch commands require the exact label of an accessible on/off control and confirmation. Windows manages hardware availability and administrator permissions. If JARVIS cannot identify the switch, it leaves the page open for you. [Microsoft’s Windows Settings page reference](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)

**Starting again.** Run `install.bat` once to create the **JARVIS** Start menu shortcut. After quitting, select that shortcut or use `start_jarvis.bat`. With Windows Voice Access running, say “Open JARVIS.” Standby keeps the application running so you can resume it with the text box or an active microphone. [Windows Voice Access commands](https://support.microsoft.com/en-us/accessibility/windows/voice-access/use-voice-to-work-with-windows-and-apps)

**WhatsApp setup**

1. Enable **WhatsApp sending** under **Settings → Tool permissions**. Give the full number with a country code, or save a local name once with `save WhatsApp contact Alex as +12025550123`. Replace the example with the intended recipient’s number.
2. Say or type your send command. JARVIS shows the destination and complete message for approval. With hands-free confirmation enabled, you can say “confirm command” or “cancel command.”
3. Personal-account sending uses the signed-in **WhatsApp for Windows** app and requires the **Launch installed apps** and **Desktop input** capabilities. Keep WhatsApp in front. JARVIS checks the visible chat number, matching draft, and Send control. When the app exposes only a contact name, uses different control labels, or cannot be verified, finish the draft in WhatsApp.
4. Business accounts can use **WhatsApp Cloud** instead. Save the sender token under **API Management → WhatsApp Cloud**, set `WHATSAPP_PHONE_NUMBER_ID` in the local `.env`, and restart JARVIS. Set `WHATSAPP_GRAPH_VERSION` to the version assigned to your integration if needed. JARVIS submits plain text and reports acceptance when Meta returns a message ID. Delivery and business messaging eligibility are determined by WhatsApp. [Meta’s text-message API](https://www.postman.com/meta/whatsapp-business-platform/request/8gvd47s/send-text-message)


Click the **⚙** header button, then **ALL SETTINGS & FEATURES** to open the categorized settings hub. It groups assistant appearance, AI providers, audio, PC control, system metrics, windows/monitors, permissions, memory, knowledge, projects, tasks, workflows, proactive status, plugins, local models, remote control, security audit, backups and diagnostics.

PC-control permissions for desktop input, window management, system settings and system power are enabled by default for new installs and migrated older permission files. This enables JARVIS's own capability flags only; it cannot grant Windows/UAC or other application permissions. Sensitive actions continue to show a confirmation before execution. GUI actions are initiated on the Qt GUI thread, and chat commands are sent through the queued Qt signal to avoid cross-thread widget access.

## Camera and optional startup verification

Open **Settings → All Settings & Features → Camera preview** to select a webcam and start or stop its local preview. It is off until you press Start and stops when you close the preview. It does not record, save, or upload frames.

On Windows 11, set up **Windows Hello** in **Windows Settings → Accounts → Sign-in options**, then open **Settings → All Settings & Features → Windows Hello startup verification**. The option is off by default. It will not be enabled until a verification succeeds. When enabled, a canceled, failed, or unavailable verification will not open the JARVIS dashboard. [Setup, limits and recovery](docs/CAMERA_AND_STARTUP_VERIFICATION.md)

## Quick start — Windows 10/11
1. Install Python 3.10+ and Git; enable **Add Python to PATH**.
2. Clone: `git clone https://github.com/sajinstalin01/Jarvis-ai.git`
3. Run `run_windows.bat`.
4. To enable AI chat, open **Settings → API Management** or add `GROQ_API_KEY` or `GEMINI_API_KEY` to the local `.env` file. Local features work without a cloud key.
5. Use `api status` to check the configured keys. Key changes are picked up on the next request.

Manual setup:
```powershell and cmd
git clone https://github.com/sajinstalin01/Jarvis-ai.git
cd Jarvis-ai
python -m venv .venv (cmd)
.venv\Scripts\activate.bat (cmd)
pip install -r requirements.txt
Copy-Item .env.example .env
python auto_update.py
python jarvis.py
```
Linux/macOS: `bash run_linux_mac.sh`.

## Ask JARVIS in plain language

Type in the message box or use the microphone. For example, try “Could you open Visual Studio Code?”, “Is Chrome already open?”, “Bring Notepad to the front”, or “Close the Calculator app”. **Enter** sends a typed request. **Shift+Enter** adds a line.

The development branch accepts sequences such as “Open Chrome, search for Python tutorials, then set my volume to 30 percent.” The Task Console shows each step, identifies what was verified, and lets you open the report in a Windows console. See the [development guide](docs/NEXT_GENERATION.md) for supported steps and setup.

Clear requests for supported actions are handled locally. For some less direct app requests, JARVIS may ask your configured chat provider to interpret the wording and show the suggested action for your approval. Closing an app requires confirmation and gives the app a chance to prompt you to save. Questions still go to your chat provider.

“Open Chrome and search for Python tutorials” runs a web search. “Open WhatsApp” opens the app and the editable JARVIS search and draft panel. Type or say “Search WhatsApp for Alex” followed by “Draft message I’ll be there at six.” The panel fills the Windows app’s search field when it can identify that field. In WhatsApp Web, use **Copy contact** and paste into WhatsApp search. Choose the correct result in WhatsApp. You can also say “Select contact number plus [country code and digits]” and use **Open selected chat** to confirm an exact number. [WhatsApp and ElevenLabs setup](docs/NEXT_GENERATION.md)

## Command shortcuts

- `help`, `time`, `date`, `system info`
- `pc status`, `pc lock`, `pc mute`, `pc screenshot`, `pc shutdown`, `pc restart`
- `open <app or website>` and `launch <app name>`; `open <site> search <query>`; `search <query>`
- `calculate 12 * (8 + 2)`
- `tasks add <title> | due=YYYY-MM-DD HH:MM | priority=low|normal|high`, `tasks list`, `tasks due`, `tasks priority <id> <level>`, `tasks export`, `tasks done <id>`, `tasks delete <id>` (persistent local task tracker; exports JSON under ignored `jarvis_data/`; due checks are on demand, not a background notifier)
- `activity log` shows the 30 most recent local feature actions.
- `plugins list` shows available plugin actions. Try `plugin quick-status run tasks` or `plugin quick-status run system`. The report title is editable under **Plugin Settings**.
- `project context on|off|status` controls whether excerpts from the active, locally indexed project may be included in AI prompts; sharing is off by default. Answers with retrieved excerpts receive file and line markers for citations.
- `voice sensitivity low|normal|high` tunes the microphone energy threshold; `voice sensitivity` shows the current setting.
- `workflow studio schedule <name> in <minutes> minutes`, `workflow studio schedules`, `workflow studio cancel <id>`, and `workflow studio history [name]` manage one-time read-only workflow schedules and run history. JARVIS must stay running; only local read-only steps can be scheduled.
- `search Python speech recognition`
- `open YouTube`, `open Google`, `open GitHub`, `open Gmail`, `open Wikipedia`
- `launch notepad`, `launch calculator`, `launch snipping tool`, `launch powershell`, `launch device manager`
- `launch chrome`, `launch brave`, `launch vscode`, `launch android studio`, `launch photoshop`, `launch vlc`, `launch discord`, `launch telegram`
- `launch disk cleanup`, `launch computer management`, `launch network connections`, `launch system properties`
- `launch zoom`, `launch teams`, `launch slack`, `launch notion`, `launch obsidian`, `launch cursor`, `launch docker desktop`, `launch blender`, `launch gimp`, `launch figma`, `launch postman`, `launch filezilla`
- `open whatsapp` or `launch whatsapp` (opens the search and draft panel and starts WhatsApp Desktop or WhatsApp Web)
- `launch chrome search git` or `open chrome search git` (launches Chrome and searches Google)

## Windows Controls

Open **PC Control** for mouse, keyboard, running processes, hardware, and the local system clock. Use **Tools → Internet speed** for a download and upload estimate. **Automation → Task Console** keeps task results available and lets you turn popups off.

The always-on mic resumes listening between spoken replies. During a reply, use **F8** to stop, **F9** to pause or resume, or the microphone button to interrupt and speak. From another Windows app, use **Ctrl+Alt+F8/F9** when the shortcuts are available. [Windows controls and permissions guide](docs/NEXT_GENERATION.md#control-windows)

## App discovery and interaction permissions

JARVIS has a local permission manager for supported desktop actions. Run `permissions` to view current settings. PC-control capabilities are enabled automatically for fresh installs and migrated permission files. Windows/UAC administrator access cannot be silently granted by JARVIS. PC-control capabilities are enabled by default and stored locally in `config/app_permissions.json` (excluded from Git). Text typing, message drafts and call preparation remain opt-in.

- `apps` or `list apps` lists registered Windows app names; `apps search whatsapp`, `search app telegram`, and `refresh apps` help find an installed app. Then run `open <exact app name>`.
- Desktop input, window control, system settings and system power are enabled by default after the v2 permission migration. Individual actions still ask for confirmation. You do not need `grant permission desktop input`, `grant permission window control`, `grant permission system settings`, or `grant permission system power`. `grant permission read apps` permits reading registered display names only; it does **not** read private chats or app data.
- `grant permission launch apps` and `revoke permission launch apps` control JARVIS app launching.
- `grant permission type text` enables literal foreground typing. Every type action shows a confirmation, minimizes JARVIS, gives you 5 seconds to select the intended app and text field, then types plain text. It does not press Enter, click buttons, or send anything.
- `draft message on whatsapp: Hello` or `draft message on telegram: Hello` opens a message-share/draft link after confirmation. The text is part of the URL and may remain in browser history. You choose the recipient, review the content, and tap Send yourself.
- Enable **Prepare message drafts** with `grant permission prepare message drafts`. For an exact WhatsApp number in international format (starting with `+`) or a Telegram `@username`, the draft panel offers a direct chat link that requires approval. For named contacts, verify the chat yourself. On Windows, **Type in selected chat** requires the separate literal-typing permission and checks that the named desktop app is in front before inserting a single line. [WhatsApp Click to Chat](https://faq.whatsapp.com/5913398998672934/) · [Telegram public username links](https://core.telegram.org/api/links#public-username-links)
- `prepare call on whatsapp` or `prepare call on telegram` opens that app after confirmation; you choose the contact and start the call manually.
- `grant permission send message`, `grant permission call`, or `grant permission all` enables the relevant JARVIS-side capability after a confirmation dialog. Use `revoke permission <capability>` to turn one off, or `revoke permission all` to disable all app-control capabilities.

**Important limitations:** Windows does not offer JARVIS a universal permission switch for every third-party app. JARVIS cannot grant itself Windows privacy permissions, read all files or private app contents, bypass app security, or silently send messages/place calls. Message and call actions remain user-controlled even when the corresponding JARVIS capability is enabled. These features have been source/CI tested, but actual WhatsApp/Telegram behavior depends on what is installed and registered on your Windows machine.

## Voice and AI setup
The Windows setup installs PyAudio for the microphone and Studio playback. On Linux or macOS, install PortAudio through your system package manager, then run `python -m pip install PyAudio` in the JARVIS environment.

Open **Voice Mode → Engine & Voice** to choose your microphone language and transcription service, the first chat provider, and the speech engine. For **Gemini Studio voice**, add a Gemini key in **API Management**, choose a speech model and voice, then click **Preview voice**. Playback uses the selected speaker and falls back to the system voice if Studio fails. System speech uses the operating system’s default output.

Open **Audio Devices** to select a microphone or Studio speaker, test input levels, and play the bundled wake chime. On Windows, the speaker volume control uses the available audio endpoint. The JARVIS icon and wake chime are in `assets/`.

### “Hey Jarvis” wake word

1. Install the microphone dependency in the environment you use to run JARVIS with `python -m pip install PyAudio`.
2. Open **Controls** (the 🎛 button on the HUD) and select **Wake Word: Download**. After the one-time setup, select **Wake Word: Off** to turn detection on for this session.
3. Say **“Hey Jarvis”**. When the voice log asks for your command, say **“What time is it?”** JARVIS sends the recognized command directly to its dispatcher.

**Pause Wake Word** and **Resume Wake Word** control wake detection separately from push-to-talk. **Microphone Muted** pauses both. The wake model runs locally. After activation, your command audio goes to Google by default. Set `JARVIS_STT_PROVIDER=whisper` and install `faster-whisper` to transcribe commands locally after its model download. AI questions still use your configured AI provider.

**AI provider recovery:** JARVIS now defaults to Groq's `openai/gpt-oss-120b`. If your local `.env` still sets the retired `llama-3.3-70b-versatile` model, JARVIS automatically retries with a supported replacement after a model-not-found response. Gemini requests keep a live client reference for the full request and close it only after the response is received. You can override `GROQ_MODEL` and `GEMINI_MODEL` in `.env`; restart JARVIS after changes.

## Calendar, daily briefings and the system tray

1. Open **Controls → Calendar & Briefings** and add one or more local `.ics` exports. JARVIS reads the files again each time it builds an agenda. Replace an export with a fresh copy when your calendar changes.
2. Type `calendar today` or `calendar tomorrow` for the agenda. Type `briefing` for today's agenda plus open tasks due today or overdue.
3. Enable **Show once a day while JARVIS is running** and set a local time. If JARVIS opens after that time, it shows that day's briefing once. Optional spoken briefings use the local system voice.

Calendar files stay on your device. JARVIS keeps briefing and API health contents out of AI chat history. Calendar parsing accepts all-day and timed events, common daily to yearly recurrence rules, and individual event exceptions. Files are limited to 4 MB each.

On desktops with a system tray, right-click the JARVIS icon for **Show/Hide JARVIS**, **Mute/Unmute microphone and speech**, **Show daily briefing**, and **Quit JARVIS**. Hiding leaves the app running. Closing the main window or choosing **Quit** stops it.

## Remote control (opt-in)

Open **Controls → Remote Access** on the PC and scan the QR to pair. **Direct local Wi-Fi** works on the same trusted network without a VPN. **Automatic** prefers configured private VPN or HTTPS routes. Use **Check link** if your phone reports a refused connection. [Phone companion setup](docs/HOLOGRAPHIC_HUD.md#phone-companion-setup)

**Android 8.0 or newer** can use the native JARVIS Remote app. Install the APK, tap **Scan desktop QR**, and confirm the PC address. Manual pairing is available when the camera is unavailable. [Download the signed Android APK](https://github.com/sajinstalin01/Jarvis-ai/raw/refs/heads/main/android/downloads/JarvisRemote.apk) · [Android setup and source build](android/README.md)

The companion shows system readings, a weather chart, installed apps, open app windows, and available voice and desktop controls. With Windows app permissions enabled, it can open apps and bring forward, minimize, maximize, restore, or request a close for running windows. Each browser receives its own credential for the ten-minute session. The PC can share a selected folder over HTTPS or private VPN. **Rotate Key** disconnects paired browsers and replaces the pairing key. **Stop Session** ends remote access. [Files and installed apps](docs/HOLOGRAPHIC_HUD.md#files-and-installed-apps)

## Desktop, memory and voice controls

- **Audio Devices** lists current microphone and speaker endpoints. Select the microphone you intend to use and click **TEST**. JARVIS negotiates a supported sample rate, converts stereo microphones to mono, and releases wake listening while the test uses the device. Use **Refresh devices** after plugging in a new device. With push-to-talk, wait for the “Speak now” status after calibration.
- **Desktop & Branding** lets you enable the always-on microphone, edit the Instagram link, and configure a private phone URL. To detect the wake word at Windows sign-in, enable **Auto-start** and download the wake model first.
- **Hands-free controls** send recognized commands directly to the existing dispatcher. When an action requires approval, JARVIS can accept `confirm command` or `cancel command` if spoken confirmations are enabled.
- **Startup greeting and weather** are separately controlled in **HUD appearance**. You can set a time zone and three greeting messages. Startup uses your saved Gemini voice and model with Windows speech as a fallback. Weather supports OpenWeather and WeatherAPI.com with forecast charts and a read-aloud summary. [Startup settings](docs/HOLOGRAPHIC_HUD.md#configure-your-dashboard) · [Weather setup](docs/HOLOGRAPHIC_HUD.md#optional-weather)
- **Pause and stop** work from the dashboard, tray, or authenticated companion. Use `pause` and `resume` for commands and speech, `pause speech` and `resume speech` for playback alone, or `stop` to drop pending replies, local drafts awaiting confirmation, scheduled typing, and speech. Inside the dashboard, F8 stops and F9 toggles pause. System speech restarts the interrupted utterance on resume. Operations already completed in other apps stay with those apps.
- **Memory Brain** searches and pages through the same SQLite memories used by `remember`. Storage grows with available disk space. Only a small, relevant selection goes into AI chat prompts.
- **API Management** allows separate Groq and Gemini key pools. Keys are masked in the panel, and the health check reports their status.

## Conversation memory and real-time voice chat

- JARVIS sends up to 16 recent user/assistant turns from local SQLite history to the AI provider, so follow-up questions can refer to earlier messages.
- Up to 8 recent saved memories are included as user-provided notes. Save them explicitly with `remember <text>`; review with `memories`, search with `memories <term>`, and remove with `forget memory <id>`.
- Use **Voice Chat: Off** in **Controls** to start turn-by-turn listening. Approve the transcript and JARVIS will run the command, speak the reply, and listen again. Select **Voice Chat: On** to stop.
- Voice Chat waits while a transcript is under review, an AI reply is pending, or audio playback is active. Google transcription needs internet. Local Whisper needs its optional package and a one-time model download.
- Set `JARVIS_STT_PROVIDER=whisper` to use optional faster-whisper for local transcription; install `faster-whisper` separately and set `JARVIS_WHISPER_MODEL` if you want a different model (default `base`). The first model load may need an internet download; subsequent transcription runs locally. Set `JARVIS_STT_PROVIDER=google` to use the default cloud recognizer. `voice sensitivity low|normal|high` adjusts microphone input sensitivity.
- Voice commands show a transcript review dialog before JARVIS runs them; declining discards the recognized command.
- Conversation history and memories remain in local `jarvis_data/jarvis.sqlite3` and are not uploaded to GitHub. Do not store passwords or API keys in memory.

## Automatic memory evolution, API key pools, and free-form prompts

JARVIS accepts ordinary typed questions and requests in the chat input; unrecognized safe commands are sent to the configured AI providers. Local action commands remain allow-listed and sensitive operations keep their existing confirmation/permission checks. Do not paste API keys into the chat input.

- **Automatic memory evolution:** high-confidence explicit statements such as "I prefer dark mode", "My name is ...", "I'm building ...", and "I use ..." can update a local SQLite memory. The learner intentionally skips questions, general conversation, secrets/credentials, and sensitive personal topics. Learning can be controlled with `memory auto status`, `memory auto off`, and `memory auto on`. Review/remove entries with `memories` and `forget memory <id>`. Data remains local.
- **Live API health:** `api status` or `api check` makes an authenticated test request for each configured Groq and Gemini key. Reports distinguish valid, invalid, permission/connection failure, rate limiting, and missing credentials. Values are always masked; key contents are never printed.
- **Key precedence:** process environment values take priority over the same variables in `.env`. File and environment keys are tried before the saved JSON pool and single keys. `GOOGLE_API_KEY` is accepted for Gemini. To replace a single saved key, open **Settings → API Management**.
- **Gemini model:** the default chat model is `gemini-3.5-flash-lite`. Older configurations that specify `gemini-2.5-flash` use its replacement automatically.
- **Multiple API keys per provider:** no application-level key-count limit is imposed. Add `GROQ_API_KEY_2`, `GROQ_API_KEY_3`, etc. and corresponding `GEMINI_API_KEY_2` variables in your local ignored `.env`, or use `"api_keys": {"groq": ["key1", "key2"], "gemini": ["key1", "key2"]}` in ignored local `config/api_keys.json`. Single-key legacy fields continue to work. JARVIS tries the preferred chat provider’s key pool before falling back to the other provider.
- **API commands:** `api keys` lists per-provider key counts without showing secrets; `api status` checks every configured key live.

Health status requires internet access and makes a real request to each service. A valid key does not guarantee unlimited provider quotas, free usage, model access, or permission for every endpoint. Providers are only supported where JARVIS has an adapter; this is not a generic adapter for arbitrary API vendors.

## Auto-update configuration
The updater settings are in `update_config.json`:
- `enabled`: turn automatic updates on/off.
- `repository`: GitHub repository in `owner/name` format.
- `branch`: branch to update from (normally `main`).
- `git_executable`: optional full path to `git.exe` if Git is not on PATH.
- `watch_interval_seconds`: interval for watch mode (minimum 60 seconds).\n- `local_changes_policy`: `stash_restore` (default) temporarily stashes tracked and untracked edits, updates with fast-forward only, then restores them; `skip` stops if local edits exist.

The updater now searches PATH and common Git for Windows installation folders for `git.exe`. If Git is installed in a custom location, set `git_executable` in `update_config.json`, for example:
```json
{
  "enabled": true,
  "repository": "sajinstalin01/Jarvis-ai",
  "branch": "main",
  "git_executable": "C:\\Program Files\\Git\\cmd\\git.exe",
  "watch_interval_seconds": 300
}
```
Keep the JSON valid and use doubled backslashes in Windows paths. If Git is not installed, install Git for Windows first. Run `python auto_update.py` for one check or `python auto_update.py --watch` to keep checking. The updater only fast-forward pulls. When local edits exist and `local_changes_policy` is `stash_restore`, it first saves tracked and untracked edits to a named Git stash, updates, and then restores those edits. If restoration conflicts, it keeps the stash as a backup and tells you to resolve the conflict; it never intentionally discards those edits. Set `local_changes_policy` to `skip` if you prefer manual handling. Restart JARVIS after an update to load changed Python code. The Windows launcher invokes the updater even if `git` is not on PATH, so it can show a helpful setup message.

## Project files
- `jarvis.py` — unified application, animated HUD, voice, AI, app launcher and local PC controls.
- `font_manager.py` — user-owned font collection, import/remove, persistent choice and Appearance menu.
- `open_command.py` — safe parser for named websites, website queries, and app-opening syntax.
- `custom_fonts/` — local storage for imported TTF/OTF/TTC fonts; font binaries are git-ignored.
- `jarvis_control.py` — small, explicit local PC-control actions.
- `jarvis_remote.py` — authenticated allow-listed remote API.
- `auto_update.py` — safe updater/watcher.
- `requirements.txt`, `.env.example`, `.gitignore` — dependencies/config.
- `run_windows.bat`, `run_linux_mac.sh` — setup, update and launch.
- `.github/workflows/python-check.yml` — CI syntax check.

**Notes:** Third-party apps are launched through exact/unique Start Menu shortcuts or registered Windows app IDs. JARVIS never executes arbitrary shell commands. Installed-app discovery shows registered display names only; it does not read private chats, contacts, or arbitrary file contents.

## New assistant modules

- **Navigation windows:** PC Monitor, Memory & History, Reminders, Workflows and Developer Mode are available from the sidebar.
- **AI health monitor:** checks configured Groq and Gemini credentials at startup in background threads. Key values are never printed. A network failure is reported separately from a clearly recognized invalid-key response.
- **Optional wake-word listening:** enable **Wake Word** under **Controls** to listen for “Hey Jarvis” locally. See the [voice setup steps](#hey-jarvis-wake-word).
- **Live PC metrics:** CPU, RAM, disk usage and cumulative network transfer via `psutil`. Battery and temperature sensors appear only when the OS/hardware exposes them.
- **Persistent local memory and history:** messages, saved memories, reminders and workflows use SQLite in `jarvis_data/jarvis.sqlite3`. This directory is ignored by Git and data stays on this computer unless you manually share it. Use the Memory & History window to search, save memories and clear chat history; saved memories are kept when history is cleared.
- **Project citations:** after `project index <name>`, explicitly enable `project context on` to include matching excerpts from the selected project in AI requests. Responses can cite the local source path and line. This sharing is disabled by default and can be turned off with `project context off`.
- **Reminders:** `remind me in 10 minutes to stretch`, `remind me daily to review tasks`, `remind me weekly to back up`, `remind me monthly to check bills`, `reminders`, `snooze reminder 1 for 15 minutes`, and `cancel reminder 1`. Snooze accepts 1 minute through 7 days. JARVIS must be running to show a reminder notification.
- **Safe workflows:** `workflow save morning: launch chrome; open gmail`, `workflow list`, `workflow run morning`, and `workflow delete morning`. Only allow-listed launch/open/search command types can be saved, arbitrary URLs and shell commands are rejected, and running a workflow requires confirmation.
- **Developer mode:** `dev diagnostics` and `dev git status` report project syntax, Git status and latest commit. `dev test` runs the local unit tests. It does not execute arbitrary commands.
- **Tests:** run `python -m unittest discover -s tests -v`. GitHub Actions compiles Python files and runs the service tests.

### New commands

```text
remember I prefer dark mode
memories
memories dark
forget memory 1
history Gemini
remind me in 10 minutes to stretch
remind me daily to review tasks
reminders
delete reminder 1
workflow save morning: launch chrome; open gmail
workflow list
workflow run morning
workflow delete morning
dev diagnostics
dev git status
dev test
```

**Privacy and limitations:** Local conversation history and saved memories are stored unencrypted in the local SQLite database. Do not save passwords, API keys or other secrets as memories. Wake detection runs locally. Command transcription uses Google by default and supports local Whisper. Metrics such as temperature are not available on every computer.


## New PyQt6 holographic HUD

The active `jarvis.py` entry point now launches the supplied `ui.py` interface rather than the former CustomTkinter dashboard. The previous dashboard is retained as `jarvis_legacy.py` only as a compatibility source for its allow-listed app-launch and calculator helpers; it is not the active UI.

### First run
1. Update the repository and install dependencies: `python -m pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` if needed, then add `GROQ_API_KEY` and/or `GEMINI_API_KEY`.
3. Start the application with `python jarvis.py`. If no API key is configured, the HUD opens its Gemini setup overlay.
4. UI preferences are saved locally in `config/ui_settings.json`; API setup is stored locally in `config/api_keys.json`. Do not commit either file with real keys.

### Integration notes
- The uploaded HUD is `ui.py`; `jarvis.py` connects its chat callbacks to the existing Groq/Gemini client, SQLite conversation history and memory, app-launch helpers, reminders, system metrics and allow-listed PC actions.
- The HUD uses compatibility modules under `memory/`, `core/` and `providers/` for optional settings panels. The provider pipeline editor remains a compatibility shell; actual AI chat uses the existing Groq-first, Gemini-fallback implementation in `jarvis_ai.py`.
- Push-to-talk and optional wake-word activation share the SpeechRecognition/PyAudio microphone stack.
- The remote API binds to loopback by default and supports status, lock and allow-listed app launch. Do not expose it to the public internet.
- PyQt6 Multimedia may be unavailable on stripped-down installations; the HUD handles that as an optional video feature.


## Advanced Feature Pack

Enter the command "features" in JARVIS chat for the complete command list.

- Vision: "vision screenshot", "vision ocr [image-path]". OCR requires optional Pillow, pytesseract and the Tesseract system application.
- Smart file intelligence: "files index <folder>", "files search <words>", "files summarize <file>". Search is local keyword ranking, not embedding-based semantic search.
- Network intelligence: "network inspect", "network diagnose"; basic DNS/interface checks only, no port scanning.
- Developer workbench: "dev check [file.py]", "dev test [folder]".
- Knowledge graph: "graph add <source> -> <relation> -> <target>", "graph search <words>" stored locally.
- Security center: "security audit" checks ignore rules and scans tracked text for likely secret patterns without printing values.
- Workflow studio: "workflow studio add <name>: time; calculate 2 + 2", "workflow studio list", "workflow studio run <name>". Current workflow runner supports validated read-only steps; no drag-and-drop canvas yet.
- Plugin SDK: "plugins list", "plugins validate"; manifests are validated but untrusted Python is never auto-executed.
- Multi-agent review: "agent mission <task>" requests planner, risk-reviewer and verifier perspectives from the configured AI provider. It makes multiple AI requests and is advisory only. "agent plan <task>" is local-only.
- Local model hub: "models status", "models hardware", "models pull <model>" uses Ollama at localhost:11434. Pulling can download gigabytes and only occurs after explicit command.
- Document/data analyst: "analyze <csv/json/file>" provides numeric CSV summaries, JSON structure and supported text extraction. PDF/DOCX requires optional pypdf/python-docx.
- Clipboard: "clipboard read" reads once; optional pyperclip required. No background clipboard monitor.
- Project context registry: "project add <name>: <folder>", "projects", "project use <name>". Active project is registered locally but is not yet injected into every AI prompt.
- Universal search: "find <words>" searches repo names, registered projects and indexed files.
- Backup/recovery: "backup create", "backup status", "backup restore stage <zip>". Backups exclude secrets/local databases; restore extracts to staging and never overwrites live files automatically.
- Performance profiler: "profile report" shows timings for instrumented operations.
- The `companion status` command explains how to pair the native Android app or a phone browser with the desktop. [Remote access setup](docs/HOLOGRAPHIC_HUD.md#phone-companion-setup)
- Proactive context: "proactive on/off/status/check" optionally queries the active window if pygetwindow is installed. No continuous monitoring.
- Desktop agent: "agent plan" and "agent approve:" provide planning and a small read-only action allow-list; unrestricted mouse/keyboard automation remains disabled pending a platform-specific approval layer.
- Natural voice: existing turn-based voice remains; this feature pack does not claim full-duplex streaming speech.

All feature databases and registries stay under the ignored local jarvis_data folder. Optional dependencies are not required for standard startup.

## Permission-gated PC operator

On a fresh Windows installation, JARVIS enables desktop input, window control, system settings and system power in its local preferences. You can revoke each capability. With window control enabled, focus, placement and resizing run directly. Closing a window requires confirmation.

Grant only the capabilities you need:
- `grant permission desktop input` — mouse, foreground typing, scrolling, dragging and a restricted keyboard/hotkey allow-list.
- `grant permission window control` — focus, minimize, maximize, restore and close a visible window by title.
- `grant permission system settings` — open Wi-Fi, Bluetooth, display, sound, brightness or power settings; adjust volume with media keys.
- `grant permission system power` — confirmed Windows shutdown/restart (10-second delay), sleep or logout.
- `permissions` / `revoke permission system power` — inspect or disable capabilities.

Examples: `pc metrics`, `pc windows`, `pc monitors`, `pc window focus Chrome`, `pc window minimize Notepad`, `pc window move Chrome 0 0 1280 800`, `pc mouse click 500 300`, `pc mouse scroll 4`, `pc mouse drag 100 100 400 300`, `pc keyboard type Hello there`, `pc keyboard hotkey ctrl+c`, `pc keyboard press tab`, `pc settings wifi`, `pc settings bluetooth`, `pc volume up`, `pc power sleep`, `pc control help`.

Install optional dependencies with `python -m pip install -r requirements.txt`. Mouse/keyboard commands use PyAutoGUI's failsafe; moving the pointer to a screen corner can abort an action. GPU telemetry uses `nvidia-smi` if available; display enumeration uses screeninfo. Settings pages open for the user to change manually rather than being silently toggled. Native window management and power controls are Windows-only in this release. JARVIS does not read passwords or private app contents and is not unrestricted unattended remote-control software.

## Permission-gated PC operator

See the PC operator permissions above for the current defaults and confirmation behavior.

Grant only the capabilities you need: `grant permission desktop input`, `grant permission window control`, `grant permission system settings`, or `grant permission system power`. Use `permissions` to inspect access and `revoke permission system power` to disable power actions.

Examples: `pc metrics`, `pc windows`, `pc monitors`, `pc window focus Chrome`, `pc window minimize Notepad`, `pc mouse click 500 300`, `pc mouse scroll 4`, `pc mouse drag 100 100 400 300`, `pc keyboard type Hello there`, `pc keyboard hotkey ctrl+c`, `pc keyboard press tab`, `pc settings wifi`, `pc settings bluetooth`, `pc volume up`, `pc power sleep`, `pc control help`.

Install optional dependencies with `python -m pip install -r requirements.txt`. PyAutoGUI uses its failsafe; moving the pointer to a screen corner can abort an action. GPU telemetry uses `nvidia-smi` if available; display enumeration uses screeninfo. Settings pages open for the user to change manually. Native window management and power controls are Windows-only in this release. JARVIS does not read passwords or private app contents and is not unrestricted unattended remote-control software.

## Expanded PC operator controls

**File Manager → Manage files** creates files and folders, renames items, copies or moves them between folders or drives, and sends selected items to the Recycle Bin after confirmation. The same actions accept voice or typed commands. Try `show my drives`, `open drive D`, `create folder Projects in Documents`, or `copy file "D:\Work\notes.txt" to Downloads`. Windows handles transfers under your signed-in account. [File command examples](docs/FILE_MANAGER.md)

In **PC Control → Windows Settings catalog**, select a page and choose **Read switches**. JARVIS lists the names and current states that Windows exposes. Select an available switch and choose **Turn on** or **Turn off**. Voice and text also accept `list switches in Bluetooth` and `set Windows setting Night light to on in Display`. Windows build, hardware, display language and organization policies affect which controls are available.

Use `pc windows` to see window titles. JARVIS prefers an exact title and accepts a partial title when it identifies one window. For example, `pc window focus Jarvis-ai — Visual Studio Code` can bring the repository's editor to the front. Placement accepts negative coordinates and wide multi-monitor layouts. The requested rectangle must overlap the Windows virtual desktop.

New commands: `pc volume set 50`, `pc brightness set 60`, `pc power plan balanced`, `pc power plan high performance`, `pc power plan power saver`, `pc window switch Chrome`, and `pc window monitor Chrome 2`. Use `pc monitors` to list display numbers first. Natural-language aliases include “set volume to 45 percent”, “show open windows”, and “switch power plan to balanced”.

Volume level control uses the optional Windows-only `pycaw` package. Brightness uses Windows WMI and only works with compatible monitors. Power-plan switching uses Windows `powercfg`. Use Windows Settings to open Wi-Fi and Bluetooth pages or read their available switches. Named switch changes require confirmation. Moving a window between displays uses the window-control permission.

## JARVIS persona and natural-language routing

The AI prompt now uses a calm, polished British-butler style, addresses the user as **Sir** by default, keeps replies concise, and requires honest action reporting. Clear natural-language requests are mapped to existing local commands before AI chat, including requests to check PC status, take a screenshot, lock the PC, open/launch an app, search, calculate, list tasks/reminders, and mark or remove a task. These aliases reuse existing permissions and safety checks; they do not add arbitrary shell execution or unrestricted computer access.

Examples:
- “Jarvis, check my PC” → `pc status`
- “Could you open Chrome for me?” → `open chrome`
- “Jarvis, show my tasks” → `tasks list`
- “Mark task 3 as complete” → `tasks done 3`
- “Jarvis, search for Python tutorials” → `search Python tutorials`

Irreversible system actions, deleting files, sending messages, installing software, and changing critical settings must remain confirmation-gated. The router is intentionally conservative: unclear requests fall back to normal AI conversation instead of guessing.
## Secure Device Ecosystem — Phase 1

- PC-control capability flags for desktop input, window control, system settings and system power default to enabled in JARVIS. Existing explicit local revocations are respected; this does not bypass Windows/UAC or device privacy permissions.
- Low-risk, reversible commands such as window focus/minimize/maximize/restore, moving a window, mouse movement/scroll, opening Settings, and volume/brightness/power-plan adjustments do not require a separate confirmation prompt after the user requests them.
- Mouse clicks, dragging, typing, hotkeys/key presses, closing windows and system power actions remain confirmation-gated. Message sending/call placement and unrestricted shell execution are not enabled.
- Audio waveform, avatar-glance, speech-viseme and phone-connected UI updates are relayed with queued Qt signals to the GUI thread. App-control confirmation dialogs fail closed if reached from a worker thread.
- Next phases: capability-scoped device pairing, authenticated remote actions, revocation/audit controls, and verified multi-step workflows. Remote access remains loopback-only by default.

- Permission defaults do not erase a user's saved revocation in the local permission file. Use the app's permissions command to inspect status; grant commands are not needed for the four PC-control capabilities on a fresh/default configuration.


## Smart-home, Alexa, voice tasks and system watch

- **Home Assistant device bridge:** set `HOME_ASSISTANT_URL` and `HOME_ASSISTANT_TOKEN` in the process environment. JARVIS can list/search Home Assistant entities and issue allow-listed light, switch, fan, climate, cover, media-player, scene and script actions. Every state-changing device action requires a confirmation. Use HTTPS for remote Home Assistant servers; do not paste tokens into chat or commit them.
- **Alexa support:** connect Alexa to Home Assistant using Home Assistant's Alexa Smart Home integration (Home Assistant Cloud or its documented manual skill setup), expose only selected entities, then discover them in the Alexa app. Alexa routines can invoke Home Assistant scripts/webhooks that JARVIS can also control. This is an integration path, not a claim that JARVIS directly controls every Alexa product or bypasses Amazon account linking.
- **Voice task/project organization:** use natural commands such as “add task prepare release”, “show my tasks”, “mark task 3 done”, “show my projects”, and “switch to project Jarvis”. Existing local tasks and project registry remain stored locally.
- **System watch:** `monitor on`, `monitor snapshot`, `monitor history`, `monitor alerts`, `monitor off`. When enabled, a GUI-thread timer records CPU, RAM, disk and network counters locally and reports high CPU/RAM or low disk space. Monitoring is off by default. It does not record screens, keystrokes, private app contents, microphone audio or clipboard contents.
- **Desktop thread safety:** monitoring callbacks and voice callbacks are marshalled through Qt-owned objects/signals; keep all QWidget creation, reparenting and updates on the GUI thread. Windows UAC, accessibility settings and hardware/driver limitations still apply.


## Voice reliability and JARVIS speech profile

- Microphone selection supports `JARVIS_MIC_DEVICE` as a device index or unique name fragment; unset means the operating-system default. Use `JARVIS_MIC_SAMPLE_RATE` only when a specific device needs a fixed rate.
- Push-to-talk prevents overlapping microphone sessions, calibrates ambient noise, and reports device/recognition errors instead of silently swallowing them.
- Speech output uses a single dedicated owner thread. The pyttsx3 engine is initialized and used on that same thread, avoiding the common Windows SAPI/COM cross-thread failure.
- Optional voice tuning: `JARVIS_TTS_VOICE` selects an installed system voice by name/id fragment and `JARVIS_TTS_RATE` sets speech rate (125–210). The default is a calm, measured, confident assistant delivery; it does not clone a real actor's voice.
- Brahma Echo was reviewed as an upstream feature reference. JARVIS retains its own implementation, naming, safety gates, and architecture; no Brahma branding or unrelated upstream application code is imported.


## On-demand foreground-window awareness

JARVIS can identify the active window and (on Windows) its process name with `pc foreground`. Natural-language requests such as “what window is active?” use the same local helper. Foreground context is added to AI context only when the user's question explicitly refers to the current/active window. It does not continuously capture screenshots, keystrokes, clipboard data, or app contents.


## Jarvis-Ai: local visual navigation and stability

Use `visual help`, `visual windows`, `visual preview <window> | click <label>`, `visual inspect <exact window title>`, or a confirmed multi-step `visual run <window> | click <label> | expect <label>` command on Windows. See [the stability and visual navigation guide](docs/MARK_VII_STABILITY.md) for prerequisites, safeguards and known limitations.
