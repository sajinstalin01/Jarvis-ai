import struct
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier, Lock
from time import sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.audio_devices import list_devices, open_input
from core.command_control import control_action
from jarvis_services import JarvisStore


class DesktopControlTests(unittest.TestCase):
    def test_parallel_device_discovery_serializes_native_calls(self):
        active = Lock()
        barrier = Barrier(2)
        calls = []

        def simulated_native_call(name):
            self.assertTrue(active.acquire(blocking=False), f"PortAudio call overlapped at {name}")
            try:
                calls.append(name)
                sleep(.01)  # Native PyAudio operations can run while another Python thread executes.
            finally:
                active.release()

        class FakePortAudio:
            def __init__(self):
                simulated_native_call("initialize")

            def get_device_count(self):
                simulated_native_call("enumerate")
                return 0

            def terminate(self):
                simulated_native_call("terminate")

        def discover(kind):
            barrier.wait(timeout=2)
            return list_devices(kind)

        with patch.dict(sys.modules, {"pyaudio": SimpleNamespace(PyAudio=FakePortAudio)}):
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = [pool.submit(discover, kind) for kind in ("input", "output")]
                self.assertEqual([job.result(timeout=3) for job in jobs], [[], []])
        self.assertCountEqual(calls, ["initialize", "enumerate", "terminate"] * 2)

    def test_microphone_can_open_at_native_rate_using_stereo(self):
        stream = Mock()
        stream.read.return_value = struct.pack("<hhhh", 1000, 4000, 3000, 5000)
        audio = Mock()
        audio.get_default_input_device_info.return_value = {
            "index": 7, "name": "Mic", "defaultSampleRate": 48000, "maxInputChannels": 2,
        }
        audio.open.side_effect = [OSError("rate"), OSError("rate"), OSError("mono"), stream]

        @contextmanager
        def fake_audio():
            yield audio

        with patch("core.audio_devices._portaudio", fake_audio), open_input(sample_rate=16000) as capture:
            self.assertEqual(capture.rate, 48000)
            self.assertEqual(capture.channels, 2)
            self.assertEqual(struct.unpack("<hh", capture.read(2)), (2500, 4000))
        self.assertEqual(audio.open.call_args.kwargs["input_device_index"], 7)
        stream.close.assert_called_once()

    def test_speech_and_command_controls_are_distinct(self):
        self.assertEqual(control_action("Jarvis, pause commands."), "pause")
        self.assertEqual(control_action("stop speaking"), "stop speech")
        self.assertEqual(control_action("cancel message"), "stop")
        self.assertIsNone(control_action("How do I stop a command?"))

    def test_memory_paging_can_reach_older_and_long_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JarvisStore(Path(directory) / "memory.sqlite3")
            rows = [{"key": "project", "value": "rolexsir migration"}]
            store.import_legacy_memories(rows)
            store.import_legacy_memories(rows)
            older = "long note " * 600
            entry = store.remember(older)
            for index in range(55):
                store.remember(f"Routine note {index}")
            self.assertEqual(store.memory_count(), 57)
            recent = store.list_memories(limit=50)
            rest = store.list_memories(before_id=recent[-1]["id"], limit=50)
            self.assertEqual(next(row["content"] for row in rest if row["id"] == entry), older.strip())
            self.assertEqual(store.relevant_memories("rolexsir migration")[0]["content"], "project: rolexsir migration")
