"""Weather-driven climate pressure on the ecology.

growth_factor scales plant regeneration within [0.6, 1.25]: cold is worse
than warm rain, and precipitation/daylight only modulate modestly.
cold_load is a bounded extra energy drain (0..0.035 per tick) below 5°C.
Both expect a weather dict validated by nii7.weather.validate_weather.
"""

from __future__ import annotations

MIN_GROWTH = 0.6
MAX_GROWTH = 1.25
MAX_COLD_LOAD = 0.035


def growth_factor(weather) -> float:
    temperature = float(weather['temperature'])
    rain = float(weather['rain'])
    is_day = int(weather['is_day'])
    if temperature < 18.0:
        factor = 1.0 - 0.030 * (18.0 - temperature)
    else:
        factor = 1.0 + min(0.08, 0.02 * (temperature - 18.0))
    if temperature > 28.0:
        factor -= 0.02 * (temperature - 28.0)
    factor += min(0.05, 0.025 * min(rain, 4.0))
    factor += 0.05 if is_day else -0.02
    return min(MAX_GROWTH, max(MIN_GROWTH, factor))


def cold_load(weather) -> float:
    temperature = float(weather['temperature'])
    if temperature >= 5.0:
        return 0.0
    return min(MAX_COLD_LOAD, 0.0035 * (5.0 - temperature) * (1.+min(60.,weather.get('wind',0.))/100.))
