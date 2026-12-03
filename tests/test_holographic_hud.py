"""Regression tests for new HUD data paths without live cloud or audio devices."""
from datetime import datetime, timedelta, timezone
from math import pi, sin
from pathlib import Path
from types import SimpleNamespace
from struct import pack
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from hud_audio import analyze_pcm
from hud_services import check_connections, local_greeting
from openweather import WeatherError, fetch_weather
from weather_api import fetch_weather as fetch_weatherapi
from jarvis_ai import ResponseCancelled, _collect_stream
from jarvis_services import JarvisStore
from startup_greeting import startup_message, startup_selection


class HolographicHudTests(TestCase):
    def test_startup_greeting_uses_local_clock(self):
        zone = timezone(timedelta(hours=5, minutes=30))
        for hour, expected in ((8, "morning"), (13, "afternoon"), (19, "evening")):
            now = datetime(2026, 12, 4, hour, tzinfo=zone)
            self.assertEqual(local_greeting("Sir", now), f"Good {expected}, Sir.")

    def test_startup_uses_configured_zone_and_period_message(self):
        settings = SimpleNamespace(timezone="Asia/Kolkata", address="Sir", clock_24h=True,
                                   startup_morning="", startup_afternoon="{greeting} It is {time}.",
                                   startup_evening="{greeting} {assistant} is online.")
        afternoon = datetime(2026, 12, 4, 8, 30, tzinfo=timezone.utc)
        night = datetime(2026, 12, 4, 20, 0, tzinfo=timezone.utc)
        self.assertEqual(startup_message(settings, "JARVIS", afternoon), "Good afternoon, Sir. It is 14:00.")
        self.assertEqual(startup_message(settings, "JARVIS", night), "Good evening, Sir. JARVIS is online.")

    def test_startup_defaults_to_saved_gemini_model_and_voice(self):
        settings = SimpleNamespace(startup_engine="gemini", style="Calm")
        saved = {"voice_id": "Charon", "model": "gemini-3.8-flash-lite-tts"}
        with patch("core.api_key_manager.get_api_keys", return_value=["fixture-key"]), patch(
            "memory.config_manager.get_provider_config", return_value=saved
        ):
            self.assertEqual(startup_selection(settings), ("studio-tts", {**saved, "speech_style": "Calm"}))
        with patch("core.api_key_manager.get_api_keys", return_value=[]), patch(
            "memory.config_manager.get_provider_config", return_value={"rate":"170"}
        ):
            self.assertEqual(startup_selection(settings), ("system-tts", {"rate":"170"}))

    def test_live_spectrum_peaks_near_the_input_frequency(self):
        rate = 16000
        block = pack("<1600h", *(round(12500 * sin(2 * pi * 1030 * n / rate)) for n in range(1600)))
        level, wave, bands = analyze_pcm(block, rate, 1)
        self.assertGreater(level, .25)
        self.assertGreater(max(map(abs, wave)), .2)
        frequencies = [65 * (8000 / 65) ** (index / 16) for index in range(17)]
        band = max(range(len(bands)), key=bands.__getitem__)
        self.assertLessEqual(frequencies[band], 1030)
        self.assertGreaterEqual(frequencies[band + 1], 1030)
        silence = analyze_pcm(bytes(3200), rate, 1)
        self.assertEqual(silence[0], 0)
        self.assertFalse(any(silence[2]))

    def test_streams_real_chunks_and_stops_after_cancellation(self):
        updates = []
        self.assertEqual(_collect_stream(iter(["A", "I"]), str, lambda text, _: updates.append(text),
                                         lambda: False), "AI")
        self.assertEqual(updates, ["A", "I"])
        with self.assertRaises(ResponseCancelled):
            _collect_stream(iter(["hidden"]), str, lambda *_: self.fail("Cancelled text leaked"), lambda: True)

    def test_historical_messages_and_saved_conversations_are_separate(self):
        with TemporaryDirectory() as temp:
            store = JarvisStore(Path(temp) / "memory.sqlite3")
            store.save_message("BOSS", "Previous conversation")
            store.save_message("BOSS", "HUD message", conversation="hud")
            self.assertEqual(store.search_history(conversation="hud")[0]["content"], "HUD message")
            self.assertEqual(store.conversations()[0]["title"], "HUD message")
            store.delete_conversation("hud")
            self.assertEqual(store.search_history()[0]["content"], "Previous conversation")

    def test_memory_import_deduplicates_and_preserves_previous_records(self):
        with TemporaryDirectory() as temp:
            store = JarvisStore(Path(temp) / "memory.sqlite3")
            original = store.remember("Original")
            imported = store.import_memories([{"content": "Original"}, {"content": "New memory"}])
            self.assertEqual(imported, 1)
            self.assertTrue(store.update_memory(original, "Edited"))
            self.assertEqual(store.memory_database_health(), "ok")
            self.assertEqual([item["content"] for item in store.export_memories()], ["Edited", "New memory"])

    def test_failed_health_checks_never_report_connected(self):
        with patch("hud_services.get_api_keys", side_effect=lambda name: ["example-credential"] if name == "groq" else []), \
             patch("memory.config_manager.get_provider_config", return_value={}), \
             patch("hud_services.probe_api_key", return_value={"status": "FAILED", "detail": "Network unavailable"}):
            data = check_connections()
        self.assertEqual(data["groq"]["status"], "FAILED")
        self.assertIn("latency", data["groq"])
        self.assertNotIn("example-credential", repr(data))
        self.assertNotIn("status", data["gemini"])

    def test_weather_uses_the_configured_city_coordinates(self):
        with patch("openweather._request", side_effect=[
            [{"lat": 12.9, "lon": 77.6, "name": "Bengaluru", "country": "IN"}],
            {"main": {"temp": 26, "humidity": 65}, "dt": 1_780_000_000, "timezone": 19800,
             "wind": {"speed": 2.5}, "weather": [{"description": "broken clouds"}]},
            {"list": [{"dt": 1_780_010_800, "main": {"temp": 28}, "pop": .4},
                      {"dt": 1_780_000_000, "main": {"temp": 26, "temp_min": 25, "temp_max": 27}, "pop": 0}]},
        ]) as api:
            report = fetch_weather("Bengaluru,IN", "test-openweather-key")
            self.assertEqual((report.city, report.temperature, report.wind_kmh), ("Bengaluru, IN", 26, 9))
            self.assertEqual(report.observed.utcoffset(), timedelta(hours=5, minutes=30))
            self.assertEqual([point.temperature for point in report.forecast], [26, 28])
            self.assertIn("40%", report.broadcast())
            self.assertEqual([call.args[0] for call in api.call_args_list],
                             ["/geo/1.0/direct", "/data/2.5/weather", "/data/2.5/forecast"])
            self.assertEqual(api.call_args.args[1], {"lat": 12.9, "lon": 77.6, "units": "metric"})
            self.assertEqual(api.call_args_list[0].args[1]["q"], "Bengaluru,IN")

    def test_weather_preserves_observation_when_forecast_is_unavailable(self):
        with patch("openweather._request", side_effect=[
            [{"lat": 10, "lon": 76, "name": "Kochi"}],
            {"main": {"temp": 0}, "dt": 1_780_000_000},
            WeatherError("Forecast unavailable.", 429),
        ]):
            report = fetch_weather("Kochi", "test-openweather-key")
        self.assertEqual(report.temperature, 0)
        self.assertEqual(report.forecast, ())
        self.assertEqual(report.forecast_error, "Forecast unavailable.")

    def test_openweather_coordinates_skip_geocoding(self):
        with patch("openweather._request", side_effect=[
            {"main": {"temp": 23}, "dt": 1_780_000_000, "name": "Kochi", "sys": {"country": "IN"}},
            {"list": []},
        ]) as api:
            report = fetch_weather("9.93,76.27", "test-openweather-key")
        self.assertEqual(report.city, "Kochi, IN")
        self.assertEqual(api.call_args_list[0].args[0], "/data/2.5/weather")
        self.assertEqual(api.call_args_list[0].args[1]["lat"], 9.93)

    def test_weatherapi_passes_city_aqi_and_parses_local_hours(self):
        epoch = 1_780_000_000
        observed = {"location": {"name": "Kochi", "country": "India", "tz_id": "Asia/Kolkata", "lat": 9.93, "lon": 76.27},
                    "current": {"last_updated_epoch": epoch, "temp_c": 26, "feelslike_c": 28, "wind_kph": 10,
                                "condition": {"text": "Light rain"}, "air_quality": {"us-epa-index": 1, "pm2_5": 8.5}}}
        forecast = {"forecast": {"forecastday": [{"hour": [
            {"time_epoch": epoch + offset, "temp_c": 25, "chance_of_rain": 50}
            for offset in (-3600, 3600, 7200, 90000)
        ]}]}}
        with patch("weather_api._request", side_effect=[observed, forecast]) as api:
            report = fetch_weatherapi("Kochi", "weatherapi-test-key")
        self.assertEqual(report.provider, "WeatherAPI.com")
        self.assertEqual((report.condition, report.aqi_index, report.pm25), ("Light rain", 1, 8.5))
        self.assertEqual([row.rain for row in report.next_day], [.5, .5])
        self.assertEqual(report.observed.utcoffset(), timedelta(hours=5, minutes=30))
        self.assertEqual(api.call_args_list[0].args[1], {"q": "Kochi", "aqi": "yes"})
        self.assertEqual(api.call_args_list[1].args[1]["q"], "9.93,76.27")

    def test_weatherapi_falls_back_to_current_conditions_without_aqi_if_plan_requires(self):
        observed = {"location": {"name": "Example", "tz_id": "UTC"},
                    "current": {"last_updated_epoch": 1_780_000_000, "temp_c": 0}}
        with patch("weather_api._request", side_effect=[
            WeatherError("Plan limited", 403, vendor_code=2009), observed, WeatherError("Forecast offline")
        ]) as api:
            report = fetch_weatherapi("Example", "weatherapi-test-key")
        self.assertEqual(api.call_args_list[1].args[1], {"q": "Example", "aqi": "no"})
        self.assertEqual(report.temperature, 0)
        self.assertIsNone(report.aqi_index)
        self.assertEqual(report.forecast_error, "Forecast offline")
