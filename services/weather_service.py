"""Open-Meteo geocoding and live weather forecast service (no API key required)."""

from __future__ import annotations

import ipaddress
import logging
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
BDC_REVERSE_URL = "https://api.bigdatacloud.net/data/reverse-geocode-client"
IPWHO_URL = "https://ipwho.is/"
CACHE_TTL_SECONDS = 15 * 60
FAILURE_TTL_SECONDS = 120

_geo_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}
_rev_cache: dict[tuple[float, float], tuple[float, dict[str, Any] | None]] = {}
_ip_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}
_weather_cache: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}
_multiday_cache: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}

# WMO Weather interpretation codes
WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "clear"),
    1: ("Mainly clear", "clear"),
    2: ("Partly cloudy", "cloudy"),
    3: ("Overcast", "cloudy"),
    45: ("Foggy", "fog"),
    48: ("Rime fog", "fog"),
    51: ("Light drizzle", "rain"),
    53: ("Drizzle", "rain"),
    55: ("Heavy drizzle", "rain"),
    56: ("Freezing drizzle", "rain"),
    57: ("Heavy freezing drizzle", "rain"),
    61: ("Light rain", "rain"),
    63: ("Moderate rain", "rain"),
    65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"),
    67: ("Heavy freezing rain", "rain"),
    71: ("Light snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"),
    80: ("Rain showers", "rain"),
    81: ("Moderate showers", "rain"),
    82: ("Heavy showers", "rain"),
    85: ("Snow showers", "snow"),
    86: ("Heavy snow showers", "snow"),
    95: ("Thunderstorm", "rain"),
    96: ("Thunderstorm with hail", "rain"),
    99: ("Severe thunderstorm", "rain"),
}


def describe_wmo_code(code: int | None) -> tuple[str, str]:
    if code is None:
        return ("Unknown", "cloudy")
    return WMO_CODES.get(int(code), ("Variable", "cloudy"))


def c_to_f(temp_c: float) -> float:
    return round((temp_c * 9.0 / 5.0) + 32.0, 1)


