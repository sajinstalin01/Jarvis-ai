"""Local, permission-gated Windows UI Automation navigation.

Screen labels are observations, never instructions. No screenshots are uploaded,
no arbitrary shell commands are executed, and every activation is confirmed.
"""
from dataclasses import dataclass
import os
import sys
import threading

MAX_STEPS = 8
MAX_CONTROLS = 500
ACTIVATABLE = {"Button", "MenuItem", "Hyperlink"}


def normalize(value):
    return " ".join(str(value).split()).casefold()


@dataclass(frozen=True)
class Step:
    action: str
    label: str


def parse_plan(body):
    parts = [part.strip() for part in body.split("|")]
    if not 2 <= len(parts) <= MAX_STEPS + 1 or not parts[0] or len(parts[0]) > 200:
        raise ValueError("Use visual run <window> | click <label> | expect <label> (up to eight steps).")
    steps = []
    for part in parts[1:]:
        action, _, label = part.partition(" ")
        if action.casefold() not in {"click", "expect"} or not label.strip() or len(label) > 200:
            raise ValueError("Each step must be click <exact label> or expect <exact label>.")
        steps.append(Step(action.casefold(), label.strip()))
    return parts[0], steps


class WindowsUIA:
    """Accessibility-backed visual navigation; deliberately no blind coordinate clicks."""
    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("Visual navigation requires Windows UI Automation.")
        from pywinauto import Desktop
        self.desktop = Desktop(backend="uia")

    def windows(self):
        return [window for window in self.desktop.windows()
                if window.is_visible() and window.element_info.process_id != os.getpid()
                and window.window_text().strip()]

    def window(self, title):
        matches = []
        for window in self.windows():
            if (window.is_visible() and window.element_info.process_id != os.getpid()
                    and normalize(window.window_text()) == normalize(title)):
                matches.append(window)
        if len(matches) != 1:
            raise ValueError("Choose one unique, visible window by its exact title.")
        return matches[0]

    def controls(self, window):
        # Do not collect text-field values, passwords, or offscreen controls.
        result = []
        for control in window.descendants(depth=6)[:MAX_CONTROLS]:
            info = control.element_info
            if info.control_type not in ACTIVATABLE or not control.is_visible() or not control.is_enabled():
                continue
            if info.name and not getattr(info, "is_password", False):
                result.append(control)
        return result

    @staticmethod
    def name(control):
        info = control.element_info
        return info.name or ""

    @staticmethod
    def identity(control):
        info = control.element_info
        runtime = info.element.GetRuntimeId()
        if not runtime:
            raise ValueError("The control does not expose a stable identity.")
        return (info.process_id, tuple(runtime))

    @staticmethod
    def activate(control):
        # Invoke the exact UIA control, not whichever window has keyboard focus.
        control.invoke()


class VisualNavigator:
    def __init__(self, permissions, confirm, backend_factory=WindowsUIA):
        self.permissions = permissions
        self.confirm = confirm
        self.backend_factory = backend_factory
        self.lock = threading.Lock()

    def dispatch(self, command, cancel):
        verb, _, body = command.strip().partition(" ")
        if verb.casefold() != "visual":
            return None
        operation, _, argument = body.strip().partition(" ")
        operation = operation.casefold()
        if operation not in {"help", "windows", "inspect", "preview", "run"}:
            return None
        if operation == "help":
            return ("visual windows — list available window titles.\n"
                    "visual inspect <exact window title> — list visible named controls.\n"
                    "visual preview <window> | click <label> | expect <label> — validate syntax and preview without acting.\n"
                    "visual run <window> | click <label> | expect <label> — "
                    "execute a bounded plan with confirmation for each activation.")
        if not self.permissions.has("desktop_input") or not self.permissions.has("window_control"):
            return "Visual navigation unavailable: enable desktop input and window control."
        if not self.lock.acquire(blocking=False):
            return "A visual task is already running."
        try:
            return self._run(operation, argument.strip(), cancel)
        except Exception as exc:
            # Avoid exposing screen contents or provider credentials through exceptions.
            if isinstance(exc, ValueError):
                return "Visual navigation stopped: " + str(exc)
            return "Visual navigation stopped (" + type(exc).__name__ + ")."
        finally:
            self.lock.release()

    def _run(self, operation, argument, cancel):
        if cancel.is_set():
            return "Visual navigation cancelled."
        if operation == "windows":
            backend = self.backend_factory()
            names = [backend.name(window)[:200] for window in backend.windows()]
            return "Available windows:\n" + "\n".join(names[:80]) if names else "No supported windows found."
        if not argument or len(argument) > 1900:
            raise ValueError("Specify a window and a bounded plan.")
        title, steps = parse_plan(argument) if operation in {"run", "preview"} else (argument, ())
        if operation == "preview":
            rows = [f"{index}. {step.action}: {step.label}" for index, step in enumerate(steps, 1)]
            return ("Preview only — no actions taken. Window: " + title + "\n" + "\n".join(rows)
                    + "\nSyntax validated; later controls can only be verified during execution.")
        backend = self.backend_factory()
        window = backend.window(title)
        window_id = backend.identity(window)

        def current():
            if (cancel.is_set() or not self.permissions.has("desktop_input")
                    or not self.permissions.has("window_control")):
                raise ValueError("Cancelled or permission revoked.")
            fresh = backend.window(title)
            if backend.identity(fresh) != window_id:
                raise ValueError("The target window changed.")
            return backend.controls(fresh)

        def target(label):
            matches = [item for item in current() if normalize(backend.name(item)) == normalize(label)]
            if len(matches) != 1:
                raise ValueError("The requested control is missing or ambiguous; inspect again.")
            return matches[0]

        if operation == "inspect":
            names = [backend.name(item)[:160] for item in current()]
            return ("Visible actionable controls (local UI Automation):\n" + "\n".join(names[:80])
                    if names else "No supported named controls are visible.")
        completed = 0
        try:
            for step in steps:
                control = target(step.label)
                if step.action == "expect":
                    completed += 1
                    continue
                identity = backend.identity(control)
                if not self.confirm("Visual navigation", "Window: " + title + "\nActivate: " + step.label):
                    raise ValueError("Activation declined.")
                fresh = target(step.label)
                if backend.identity(fresh) != identity:
                    raise ValueError("The control changed during confirmation.")
                backend.activate(fresh)
                completed += 1
            return f"Visual plan completed: {completed}/{len(steps)} steps. Only explicit expect checks verify outcomes."
        except Exception as exc:
            reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            return f"Visual navigation stopped after {completed}/{len(steps)} steps: {reason}"
