# JARVIS Repository Audit

## Scope and method

This report records a recursive inventory of tracked repository files and a static cross-module review of the launch path, UI integration points, configuration APIs, optional feature facades, requirements, and regression tests. Findings are limited to what can be established from source inspection. GitHub Actions is used for compile/test validation; live API credentials, Windows GUI behavior, audio hardware, and device-specific runtime behavior are not represented as tested unless a test explicitly covers them.

The audit preserves the existing entry point and feature code. It makes targeted fixes and adds regression tests rather than rewriting subsystems.

## Confirmed fixes in this audit branch

1. **PyQt6 startup diagnostics** — error details join with actual newline characters so installation and DLL guidance is readable instead of printing literal `\\n`.
   [`jarvis.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis.py)

2. **WhatsApp number formatting** — `open_number_chat` strips non-digit characters with the intended regular expression before building a `wa.me` URL, so inputs such as `+91 (98765) 43210` normalize correctly.
   [`whatsapp_control.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/whatsapp_control.py) · [regression tests](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_whatsapp_control.py)

3. **HUD avatar dependency** — `numpy` is declared in `requirements.txt`, matching the `core.avatar` / `core.avatar_mesh` imports. Without it the guarded import silently suppresses the avatar and the HUD falls back to the core visualization.
   [`requirements.txt`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/requirements.txt) · [`core/avatar.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/avatar.py) · [`core/avatar_mesh.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/avatar_mesh.py)

4. **Provider settings argument mismatch** — the UI now passes `providers=` and `sidecar_provider=`, which are the names accepted by `memory.config_manager.save_providers`, instead of storing these values under unrelated keyword keys.
   [`ui.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/ui.py) · [`memory/config_manager.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/memory/config_manager.py)

5. **Wake-word setup facade mismatch** — `core.wake_word` lazily delegates to the existing optional implementation and accepts the `logger=` callback used by the HUD, while retaining the older positional progress callback API.
   [`core/wake_word.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/wake_word.py) · [`core/mark_lvi_wake_word.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/mark_lvi_wake_word.py) · [regression tests](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_wake_word_facade.py)

## Desktop integration update

- Wake-word detection and turn-by-turn Voice Chat now share the active microphone worker and command review.
- Engine settings select the transcription engine, chat provider order and playback voice. The optional Gemini Studio path falls back to the system voice.
- Plugins expose settings and supported read-only commands through JSON manifests. Quick Status is bundled as an example.
- Audio Devices opens the selected microphone or speaker and can adjust supported Windows speaker volume.
- Feature databases close their SQLite connections after each transaction, including on Windows.

## Regression validation

The workflow runs Python compilation and the unittest suite on Python 3.11. Added tests cover formatted WhatsApp numbers, encoded draft text, invalid-number rejection, and the wake-word facade's expected callback signature. A passing CI run validates the paths covered by those automated checks; it does not substitute for Windows GUI/audio checks or live API tests.

Workflow: [`.github/workflows/python-check.yml`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/.github/workflows/python-check.yml)

## Tracked-file inventory

The links below provide direct access to every file in the recursive Git tree inventoried for this audit, including the added regression tests and this report (links target `main` so they remain stable after merge).


### .github
- [`.github/workflows/python-check.yml`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/.github/workflows/python-check.yml)

### core
- [`core/__init__.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/__init__.py)
- [`core/action_loader.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/action_loader.py)
- [`core/appidentity.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/appidentity.py)
- [`core/audio_devices.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/audio_devices.py)
- [`core/avatar.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/avatar.py)
- [`core/avatar_mesh.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/avatar_mesh.py)
- [`core/confirm.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/confirm.py)
- [`core/echo.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/echo.py)
- [`core/gemini.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/gemini.py)
- [`core/hotkey.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/hotkey.py)
- [`core/installer.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/installer.py)
- [`core/lazyimport.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/lazyimport.py)
- [`core/llm_client.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/llm_client.py)
- [`core/mark_lvi_audio_devices.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/mark_lvi_audio_devices.py)
- [`core/mark_lvi_confirm.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/mark_lvi_confirm.py)
- [`core/mark_lvi_hotkey.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/mark_lvi_hotkey.py)
- [`core/mark_lvi_wake_word.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/mark_lvi_wake_word.py)
- [`core/outcome.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/outcome.py)
- [`core/platform_support.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/platform_support.py)
- [`core/plugin_loader.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/plugin_loader.py)
- [`core/prompt.txt`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/prompt.txt)
- [`core/stt.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/stt.py)
- [`core/tts.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/tts.py)
- [`core/undo.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/undo.py)
- [`core/viseme.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/viseme.py)
- [`core/wake_word.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/core/wake_word.py)

### custom_fonts
- [`custom_fonts/.gitkeep`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/custom_fonts/.gitkeep)
- [`custom_fonts/README.md`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/custom_fonts/README.md)

### memory
- [`memory/__init__.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/memory/__init__.py)
- [`memory/config_manager.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/memory/config_manager.py)
- [`memory/memory_manager.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/memory/memory_manager.py)

### providers
- [`providers/__init__.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/providers/__init__.py)
- [`providers/registry.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/providers/registry.py)

