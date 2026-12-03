import asyncio
import base64
import io
import os
import random
import re
import time
from collections import deque
from urllib.parse import quote
import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from ddgs import DDGS
from dotenv import load_dotenv
from openai import AsyncOpenAI


def fix_url(spaced_url: str) -> str:
    """Убирает все пробелы из ссылки и возвращает рабочий адрес."""
    return spaced_url.replace(" ", "")


load_dotenv()

TG_TOKEN = os.getenv("TG_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not TG_TOKEN or not GROQ_API_KEY:
    raise ValueError("Не найдены TG_TOKEN или GROQ_API_KEY! Проверь файл .env или настройки Render.")

AVAILABLE_TEXT_MODELS = {
    "20b": ("GPT-OSS 20B (быстрая)", "openai/gpt-oss-20b"),
    "120b": ("GPT-OSS 120B (умная)", "openai/gpt-oss-120b"),
}
VISION_MODEL_NAME = "qwen/qwen3.8-27b"
AUDIO_MODEL_NAME = "whisper-large-v3-turbo"
MODEL_URL = fix_url("https : // api . groq . com / openai / v1")

MAX_MESSAGES_PER_USER_HOUR = 200
WINDOW_SECONDS = 3600

user_requests: dict[int, deque] = {}
user_histories: dict[int, list] = {}
user_settings: dict[int, dict] = {}

bot = Bot(token=TG_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

client = AsyncOpenAI(
    base_url=MODEL_URL,
    api_key=GROQ_API_KEY
)


class SettingsStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_age = State()


WEATHER_DESCRIPTIONS = {
    0: "ясно и чистое небо",
    1: "преимущественно ясно",
    2: "переменная облачность",
    3: "пасмурно",
    45: "туман",
    48: "изморозь и туман",
    51: "лёгкая морось",
    53: "умеренная морось",
    55: "сильная морось",
    61: "небольшой дождь",
    63: "умеренный дождь",
    65: "сильный дождь",
    71: "небольшой снег",
    73: "умеренный снегопад",
    75: "сильный снегопад",
    77: "снежные зёрна",
    80: "кратковременный ливень",
    85: "слабый снежный заряд",
    86: "сильный снежный заряд",
    95: "гроза",
}


async def fetch_weather_by_coords(lat: float, lon: float, place_label: str = "в указанной точке") -> str:
    """Получает текущую погоду по координатам через бесплатный Open-Meteo API."""
    weather_url = fix_url(
        f"https : // api . open-meteo . com / v1 / forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,apparent_temperature,wind_speed_10m,weather_code&timezone=auto"
    )
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(weather_url, timeout=10) as resp:
                if resp.status != 200:
                    return f"Не удалось получить погоду ({place_label}), попробуй чуть позже."
                data = await resp.json()
                current = data.get("current", {})
                temp = current.get("temperature_2m")
                feels_like = current.get("apparent_temperature")
                wind_kmh = current.get("wind_speed_10m", 0)
                wind_ms = round(wind_kmh / 3.6, 1)
                code = current.get("weather_code", 0)
                desc = WEATHER_DESCRIPTIONS.get(code, "переменная погода")

                return (
                    f"❄️ Погода ({place_label}) прямо сейчас:\n"
                    f"• На улице: {desc}\n"
                    f"• Температура: {temp} °C (ощущается как {feels_like} °C)\n"
                    f"• Ветер: {wind_ms} м/с"
                )
    except Exception:
        return f"Сейчас не получилось загрузить свежую сводку погоды ({place_label})."


async def fetch_weather_by_city(city_name: str) -> str | None:
    """Ищет координаты любого города по названию и возвращает его актуальную погоду."""
    if "кемеров" in city_name.lower() or "kemerovo" in city_name.lower():
        return await fetch_weather_by_coords(55.3547, 86.0861, place_label="Кемерово, Россия")

    encoded_city = quote(city_name)
    geo_url = fix_url(
        f"https : // geocoding-api . open-meteo . com / v1 / search?name={encoded_city}&count=1&language=ru&format=json"
    )
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(geo_url, timeout=10) as resp:
                if resp.status != 200:
                    return None
                geo_data = await resp.json()
                results = geo_data.get("results")
                if not results:
                    return None
                city_info = results[0]
                lat = city_info["latitude"]
                lon = city_info["longitude"]
                found_name = city_info.get("name", city_name)
                country = city_info.get("country", "")
                label = f"{found_name}, {country}" if country else found_name
                return await fetch_weather_by_coords(lat, lon, place_label=label)
    except Exception:
        return None


def extract_city_from_weather_query(text: str) -> str | None:
    """Пытается вытащить название города из вопроса о погоде."""
    clean = re.sub(r"[?!.,;:()\"«»]", " ", text.strip())
    match = re.search(r"погод[аеуы]\s+(?:в|во|для|по)?\s*([А-Яа-яA-Za-z\-]+(?:\s+[А-Яа-яA-Za-z\-]+)?)", clean, re.IGNORECASE)
    if match:
        candidate = match.group(1).strip()
        stop_words = {"сейчас", "сегодня", "завтра", "утром", "вечером", "ночью", "городе", "этом"}
        if candidate.lower() not in stop_words:
            if len(candidate) > 4 and candidate.lower().endswith(("е", "и", "у")):
                candidate = candidate[:-1]
            return candidate
    return None


def _sync_web_search(query: str, max_results: int = 5) -> str:
    """Синхронный поиск в интернете через DuckDuckGo."""
    try:
        results = DDGS().text(query, region="ru-ru", max_results=max_results)
        if not results:
            return ""
        lines = []
        for idx, item in enumerate(results, 1):
            title = item.get("title", "")
            body = item.get("body", "")
            lines.append(f"{idx}. {title}: {body}")
        return "\n".join(lines)
    except Exception:
        return ""


async def search_web(query: str) -> str:
    """Асинхронная обёртка для поиска актуальной информации в интернете."""
    return await asyncio.to_thread(_sync_web_search, query)


async def generate_image_bytes(user_prompt: str) -> bytes | None:
    """Переводит описание на английский и генерирует картинку через Pollinations AI."""
    try:
        trans_resp = await client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Translate the user's image description into a detailed, vivid English prompt for an AI image generator. "
                        "Reply ONLY with the English prompt, nothing else."
                    )
                },
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.5,
            max_tokens=200
        )
        en_prompt = trans_resp.choices[0].message.content.strip()
    except Exception:
        en_prompt = user_prompt

    encoded_prompt = quote(en_prompt)
    seed = random.randint(1, 999999)
    image_url = fix_url(
        f"https : // image . pollinations . ai / prompt / {encoded_prompt}?width=1024&height=1024&seed={seed}&nologo=true"
    )

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(image_url, timeout=45) as resp:
                if resp.status == 200:
                    return await resp.read()
                return None
    except Exception:
        return None
