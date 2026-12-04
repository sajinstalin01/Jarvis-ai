# JARVIS desktop task development branch

## Install and start on Windows

From the checked-out development branch, run:

```powershell
.\install.bat
.\start_jarvis.bat
```

**diagnostics.bat** checks installed Python packages and runs the test suite. **update.bat** updates from the branch configured in **update_config.json** and installs dependencies. The updater checks the configured GitHub repository and fast-forwards to the exact commit it inspected. Set `require_signed_commit` to `true` to make Git signature verification mandatory for new updates. The existing stash and restore policy preserves local edits. The updater configuration defaults to `main`. Use **start_jarvis.bat** to test this branch without changing the updater settings.

**build_exe.bat** builds a local Windows folder distribution with PyInstaller 6 after you install it in the JARVIS environment. The package command uses the normal **jarvis.py** entry point and bundles tracked HUD and plugin assets. The separate Windows report console uses a source-install Python interpreter.

## Run a task

- Say “Open Chrome, search for Python tutorials, then reduce my volume to 30 percent.” JARVIS checks the sequence before running it. Supported steps are opening installed apps and known sites, web searches, speaker volume, a system report, and a weather report from the current observation.
- An app or browser handoff means Windows or the browser accepted the request. A verified volume result includes the level Windows returned. Unsupported sequences are shown before any steps run. For example, selecting the best search result still requires the browser user to choose it.
- **Wait** pauses before the next step and **Resume** continues. **Emergency stop** cancels queued work and stops speech. A desktop action that has already reached Windows may still complete.
- Open **Automation → Task Console** to read reports. **HUD appearance → Open Task Console for new requests** controls automatic display. Select a completed item and click **Open result in Windows console** to show it in a separate read-only report window. Enable **Open each completed report in a Windows console** to open those report windows automatically. “Broadcast weather” reads the configured weather observation and records its report.
- “Open my project” opens the active registered project folder. Windows app discovery also looks at desktop shortcuts and Windows App Paths entries.

## Control Windows

- In **PC Control → Mouse and keyboard**, enter desktop coordinates to move, left/right/middle-click, double-click, or scroll vertically or horizontally. Other displays can have negative coordinates. Command examples include **Right click at 500, 400**, **Scroll left 3**, and **Cursor position**.
- Open the **On-screen keyboard** or choose an exact window and optionally an edit field label to append text in the background. Use the **Enable typing** button to grant the capability. Command form is **pc keyboard background Window title | text**. Add **:: Field label** after the window title for a specific field. Background typing depends on the app exposing a writable Windows accessibility control. [Windows UI Automation value controls](https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationvaluepattern-setvalue)
- **Task Manager** lists visible apps and background processes. Select a row to end, suspend, or resume that process, or open Windows Task Manager. Enable process controls from the panel first. JARVIS verifies the process identity and Windows critical status before applying the action. [Windows critical-process check](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-isprocesscritical)
- **Hardware devices** lists the Plug and Play hardware Windows sees. Select one device, choose **Enable** or **Disable**, and approve the action. Devices that Windows or the driver protects may reject the change. **Date and time** adjusts the Windows local clock. You can also type **pc clock set 2026-12-05 18:30** or **Set the system clock to 6:30 PM**. Turn on the relevant capability with **Enable controls**. Windows can ask for administrator approval for each device or clock change and can automatically resynchronize the clock afterward. [PnPUtil syntax](https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/pnputil-command-syntax) · [Windows Set-Date](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/set-date)
- **Tools → Internet speed** runs a short Cloudflare transfer without an API key. It uses 5 MB down and 1 MB up and shows approximate Mbps and HTTP response time. **Current network activity** measures the PC's current traffic using local counters. [Cloudflare speed test](https://github.com/cloudflare/speedtest)
- In **Task Console**, clear **Show automatically for new tasks** to keep it closed and retain reports. You can also say or type **Task Console off**, **Task Console on**, or **Show Task Console**.
- Say **Jarvis, pause speech**, **Jarvis, resume speech**, or **Jarvis, stop** during a reply with the always-on mic or wake listening enabled. **Desktop & Branding** controls whether these phrases are recognized during playback. Voice interruption depends on microphone and recognition latency. **Esc** stops speech. **F8** stops pending work and speech, and **F9** toggles pause in JARVIS. **Ctrl+Alt+F8/F9** work across Windows when registration succeeds.

## Configure voice and local chat

- **Desktop & Branding → Follow-up listening after wake** controls the time for a second request after **Hey Jarvis**. Set it to zero for single-request wake mode. Speech playback pauses capture. **Stop listening** pauses background capture until you use the microphone or re-enable listening.
- Add your ElevenLabs key in **Settings → API Management**. Give the key **Voices Read** access to list your voices and **Text to Speech** access to synthesize audio. Use **Engine & Voice → Load voices and models** to see the voices and speech models ElevenLabs returns for the configured keys. Choose a voice from the list, paste a voice ID or an official voice link, or select **Automatic voice**. Run **Test ElevenLabs speech** to check the selected voice and model directly. Pick **ElevenLabs** under **Speech playback**, use **Preview voice** to listen, then save. Automatic playback tries ElevenLabs, Gemini, then system speech. [Voice catalog](https://elevenlabs.io/docs/api-reference/voices/search) · [Speech models](https://elevenlabs.io/docs/api-reference/models/list) · [ElevenLabs default voices](https://elevenlabs.io/docs/help-center/product/voices/my-voices/how-do-i-access-eleven-labs-default-voices)
- Gemini speech continues through supported models when it encounters an unavailable model, an empty response, or a temporary provider failure. [Google speech generation guide](https://ai.google.dev/gemini-api/docs/speech-generation)
- To chat with a local model, start Ollama, download a model, and set **AI replies** to **Ollama (local chat)** in **Engine & Voice**. Enter the exact name from `ollama list`. JARVIS uses the local service and streams its replies. [Ollama chat API](https://docs.ollama.com/api/chat)

## Search contacts and compose in WhatsApp

1. Type or say **Open WhatsApp**. Sign in to WhatsApp if prompted. Enter a name in the JARVIS panel and click **Search WhatsApp**, or say **Search WhatsApp for Alex**. JARVIS fills the native Windows search field when the foreground WhatsApp app exposes it through Windows accessibility. Otherwise, use **Copy contact** and paste the name into the app or WhatsApp Web search box.
2. To add a draft, first enable **Prepare message drafts** in JARVIS permissions with `grant permission prepare message drafts`. Type into the panel or say **Draft message I’ll be there at six**. You can also say **Open WhatsApp and search contact Alex and draft message “I’ll be there at six.”**
3. Select the matching contact in WhatsApp and paste the draft with **Copy draft**. If you know the exact international number, type it with a leading `+` or say **Select contact number plus …** followed by the country code and digits. Click or say **Open selected chat** and confirm. The link includes the draft when one is present. Review the recipient and press **Send** in WhatsApp. [WhatsApp Click to Chat](https://faq.whatsapp.com/5913398998672934/)

## Read visible text

“Read what is on my screen” performs one local OCR capture. Install the Python `pytesseract` package in the JARVIS environment and make the Tesseract executable available on PATH. The text goes to the Task Console and to the display panel. A spoken request can read a short excerpt aloud. Screen text is treated as report data and stays outside chat context.

## Scope and verification

This branch extends the current HUD and existing feature backends. Full browser result evaluation, a visual click engine, camera gestures, custom wake models, and additional speech providers remain separate work. Windows hardware, live provider keys, the optional OCR executable, and packaged installation require verification on the intended machine.