### Root files
- [`.env.example`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/.env.example)
- [`.gitignore`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/.gitignore)
- [`CODE_AUDIT.md`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/CODE_AUDIT.md)
- [`LICENSE`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/LICENSE)
- [`README.md`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/README.md)
- [`app_control.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/app_control.py)
- [`app_control_manager.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/app_control_manager.py)
- [`app_permissions.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/app_permissions.py)
- [`auto_update.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/auto_update.py)
- [`font_manager.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/font_manager.py)
- [`jarvis.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis.py)
- [`jarvis_ai.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis_ai.py)
- [`jarvis_control.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis_control.py)
- [`jarvis_legacy.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis_legacy.py)
- [`jarvis_remote.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis_remote.py)
- [`jarvis_services.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/jarvis_services.py)
- [`open_command.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/open_command.py)
- [`requirements.txt`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/requirements.txt)
- [`run_linux_mac.sh`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/run_linux_mac.sh)
- [`run_windows.bat`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/run_windows.bat)
- [`ui.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/ui.py)
- [`ui_theme.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/ui_theme.py)
- [`update_config.json`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/update_config.json)
- [`voice_control.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/voice_control.py)
- [`whatsapp_control.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/whatsapp_control.py)

### tests
- [`tests/test_app_control_wiring.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_app_control_wiring.py)
- [`tests/test_app_launcher.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_app_launcher.py)
- [`tests/test_app_permissions.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_app_permissions.py)
- [`tests/test_font_manager.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_font_manager.py)
- [`tests/test_jarvis_ai.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_jarvis_ai.py)
- [`tests/test_jarvis_remote.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_jarvis_remote.py)
- [`tests/test_jarvis_services.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_jarvis_services.py)
- [`tests/test_open_command.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_open_command.py)
- [`tests/test_ui_compat.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_ui_compat.py)
- [`tests/test_ui_theme.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_ui_theme.py)
- [`tests/test_ui_theme_integration.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_ui_theme_integration.py)
- [`tests/test_wake_word_facade.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_wake_word_facade.py)
- [`tests/test_whatsapp_control.py`](https://github.com/sajinstalin01/Jarvis-ai/blob/main/tests/test_whatsapp_control.py)



## Follow-up feature additions

- Added `core/api_key_manager.py` for unlimited configured key pools for the currently integrated Groq and Gemini providers, masked live health checks, and safe status classifications.
- Updated `jarvis_ai.py` to try each Groq key and then each Gemini fallback key while keeping the existing single-key call signature.
- Added `memory/evolution.py` for opt-in-toggleable, local, narrow automatic memory updates based on explicit user statements; credentials and sensitive topics are excluded.
- Wired `api status`, `api check`, `api keys`, and `memory auto on|off|status` into the active bridge. Preserved existing API configuration during first-run setup and kept provider key-pool selection limited to Groq and Gemini.
- Added regression tests for key pool loading/masking/status and memory extraction/toggle behavior. CI is still required to verify the commit.


## Integration removal

The ElevenLabs cloud integration has been removed from the active JARVIS bridge, API-key provider registry, speech-recognition path, optional TTS engine factory, environment template, and tests. Local speech output and Google speech recognition remain. `README.md` was intentionally left unchanged at the user's request.

## Latest regression review — 2026-11-23

- **Home Assistant validation test aligned with implementation:** malformed entity IDs are distinguished from syntactically valid but unsupported domains. Unsupported domains are rejected before any request or confirmation, and service names remain allow-listed.
- **File transfer tests aligned with the safety contract:** move and rename are preview-only until the explicit `fm transfer confirm` command. Tests now assert that source/destination state is unchanged before confirmation and verify the final transfer afterward.
- **Qt thread-boundary review:** all remaining `QWidget.setParent` calls in `ui.py` are guarded by an owning-thread comparison. Worker-originated HUD updates use queued Qt signals. A source-level regression test covers these boundaries; a Windows interactive GUI smoke test is still required to validate runtime behavior on the target desktop.
- **Permission model:** desktop input, window control, system settings and system power are enabled by default in the JARVIS permission store. This is an application-level default, not a Windows UAC or OS privilege grant. Destructive/meaningful actions continue to use action-specific confirmation; Windows may still display its own elevation or privacy prompts.

## Startup and crash review

- Reproduced startup errors with non-object identity settings, invalid saved names, damaged font settings, and malformed provider settings. JARVIS now opens with valid settings and defaults for the damaged values. Local identity and API settings also accept JSON with a Unicode byte-order mark.
- Reproduced a failed launch with damaged SQLite databases. Affected services now open a temporary session database and report the failure. Existing database files stay in their original locations. The startup regression test checks that their contents are unchanged.
- Fixed the launch path that exited after a successful PyQt6 repair. Packaged builds report an installation error if Qt is unavailable. The Windows launcher returns the application’s exit code.
- Moved periodic system monitoring off the GUI thread. Network counters can be unavailable while the other metrics continue to update. Failed permission writes keep the last active settings.
- The GitHub Actions test job now installs the declared dependencies. A Windows offscreen test exercised the actual launch and shutdown sequence with damaged local data.
