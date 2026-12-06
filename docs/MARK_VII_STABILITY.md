# Jarvis-Ai — stability and local visual navigation

This is an incremental upgrade, not a replacement of the existing HUD, AI,
voice, remote companion, workflows, or permission system.

## Commands (Windows)
Open the desired application first. Use its exact window title (from the existing
window-list command). Then try:

- `visual help`
- `visual windows`
- `visual preview Calculator | click <label>` (syntax-only, no desktop actions)
- `visual inspect Calculator`
- `visual run Calculator | click <exact button label> | expect <expected label>`

Names differ by application and Windows language. Inspect before composing a plan.
Plans allow at most eight steps, operate on one unchanged visible window, and
require desktop input and window control permissions. Every activation requires
the existing confirmation dialog or configured voice confirmation. Stop cancels
pending work; a click already completed cannot be undone. Expect checks only the
presence of an enabled, visible supported control. Duplicate labels, unsupported
controls, changed windows, or denied permissions stop the plan rather than guess.
No images or UI content are sent to an AI provider. Windows accessibility is not
the same as unrestricted visual reasoning; applications with inaccessible custom
controls may not work. OCR remains available separately via `read my screen`,
with Tesseract installed on PATH.

## Stability changes
- Update source before installing dependencies on Windows.
- Protect newly saved scalar legacy API keys with Windows DPAPI; use the shared key registry in the legacy Gemini adapter.
- Write legacy memory atomically; refuse to overwrite damaged JSON while preserving valid entries from mixed legacy lists.
- Bound remote connection worker count at 24.
- Include network and browser assets in Android CI triggers.
- Add Windows service smoke tests alongside existing Ubuntu regression checks.

## Deliberately unchanged
Direct LAN HTTP remains available for backward compatibility; use private VPN or
trusted HTTPS for sensitive control. The published Android APK is unchanged.
No new remote visual commands, permission defaults, or automatic approval paths
were added. Signed updates, comprehensive dependency locking, general-purpose
AI visual planning, UI decomposition, and native hardware tests remain future
work. The Windows CI job is not a physical desktop test.
