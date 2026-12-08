import requests


def find_cities(name):
    response = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                            params={"name": name, "count": 8, "language": "zh"}, timeout=10)
    response.raise_for_status()
    return response.json().get("results", [])


def today(city):
    response = requests.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": city["latitude"], "longitude": city["longitude"], "timezone": "auto",
        "daily": "temperature_2m_min,temperature_2m_max,weather_code,precipitation_probability_max",
        "forecast_days": 1,
    }, timeout=10)
    response.raise_for_status()
    daily = response.json()["daily"]
    code = daily["weather_code"][0]
    kind = next((name for codes, name in (
        ({0, 1}, "晴"), ({2, 3}, "多云或阴"), ({45, 48}, "雾"),
        ({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}, "雨"),
        ({71, 73, 75, 77, 85, 86}, "雪"), ({95, 96, 99}, "雷暴"),
    ) if code in codes), f"WMO {code}")
    return {
        "日期": daily["time"][0], "最低温": daily["temperature_2m_min"][0],
        "最高温": daily["temperature_2m_max"][0], "天气": kind,
        "最高降水概率": daily["precipitation_probability_max"][0], "来源": "Open-Meteo",
    }


def city_label(city):
    return " · ".join(dict.fromkeys(city[k] for k in ("name", "admin1", "country") if city.get(k)))