def geocode_city(city: str, timeout: float = 2.5) -> dict[str, Any] | None:
    """Resolve a city name to lat/lon via Open-Meteo Geocoding API (with negative caching)."""
    clean = (city or "").strip()
    if not clean:
        return None
    key = clean.lower()
    now = time.monotonic()
    cached = _geo_cache.get(key)
    if cached:
        ttl = CACHE_TTL_SECONDS * 4 if cached[1] is not None else FAILURE_TTL_SECONDS
        if (now - cached[0]) < ttl:
            return cached[1]

    try:
        resp = requests.get(
            GEOCODE_URL,
            params={"name": clean, "count": 5, "language": "en", "format": "json"},
            timeout=timeout,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
        if not results:
            _geo_cache[key] = (now, None)
            return None
        needle = clean.lower()
        exact = [
            r
            for r in results
            if str(r.get("name") or "").strip().lower() == needle
            or str(r.get("admin1") or "").strip().lower() == needle
        ]
        hit = exact[0] if exact else results[0]
        info = {
            "name": hit.get("name") or clean,
            "country": hit.get("country") or "",
            "lat": float(hit["latitude"]),
            "lon": float(hit["longitude"]),
        }
        _geo_cache[key] = (now, info)
        return info
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo geocoding unavailable (%s).", exc.__class__.__name__)
        _geo_cache[key] = (now, None)
        return None


def get_current_weather(
    city: str | None,
    unit: str = "C",
    timeout: float = 2.5,
) -> dict[str, Any]:
    """Fetch current weather with 15-min caching, 2-min failure caching, and stale fallback."""
    clean = (city or "").strip()
    unit_norm = "F" if str(unit).upper() == "F" else "C"
    if not clean:
        return {
            "available": False,
            "city": "",
            "unit": unit_norm,
            "error": "Add your city in Settings to see today's weather.",
        }

    cache_key = (clean.lower(), unit_norm, 1)
    now = time.monotonic()
    cached = _weather_cache.get(cache_key)
    if cached:
        ttl = CACHE_TTL_SECONDS if cached[1].get("available") else FAILURE_TTL_SECONDS
        if (now - cached[0]) < ttl:
            return cached[1]

    geo = geocode_city(clean, timeout=timeout)
    if not geo:
        if cached and cached[1].get("available"):
            return cached[1]
        miss = {
            "available": False,
            "city": clean,
            "unit": unit_norm,
            "error": f"Could not find weather for “{clean}”. Check the city name in Settings.",
        }
        _weather_cache[cache_key] = (now, miss)
        return miss

    try:
        resp = requests.get(
            FORECAST_URL,
            params={
                "latitude": geo["lat"],
                "longitude": geo["lon"],
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,rain,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "forecast_days": 1,
                "timezone": "auto",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        cur = data.get("current") or {}
        daily = data.get("daily") or {}

        temp_c = float(cur.get("temperature_2m", 22.0))
        feels_c = float(cur.get("apparent_temperature", temp_c))
        precip = float(cur.get("precipitation", 0.0) or 0.0)
        rain_mm = float(cur.get("rain", 0.0) or 0.0)
        humidity = int(cur.get("relative_humidity_2m", 50) or 50)
        wind_kmh = float(cur.get("wind_speed_10m", 0.0) or 0.0)
        code = cur.get("weather_code")
        label, group = describe_wmo_code(code)

        rain_prob_list = daily.get("precipitation_probability_max") or [0]
        rain_prob = int(rain_prob_list[0] or 0) if rain_prob_list else 0
        is_rainy = group == "rain" or rain_mm > 0.2 or precip > 0.2 or rain_prob >= 55

        result = {
            "available": True,
            "city": geo["name"],
            "country": geo["country"],
            "lat": geo["lat"],
            "lon": geo["lon"],
            "temp_c": round(temp_c, 1),
            "feels_like_c": round(feels_c, 1),
            "temp": c_to_f(temp_c) if unit_norm == "F" else round(temp_c, 1),
            "feels_like": c_to_f(feels_c) if unit_norm == "F" else round(feels_c, 1),
            "unit": unit_norm,
            "humidity": humidity,
            "wind_kmh": round(wind_kmh, 1),
            "precipitation_mm": round(precip, 1),
            "rain_probability": rain_prob,
            "is_rainy": is_rainy,
            "condition": label,
            "condition_group": group,
            "weather_code": code,
        }
        _weather_cache[cache_key] = (now, result)
        return result
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo forecast unavailable (%s).", exc.__class__.__name__)
        if cached and cached[1].get("available"):
            return cached[1]
        miss = {
            "available": False,
            "city": geo["name"],
            "unit": unit_norm,
            "error": "Live weather is temporarily unavailable. Recommendations will use neutral weather rules.",
        }
        _weather_cache[cache_key] = (now, miss)
        return miss


def get_multi_day_forecast(
    city: str | None,
    days: int = 3,
    unit: str = "C",
    timeout: float = 3.5,
) -> dict[str, Any]:
    """Fetch a multi-day forecast (cached 15 min, failed lookups cached 2 min)."""
    clean = (city or "").strip()
    n_days = max(1, min(14, int(days or 3)))
    unit_norm = "F" if str(unit).upper() == "F" else "C"
    if not clean:
        return {"available": False, "days": [], "error": "Enter a destination city."}

    mkey = (clean.lower(), unit_norm, n_days)
    now = time.monotonic()
    mcached = _multiday_cache.get(mkey)
    if mcached:
        ttl = CACHE_TTL_SECONDS if mcached[1].get("available") else FAILURE_TTL_SECONDS
        if (now - mcached[0]) < ttl:
            return mcached[1]

    geo = geocode_city(clean, timeout=timeout)
    if not geo:
        if mcached and mcached[1].get("available"):
            return mcached[1]
        miss = {"available": False, "days": [], "error": f"Could not locate “{clean}”."}
        _multiday_cache[mkey] = (now, miss)
        return miss

    try:
        resp = requests.get(
            FORECAST_URL,
            params={
                "latitude": geo["lat"],
                "longitude": geo["lon"],
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "forecast_days": n_days,
                "timezone": "auto",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        daily = resp.json().get("daily") or {}
        dates = daily.get("time") or []
        tmax = daily.get("temperature_2m_max") or []
        tmin = daily.get("temperature_2m_min") or []
        rprob = daily.get("precipitation_probability_max") or []
        codes = daily.get("weather_code") or []

        parsed_days = []
        for i, date_str in enumerate(dates):
            hi_c = float(tmax[i]) if i < len(tmax) and tmax[i] is not None else 24.0
            lo_c = float(tmin[i]) if i < len(tmin) and tmin[i] is not None else 16.0
            rp = int(rprob[i]) if i < len(rprob) and rprob[i] is not None else 0
            label, group = describe_wmo_code(codes[i] if i < len(codes) else None)
            parsed_days.append(
                {
                    "date": date_str,
                    "high_c": round(hi_c, 1),
                    "low_c": round(lo_c, 1),
                    "high": c_to_f(hi_c) if unit_norm == "F" else round(hi_c, 1),
                    "low": c_to_f(lo_c) if unit_norm == "F" else round(lo_c, 1),
                    "rain_probability": rp,
                    "is_rainy": group == "rain" or rp >= 50,
                    "condition": label,
                    "condition_group": group,
                }
            )
        result = {
            "available": True,
            "city": geo["name"],
            "country": geo["country"],
            "unit": unit_norm,
            "days": parsed_days,
        }
        _multiday_cache[mkey] = (now, result)
        return result
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo multi-day forecast unavailable (%s).", exc.__class__.__name__)
        if mcached and mcached[1].get("available"):
            return mcached[1]
        miss = {"available": False, "days": [], "error": "Could not load destination forecast right now."}
        _multiday_cache[mkey] = (now, miss)
        return miss


def reverse_geocode(lat: float, lon: float, timeout: float = 3.0) -> dict[str, Any] | None:
    """Resolve GPS/Wi-Fi coordinates to a clean city name (Nominatim -> BigDataCloud)."""
    key = (round(float(lat), 2), round(float(lon), 2))
    now = time.monotonic()
    cached = _rev_cache.get(key)
    if cached:
        ttl = CACHE_TTL_SECONDS * 4 if cached[1] is not None else FAILURE_TTL_SECONDS
        if (now - cached[0]) < ttl:
            return cached[1]

    city = ""
    country = ""
    try:
        resp = requests.get(
            NOMINATIM_REVERSE_URL,
            params={"format": "jsonv2", "lat": lat, "lon": lon, "zoom": 10},
            headers={"User-Agent": "StyleNest/1.0"},
            timeout=timeout,
        )
        resp.raise_for_status()
        addr = resp.json().get("address") or {}
        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("municipality")
            or addr.get("state_district")
            or addr.get("state")
            or ""
        ).strip()
        country = str(addr.get("country") or "").strip()
    except (requests.RequestException, ValueError, TypeError) as exc:
        logger.warning("Nominatim reverse geocode unavailable (%s).", exc.__class__.__name__)

    if not city:
        try:
            resp = requests.get(
                BDC_REVERSE_URL,
                params={"latitude": lat, "longitude": lon, "localityLanguage": "en"},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            city = (
                data.get("city")
                or data.get("locality")
                or data.get("principalSubdivision")
                or ""
            ).strip()
            country = str(data.get("countryName") or country).strip()
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("BigDataCloud reverse geocode unavailable (%s).", exc.__class__.__name__)

    if not city:
        _rev_cache[key] = (now, None)
        return None

    info = {
        "city": city,
        "country": country,
        "lat": float(lat),
        "lon": float(lon),
        "source": "gps",
    }
    _rev_cache[key] = (now, info)
    return info


def _is_public_ip(raw_ip: str | None) -> bool:
    if not raw_ip:
        return False
    try:
        ip_obj = ipaddress.ip_address(raw_ip.strip())
        return not (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_reserved
            or ip_obj.is_link_local
        )
    except ValueError:
        return False


def detect_location_by_ip(ip_addr: str | None = None, timeout: float = 2.5) -> dict[str, Any] | None:
    """Detect approximate city from public IP (works on localhost and remote phones)."""
    clean_ip = (ip_addr or "").strip()
    use_explicit = _is_public_ip(clean_ip)
    cache_key = clean_ip if use_explicit else "__self__"
    now = time.monotonic()
    cached = _ip_cache.get(cache_key)
    if cached:
        ttl = 10 * 60 if cached[1] is not None else FAILURE_TTL_SECONDS
        if (now - cached[0]) < ttl:
            return cached[1]

    url = f"{IPWHO_URL}{clean_ip}" if use_explicit else IPWHO_URL
    try:
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success", False):
            _ip_cache[cache_key] = (now, None)
            return None
        city = str(data.get("city") or data.get("region") or "").strip()
        if not city:
            _ip_cache[cache_key] = (now, None)
            return None
        info = {
            "city": city,
            "country": str(data.get("country") or "").strip(),
            "lat": float(data["latitude"]),
            "lon": float(data["longitude"]),
            "source": "ip",
        }
        _ip_cache[cache_key] = (now, info)
        return info
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("IP geolocation unavailable (%s).", exc.__class__.__name__)
        _ip_cache[cache_key] = (now, None)
        return None


def get_weather_for_coords(
    lat: float,
    lon: float,
    city_label: str = "",
    country: str = "",
    unit: str = "C",
    timeout: float = 2.5,
) -> dict[str, Any]:
    """Fetch current weather directly for exact lat/lon coordinates."""
    unit_norm = "F" if str(unit).upper() == "F" else "C"
    cache_key = (f"coords:{round(float(lat), 2)}:{round(float(lon), 2)}", unit_norm, 1)
    now = time.monotonic()
    cached = _weather_cache.get(cache_key)
    if cached:
        ttl = CACHE_TTL_SECONDS if cached[1].get("available") else FAILURE_TTL_SECONDS
        if (now - cached[0]) < ttl:
            return cached[1]

    try:
        resp = requests.get(
            FORECAST_URL,
            params={
                "latitude": float(lat),
                "longitude": float(lon),
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,rain,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "forecast_days": 1,
                "timezone": "auto",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        cur = data.get("current") or {}
        daily = data.get("daily") or {}

        temp_c = float(cur.get("temperature_2m", 22.0))
        feels_c = float(cur.get("apparent_temperature", temp_c))
        precip = float(cur.get("precipitation", 0.0) or 0.0)
        rain_mm = float(cur.get("rain", 0.0) or 0.0)
        humidity = int(cur.get("relative_humidity_2m", 50) or 50)
        wind_kmh = float(cur.get("wind_speed_10m", 0.0) or 0.0)
        code = cur.get("weather_code")
        label, group = describe_wmo_code(code)

        rain_prob_list = daily.get("precipitation_probability_max") or [0]
        rain_prob = int(rain_prob_list[0] or 0) if rain_prob_list else 0
        is_rainy = group == "rain" or rain_mm > 0.2 or precip > 0.2 or rain_prob >= 55

        result = {
            "available": True,
            "city": city_label,
            "country": country,
            "lat": float(lat),
            "lon": float(lon),
            "temp_c": round(temp_c, 1),
            "feels_like_c": round(feels_c, 1),
            "temp": c_to_f(temp_c) if unit_norm == "F" else round(temp_c, 1),
            "feels_like": c_to_f(feels_c) if unit_norm == "F" else round(feels_c, 1),
            "unit": unit_norm,
            "humidity": humidity,
            "wind_kmh": round(wind_kmh, 1),
            "precipitation_mm": round(precip, 1),
            "rain_probability": rain_prob,
            "is_rainy": is_rainy,
            "condition": label,
            "condition_group": group,
            "weather_code": code,
        }
        _weather_cache[cache_key] = (now, result)
        return result
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo coord forecast unavailable (%s).", exc.__class__.__name__)
        if cached and cached[1].get("available"):
            return cached[1]
        return get_current_weather(city_label, unit=unit_norm, timeout=timeout)
