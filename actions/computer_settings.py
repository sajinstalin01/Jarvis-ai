"""Windows master-volume controls shared by the HUD and command router."""
import platform
from contextlib import contextmanager


@contextmanager
def _default_endpoint():
    if platform.system() != "Windows":
        raise OSError("Master volume control requires Windows.")
    from comtypes import CoInitialize, CoUninitialize
    from pycaw.pycaw import AudioUtilities

    CoInitialize()
    try:
        yield AudioUtilities.GetSpeakers().EndpointVolume
    finally:
        CoUninitialize()


def volume_get():
    with _default_endpoint() as endpoint:
        return round(endpoint.GetMasterVolumeLevelScalar() * 100)


def volume_set(percent):
    if not 0 <= percent <= 100:
        raise ValueError("Volume must be from 0 to 100.")
    with _default_endpoint() as endpoint:
        endpoint.SetMasterVolumeLevelScalar(percent / 100.0, None)


def volume_status(parameters=None):
    try:
        return f"System master volume is {volume_get()}%."
    except Exception as exc:
        return f"Master volume is unavailable ({type(exc).__name__})."


TOOL = {
    "name": "volume_status",
    "description": "Read the current Windows master speaker volume as a percentage.",
    "handler": volume_status,
}
