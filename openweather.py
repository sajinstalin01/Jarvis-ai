"""OpenWeather current observations and five-day forecasts."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from math import isfinite
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener

BASE_URL = "https://api.openweathermap.org"


class WeatherError(ValueError):
    def __init__(self, message, code=None, *, vendor_code=None):
        super().__init__(message)
        self.code = code
        self.vendor_code = vendor_code


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(path, parameters, key, timeout=5):
    return request_json(BASE_URL, path, {**parameters, "appid": key}, "OpenWeather", timeout)


def request_json(origin, path, parameters, provider, timeout=5, error_fields=None):
    query = urlencode(parameters)
    try:
        with build_opener(_NoRedirect()).open(f"{origin}{path}?{query}", timeout=timeout) as response:
            return json.loads(response.read(512_000))
    except HTTPError as exc:
        code = exc.code
        with exc:
            if error_fields is not None:
                try:
                    error_number = json.loads(exc.read(4096))["error"]["code"]
                except (ValueError, TypeError, KeyError, OSError):
                    error_number = None
                if isinstance(error_number, int) and error_number in error_fields:
                    message, category = error_fields[error_number]
                    raise WeatherError(message, category, vendor_code=error_number) from None
        message = {
            401: f"{provider} rejected the API key. Check its value and activation.",
            403: f"Your {provider} key lacks access to this endpoint.",
            429: f"{provider}'s request limit was reached. Try again later.",
        }.get(code, f"{provider} returned HTTP {code}.")
        raise WeatherError(message, code) from None
    except (URLError, OSError):
        raise WeatherError(f"{provider} connection failed. Check your internet connection.") from None
    except (ValueError, TypeError):
        raise WeatherError(f"{provider} returned unreadable data.") from None


def probe_weather_key(key, timeout=5):
    _request("/data/2.5/weather", {"lat": 51.48, "lon": 0, "units": "metric"}, key, timeout)


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value):
        return value
    return None


def _condition(data):
    conditions = data.get("weather") or []
    return str(conditions[0].get("description") or "Conditions unavailable").capitalize() if conditions else "Conditions unavailable"


@dataclass(frozen=True)
class ForecastPoint:
    time: datetime
    temperature: float
    low: float
    high: float
    rain: float | None


@dataclass(frozen=True)
class WeatherReport:
    city: str
    temperature: float
    condition: str
    observed: datetime
    feels_like: float | None
    humidity: float | None
    wind_kmh: float | None
    forecast: tuple[ForecastPoint, ...]
    forecast_error: str = ""
    provider: str = "OpenWeather"
    aqi_index: int | None = None
    pm25: float | None = None

    @property
    def next_day(self):
        start = self.observed.timestamp()
        return tuple(point for point in self.forecast if start <= point.time.timestamp() <= start + 24 * 3600)

    def broadcast(self):
        text = f"Weather for {self.city}. {self.temperature:.0f} degrees Celsius. {self.condition}."
        upcoming = self.next_day
        if upcoming:
            text += f" Over the next 24 hours, temperatures range from {min(p.low for p in upcoming):.0f} to {max(p.high for p in upcoming):.0f} degrees."
            chances = [p.rain for p in upcoming if p.rain is not None]
            if chances:
                text += f" The highest chance of precipitation is {max(chances):.0%}."
        return text


def _forecast_points(payload, zone):
    points = []
    for entry in payload["list"][:40]:
        main = entry["main"]
        temp = _number(main.get("temp"))
        if temp is None:
            continue
        low, high, rain = (_number(main.get("temp_min")), _number(main.get("temp_max")), _number(entry.get("pop")))
        points.append(ForecastPoint(datetime.fromtimestamp(entry["dt"], zone), temp,
                                    temp if low is None else low, temp if high is None else high,
                                    rain if rain is not None and 0 <= rain <= 1 else None))
    return tuple(sorted(points, key=lambda point: point.time))


def fetch_weather(city, key):
    try:
        try:
            lat, lon = map(float, city.split(","))
        except ValueError:
            places = _request("/geo/1.0/direct", {"q": city, "limit": 1}, key)
            if not places:
                raise WeatherError("City not found. Try a city and country code, such as Kochi,IN, or enter coordinates.")
            place = places[0]
        else:
            if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                raise WeatherError("Location coordinates are outside the valid latitude or longitude range.")
            place = {"lat": lat, "lon": lon}
        coordinates = {"lat": place["lat"], "lon": place["lon"], "units": "metric"}
        current = _request("/data/2.5/weather", coordinates, key)
        zone = timezone(timedelta(seconds=current.get("timezone", 0)))
        observed = datetime.fromtimestamp(current["dt"], zone)
        main = current["main"]
        temp = _number(main.get("temp"))
        if temp is None:
            raise WeatherError("OpenWeather did not return a temperature for this city.")
        condition = _condition(current)
        speed = _number((current.get("wind") or {}).get("speed"))
        country = place.get("country") or (current.get("sys") or {}).get("country")
        location = ", ".join(str(v) for v in (place.get("name") or current.get("name") or city, country) if v)
    except WeatherError:
        raise
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, OverflowError, OSError):
        raise WeatherError("OpenWeather returned incomplete current conditions.") from None
    points, forecast_error = (), ""
    try:
        points = _forecast_points(_request("/data/2.5/forecast", coordinates, key), zone)
        if not points:
            forecast_error = "OpenWeather returned no forecast readings."
    except WeatherError as exc:
        forecast_error = str(exc)
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, OverflowError, OSError):
        forecast_error = "OpenWeather returned an incomplete forecast."
    return WeatherReport(location, temp, condition, observed, _number(main.get("feels_like")), _number(main.get("humidity")),
                         speed * 3.6 if speed is not None else None, points, forecast_error)
