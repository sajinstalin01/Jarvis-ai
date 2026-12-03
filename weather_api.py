"""WeatherAPI.com current weather with air quality and hourly forecast."""
from datetime import datetime, timezone

from openweather import ForecastPoint, WeatherError, WeatherReport, _number, request_json
from startup_greeting import named_zone

BASE_URL = "https://api.weatherapi.com/v1"
NAME = "WeatherAPI.com"
ERRORS = {
    1002: ("Add your WeatherAPI.com key in API Management.", 401),
    1003: ("Enter a city or coordinates in weather settings.", 400),
    1006: ("WeatherAPI.com could not find this location. Try city name or latitude,longitude.", 404),
    2006: ("WeatherAPI.com rejected the API key.", 401),
    2007: ("WeatherAPI.com's monthly request quota was reached.", 429),
    2008: ("This WeatherAPI.com key is disabled.", 401),
    2009: ("Your WeatherAPI.com plan does not provide this feature.", 403),
    2010: ("WeatherAPI.com blocked access by this key's restrictions.", 403),
    2011: ("This WeatherAPI.com key reached its monthly call cap.", 429),
}


def _request(path, parameters, key, timeout=5):
    return request_json(BASE_URL, path, {**parameters, "key": key}, NAME, timeout, ERRORS)


def probe_weather_key(key, timeout=5):
    _request("/current.json", {"q": "51.48,0", "aqi": "no"}, key, timeout)


def _forecast(payload, zone, observed):
    points = []
    for day in payload["forecast"]["forecastday"][:3]:
        for hour in day["hour"][:25]:
            at = datetime.fromtimestamp(hour["time_epoch"], zone)
            temp = _number(hour.get("temp_c"))
            chance = _number(hour.get("chance_of_rain"))
            if temp is not None and at.timestamp() >= observed.timestamp():
                points.append(ForecastPoint(at, temp, temp, temp, chance / 100 if chance is not None and 0 <= chance <= 100 else None))
    return tuple(sorted(points, key=lambda point: point.time.timestamp()))


def fetch_weather(city, key):
    try:
        try:
            payload = _request("/current.json", {"q": city, "aqi": "yes"}, key)
        except WeatherError as exc:
            if exc.vendor_code != 2009:
                raise
            payload = _request("/current.json", {"q": city, "aqi": "no"}, key)
        location, current = payload["location"], payload["current"]
        zone = named_zone(location.get("tz_id")) or timezone.utc
        observed = datetime.fromtimestamp(current["last_updated_epoch"], zone)
        temperature = _number(current.get("temp_c"))
        if temperature is None:
            raise WeatherError("WeatherAPI.com returned no current temperature.")
        condition = str((current.get("condition") or {}).get("text") or "Conditions unavailable")
        aqi = current.get("air_quality") or {}
        index = _number(aqi.get("us-epa-index"))
        query = f"{location['lat']},{location['lon']}" if "lat" in location and "lon" in location else city
        name = ", ".join(dict.fromkeys(str(v) for v in (location.get("name") or city, location.get("region"),
                                                       location.get("country")) if v))
    except WeatherError:
        raise
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, OSError, OverflowError):
        raise WeatherError("WeatherAPI.com returned incomplete current conditions.") from None
    points, forecast_error = (), ""
    try:
        points = _forecast(_request("/forecast.json", {"q": query, "days": 3, "aqi": "no", "alerts": "no"}, key),
                           zone, observed)
        if not points:
            forecast_error = "WeatherAPI.com returned no forecast readings."
    except WeatherError as exc:
        forecast_error = str(exc)
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, OSError, OverflowError):
        forecast_error = "WeatherAPI.com returned an incomplete forecast."
    return WeatherReport(name, temperature, condition, observed,
                         _number(current.get("feelslike_c")), _number(current.get("humidity")),
                         _number(current.get("wind_kph")), points, forecast_error, NAME,
                         int(index) if index in {1, 2, 3, 4, 5, 6} else None, _number(aqi.get("pm2_5")))
