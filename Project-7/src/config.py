"""Project-wide settings: the 16 cities, the study period, API details, paths."""
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "openmeteo"

START_YEAR = 2015
END_YEAR = 2025

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

WEATHER_DAILY = (
    "temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
    "precipitation_sum,wind_speed_10m_max,sunshine_duration"
)
AIR_HOURLY = "pm10,pm2_5,nitrogen_dioxide,ozone"

# Seconds to wait after every API call (the brief asks for at least 1 second).
PAUSE_SECONDS = 1


class City(NamedTuple):
    """One state capital. `slug` is an ASCII name used in raw file names."""

    name: str
    slug: str
    state: str
    latitude: float
    longitude: float


# The 16 state capitals, in the order given in the brief.
CITIES = [
    City("Berlin", "Berlin", "Berlin", 52.5200, 13.4050),
    City("Hamburg", "Hamburg", "Hamburg", 53.5511, 9.9937),
    City("Munich", "Munich", "Bavaria", 48.1351, 11.5820),
    City("Düsseldorf", "Duesseldorf", "North Rhine-Westphalia", 51.2277, 6.7735),
    City("Stuttgart", "Stuttgart", "Baden-Württemberg", 48.7758, 9.1829),
    City("Dresden", "Dresden", "Saxony", 51.0504, 13.7373),
    City("Hannover", "Hannover", "Lower Saxony", 52.3759, 9.7320),
    City("Mainz", "Mainz", "Rhineland-Palatinate", 49.9929, 8.2473),
    City("Wiesbaden", "Wiesbaden", "Hesse", 50.0826, 8.2400),
    City("Saarbrücken", "Saarbruecken", "Saarland", 49.2402, 6.9969),
    City("Kiel", "Kiel", "Schleswig-Holstein", 54.3233, 10.1228),
    City("Schwerin", "Schwerin", "Mecklenburg-Vorpommern", 53.6355, 11.4012),
    City("Potsdam", "Potsdam", "Brandenburg", 52.3906, 13.0645),
    City("Magdeburg", "Magdeburg", "Saxony-Anhalt", 52.1205, 11.6276),
    City("Erfurt", "Erfurt", "Thuringia", 50.9848, 11.0299),
    City("Bremen", "Bremen", "Bremen", 53.0793, 8.8017),
]
