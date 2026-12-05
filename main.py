import asyncio
import base64
import html
import io
import logging
import os
import re
import time
from collections import deque
from datetime import datetime
from urllib.parse import quote

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from ddgs import DDGS
from dotenv import load_dotenv
from openai import AsyncOpenAI


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("teleai")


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
MAX_HISTORY_ITEMS = 40

DEFAULT_SETTINGS = {
    "name": "TeleAI",
    "gender": "Не указан",
    "age": "Не указан",
    "model_key": "20b",
    "clean_ru_no_latex": True,
}

user_requests: dict[int, deque] = {}
user_histories: dict[int, list] = {}
user_settings: dict[int, dict] = {}

bot = Bot(token=TG_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

client = AsyncOpenAI(
    base_url=MODEL_URL,
    api_key=GROQ_API_KEY,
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
    56: "лёгкая ледяная морось",
    57: "сильная ледяная морось",
    61: "небольшой дождь",
    63: "умеренный дождь",
    65: "сильный дождь",
    66: "лёгкий ледяной дождь",
    67: "сильный ледяной дождь",
    71: "небольшой снег",
    73: "умеренный снегопад",
    75: "сильный снегопад",
    77: "снежные зёрна",
    80: "кратковременный ливень",
    81: "умеренный ливень",
    82: "сильный ливень",
    85: "слабый снежный заряд",
    86: "сильный снежный заряд",
    95: "гроза",
    96: "гроза с небольшим градом",
    99: "гроза с сильным градом",
}


async def translate_text(text: str, source_lang: str = "en", target_lang: str = "ru") -> str:
    """Переводит текст через неофициальный Google API (с разбитой ссылкой от обрезки)."""
    if not text:
        return ""
    base_url = fix_url(
        "h t t p s : / / t r a n s l a t e . g o o g l e a p i s . c o m / t r a n s l a t e _ a / s i n g l e"
    )
    params = {
        "client": "gtx",
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": text,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(base_url, params=params, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data and isinstance(data, list) and data[0] and data[0][0]:
                        return data[0][0][0]
    except Exception as e:
        log.warning(f"Ошибка Google Translate: {e}")
    return text


async def fetch_weather_by_coords(lat: float, lon: float, place_label: str = "в указанной точке") -> str:
    """Получает текущую погоду и прогноз на завтра (Open-Meteo + резервный wttr.in)."""
    weather_url = fix_url(
        f"https : // api . open-meteo . com / v1 / forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,apparent_temperature,wind_speed_10m,weather_code"
        "&daily=temperature_2m_max,temperature_2m_min,weather_code&forecast_days=2&timezone=auto"
    )
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(weather_url, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    current = data.get("current", {})
                    temp = current.get("temperature_2m")
                    feels_like = current.get("apparent_temperature")
                    wind_kmh = current.get("wind_speed_10m", 0)
                    wind_ms = round(wind_kmh / 3.6, 1)
                    code = current.get("weather_code", 0)
                    desc = WEATHER_DESCRIPTIONS.get(code, "переменная погода")

                    report = (
                        f"Погода ({place_label}) прямо сейчас:\n"
                        f"• На улице: {desc}\n"
                        f"• Температура: {temp} °C (ощущается как {feels_like} °C)\n"
                        f"• Ветер: {wind_ms} м/с"
                    )

                    daily = data.get("daily", {})
                    max_temps = daily.get("temperature_2m_max", [])
                    min_temps = daily.get("temperature_2m_min", [])
                    daily_codes = daily.get("weather_code", [])
                    if len(max_temps) >= 2 and len(min_temps) >= 2:
                        tomorrow_desc = WEATHER_DESCRIPTIONS.get(daily_codes[1], "переменная погода")
                        report += (
                            f"\n\nПрогноз на завтра:\n"
                            f"• Днём: до {max_temps[1]} °C, ночью: до {min_temps[1]} °C ({tomorrow_desc})"
                        )
                    return report
                else:
                    log.warning(f"Open-Meteo вернул статус {resp.status}")
    except Exception as e:
        log.warning(f"Open-Meteo упал по таймауту или ошибке: {e}")

    # Резервный wttr.in с переводом
    wttr_url = fix_url(f"h t t p s : / / w t t r . i n / {lat},{lon}?format=j1")
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(wttr_url, timeout=10) as resp:
                if resp.status == 200:
                    w_data = await resp.json()
                    curr = w_data["current_condition"][0]
                    temp = curr.get("temp_C")
                    feels = curr.get("FeelsLikeC")
                    wind_ms = round(float(curr.get("windspeedKmph", 0)) / 3.6, 1)

                    desc_list = curr.get("lang_ru")
                    if desc_list and isinstance(desc_list, list):
                        desc = desc_list[0].get("value", "переменная погода")
                    else:
                        eng_desc_list = curr.get("weatherDesc")
                        eng_desc = eng_desc_list[0].get("value", "") if eng_desc_list else ""
                        desc = await translate_text(eng_desc, "en", "ru") if eng_desc else "переменная погода"

                    report = (
                        f"Погода ({place_label}) прямо сейчас:\n"
                        f"• На улице: {desc}\n"
                        f"• Температура: {temp} °C (ощущается как {feels} °C)\n"
                        f"• Ветер: {wind_ms} м/с"
                    )

                    weather_days = w_data.get("weather", [])
                    if len(weather_days) >= 2:
                        t_max = weather_days[1].get("maxtempC")
                        t_min = weather_days[1].get("mintempC")

                        tomorrow_desc_list = weather_days[1].get("lang_ru")
                        if tomorrow_desc_list and isinstance(tomorrow_desc_list, list):
                            tomorrow_desc = tomorrow_desc_list[0].get("value", "")
                        else:
                            eng_tomorrow_list = weather_days[1].get("weatherDesc")
                            eng_tomorrow = eng_tomorrow_list[0].get("value", "") if eng_tomorrow_list else ""
                            tomorrow_desc = await translate_text(eng_tomorrow, "en", "ru") if eng_tomorrow else ""

                        report += f"\n\nПрогноз на завтра:\n• Днём: до {t_max} °C, ночью: до {t_min} °C"
                        if tomorrow_desc:
                            report += f" ({tomorrow_desc})"

                    return report
                else:
                    log.warning(f"wttr.in вернул статус {resp.status}")
    except Exception as e:
        log.warning(f"wttr.in упал по таймауту или ошибке: {e}")

    log.error(f"Все погодные API упали для {place_label}")
    return ""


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
    except Exception as e:
        log.warning(f"Geocoding упал для '{city_name}': {e}")
        return None


# ---------------------------------------------------------------------------
# УЛУЧШЕНИЕ №4: умное извлечение города из запроса о погоде
# ---------------------------------------------------------------------------

# Слова-«шум», которые не могут быть названием города.
WEATHER_STOP_WORDS = {
    # временные маркеры
    "сейчас", "сегодня", "завтра", "послезавтра", "вчера", "утром", "днём", "днем",
    "вечером", "ночью", "завтрашний", "сегодняшний", "текущая", "текущий",
    # общие слова
    "городе", "город", "этом", "этой", "этот", "какая", "какой", "какое", "каков",
    "погода", "погоду", "погоде", "погоды", "погодка", "прогноз", "температура",
    "температуру", "градусы", "градусов", "на", "в", "во", "для", "по", "с", "со",
    "и", "а", "ли", "же", "бы", "у", "к", "ко", "о", "об", "обо", "при", "про",
    "расскажи", "скажи", "подскажи", "покажи", "как", "что", "где", "сколько",
    "будет", "будет ли", "стоит", "ожидается", "можно", "мне", "нам", "тебе",
    "пожалуйста", "плиз", "плииз", "плизки", "плизз",
    # англ.
    "weather", "forecast", "today", "tomorrow", "now", "please", "the", "in", "at",
}

# Предлоги, которые могут стоять перед городом.
CITY_PREPOSITIONS = {"в", "во", "для", "по", "около", "возле", "рядом", "окрестностях", "районе"}


def _clean_weather_query(text: str) -> str:
    """Убирает пунктуацию и нормализует пробелы."""
    clean = re.sub(r"[?!.,;:()\"«»…\-–—]", " ", text)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def _is_probable_city(word: str) -> bool:
    """Проверяет, может ли слово быть частью названия города."""
    if not word:
        return False
    low = word.lower()
    if low in WEATHER_STOP_WORDS:
        return False
    if low in CITY_PREPOSITIONS:
        return False
    # минимум 2 буквы
    if len(low) < 2:
        return False
    return True


def _strip_case_suffix(word: str) -> str:
    """Грубо отсекает падежное окончание, чтобы геокодер нашёл город."""
    suffixes = (
        "ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими",
        "ой", "ей", "ах", "ях", "ом", "ем", "ам", "ям", "ии", "ию",
        "а", "я", "е", "и", "у", "ю", "ы", "о", "ь",
    )
    low = word.lower()
    for suffix in suffixes:
        if low.endswith(suffix) and len(low) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _build_city_candidates(candidate: str) -> list[str]:
    """Генерирует возможные варианты названия города (падежи и т.п.)."""
    candidate = candidate.strip()
    if not candidate:
        return []

    # Разбиваем на слова — название может быть многословным.
    parts = [p for p in candidate.split() if p]

    variants: list[str] = []
    # 1. Полное название как есть.
    variants.append(" ".join(parts))
    # 2. Полное название с отсечённым окончанием у последнего слова.
    if parts:
        stripped_last = _strip_case_suffix(parts[-1])
        if stripped_last != parts[-1]:
            variants.append(" ".join(parts[:-1] + [stripped_last]))
    # 3. Только первое слово (для случаев «Москва река» и т.п.).
    if len(parts) > 1:
        variants.append(parts[0])
        stripped_first = _strip_case_suffix(parts[0])
        if stripped_first != parts[0]:
            variants.append(stripped_first)
    # 4. Отсечение окончания у первого слова (если однословное).
    if len(parts) == 1:
        stripped = _strip_case_suffix(parts[0])
        if stripped != parts[0]:
            variants.append(stripped)

    # Дедупликация с сохранением порядка.
    seen = set()
    result = []
    for v in variants:
        key = v.lower().strip()
        if key and key not in seen:
            seen.add(key)
            result.append(v.strip())
    return result


def extract_city_from_weather_query(text: str) -> str | None:
    """
    Вытаскивает название города из вопроса о погоде.

    Поддерживает:
      • «какая погода в Москве завтра?»
      • «погода Москва»
      • «узнай погоду в Нижнем Новгороде»
      • «погода в Санкт-Петербурге на сегодня»
      • «what is the weather in London»
    """
    if not text:
        return None

    clean = _clean_weather_query(text)
    if not clean:
        return None

    # 1. Явный шаблон: «погода/прогноз ... (в|во|для|по|около) <город>».
    prep_pattern = re.compile(
        r"(?:погод\w*|прогноз\w*)[^.!?]{0,40}?\b(в|во|для|по|около|возле|рядом\s+с)\b\s+([А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]+(?:\s+[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]+){0,3})",
        re.IGNORECASE,
    )
    m = prep_pattern.search(clean)
    if m:
        candidate = m.group(2).strip()
        words = [w for w in candidate.split() if _is_probable_city(w)]
        if words:
            return " ".join(words)

    # 2. Шаблон без предлога: «погода Москва», «прогноз Москва завтра».
    no_prep_pattern = re.compile(
        r"(?:погод\w*|прогноз\w*)\s+([А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]+(?:\s+[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]+){0,3})",
        re.IGNORECASE,
    )
    m = no_prep_pattern.search(clean)
    if m:
        candidate = m.group(1).strip()
        words = [w for w in candidate.split() if _is_probable_city(w)]
        if words:
            return " ".join(words)

    # 3. Английский вариант: «weather in London».
    en_pattern = re.compile(
        r"weather\s+(?:in|at|for)\s+([A-Za-z][A-Za-z\-]+(?:\s+[A-Za-z][A-Za-z\-]+){0,3})",
        re.IGNORECASE,
    )
    m = en_pattern.search(clean)
    if m:
        candidate = m.group(1).strip()
        words = [w for w in candidate.split() if _is_probable_city(w)]
        if words:
            return " ".join(words)

    # 4. Фолбэк: если в тексте есть слово «погода», но город не распознан —
    #    пробуем взять первое «похожее на город» слово, кроме служебных.
    if re.search(r"погод", clean, re.IGNORECASE):
        words = [w for w in clean.split() if _is_probable_city(w)]
        # Отфильтровываем слова, начинающиеся с маленькой буквы посреди фразы —
        # маловероятно, что это имя собственное.
        proper = [w for w in words if w[:1].isupper() or w.isupper()]
        if proper:
            return proper[0]

    return None


# ---------------------------------------------------------------------------
# Конец улучшения №4
# ---------------------------------------------------------------------------


async def fetch_weather_for_query(raw_city: str) -> str | None:
    """Пробует несколько вариантов названия города, пока не найдёт погоду."""
    for candidate in _build_city_candidates(raw_city):
        weather = await fetch_weather_by_city(candidate)
        if weather:
            return weather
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
    except Exception as e:
        log.warning(f"Web search упал: {e}")
        return ""


async def search_web(query: str) -> str:
    """Асинхронная обёртка для поиска актуальной информации в интернете."""
    return await asyncio.to_thread(_sync_web_search, query)


def get_user_config(user_id: int) -> dict:
    if user_id not in user_settings:
        user_settings[user_id] = dict(DEFAULT_SETTINGS)
    return user_settings[user_id]


def build_system_prompt(user_id: int) -> dict:
    """Формирует системный промпт без лишней лирики, но с актуальной датой."""
    cfg = get_user_config(user_id)
    name = cfg["name"]
    gender = cfg["gender"]
    age = cfg["age"]

    persona_parts = [f"Тебя зовут {name}."]
    if gender != "Не указан":
        persona_parts.append(f"Твой пол: {gender} (используй соответствующие окончания в речи).")
    if age != "Не указан":
        persona_parts.append(f"Твой возраст: {age} лет (общайся соответственно этому возрасту).")

    persona_text = " ".join(persona_parts)

    if cfg.get("clean_ru_no_latex", True):
        style_rules = (
            "Отвечай исключительно на грамотном, естественном русском языке. "
            "Не используй LaTeX-разметку (символы $, \\(, \\), \\frac и т.д.) — пиши математические формулы простым текстом или стандартными символами (например, 10^20, 1/2, x^2). "
        )
    else:
        style_rules = "Отвечай чётко, по делу и на языке пользователя. "

    now = datetime.now()
    months = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
    current_date_str = f"{now.day} {months[now.month - 1]} {now.year} года"

    return {
        "role": "system",
        "content": (
            f"Сегодняшняя дата: {current_date_str}. "
            f"{persona_text} "
            "Ты умный и полезный ИИ-ассистент в Telegram. Ты умеешь работать с текстом, картинками, голосовыми сообщениями, поиском в интернете и погодой. "
            "СТРОГОЕ ПРАВИЛО: никогда не упоминай, на какой языковой модели ты работаешь, "
            "не называй OpenAI, GPT, OSS, Qwen, Whisper, Groq или любые технические названия моделей и провайдеров. "
            f"Если спросят, кто ты или на чём работаешь — отвечай только, что ты {name}. "
            f"ВАЖНО: Если ты используешь результаты поиска в интернете, игнорируй даты из этих текстов, если они отличаются от сегодняшней. Всегда считай, что сегодня {current_date_str}. "
            f"{style_rules}"
        ),
    }


def get_settings_keyboard(user_id: int) -> InlineKeyboardMarkup:
    cfg = get_user_config(user_id)
    model_label = AVAILABLE_TEXT_MODELS[cfg["model_key"]][0]
    ru_mode_label = "Вкл" if cfg.get("clean_ru_no_latex", True) else "Выкл"

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Имя: {cfg['name']}", callback_data="set_name")],
        [
            InlineKeyboardButton(text="Пол: Мужской", callback_data="gender_male"),
            InlineKeyboardButton(text="Пол: Женский", callback_data="gender_female"),
        ],
        [InlineKeyboardButton(text=f"Возраст: {cfg['age']}", callback_data="set_age")],
        [InlineKeyboardButton(text=f"Модель: {model_label}", callback_data="toggle_model")],
        [InlineKeyboardButton(text=f"Грамотный русский + без LaTeX: {ru_mode_label}", callback_data="toggle_ru_mode")],
        [InlineKeyboardButton(text="Сбросить настройки по умолчанию", callback_data="reset_settings")],
    ])


def get_settings_text(user_id: int) -> str:
    cfg = get_user_config(user_id)
    model_label = AVAILABLE_TEXT_MODELS[cfg["model_key"]][0]
    ru_mode_label = "Вкл" if cfg.get("clean_ru_no_latex", True) else "Выкл"
    return (
        "⚙️ <b>Персональные настройки бота</b>\n\n"
        f"• <b>Имя:</b> {html.escape(cfg['name'])}\n"
        f"• <b>Пол:</b> {html.escape(cfg['gender'])}\n"
        f"• <b>Возраст:</b> {html.escape(cfg['age'])}\n"
        f"• <b>Текстовая модель:</b> {html.escape(model_label)}\n"
        f"• <b>Грамотный русский + без LaTeX:</b> {ru_mode_label}\n\n"
        "Нажми на нужную кнопку ниже, чтобы изменить параметр:"
    )


def can_user_send_message(user_id: int, consume: bool = True) -> tuple[bool, int]:
    now = time.time()
    if user_id not in user_requests:
        user_requests[user_id] = deque()
    timestamps = user_requests[user_id]
    while timestamps and now - timestamps[0] > WINDOW_SECONDS:
        timestamps.popleft()
    if len(timestamps) >= MAX_MESSAGES_PER_USER_HOUR:
        wait_seconds = int(WINDOW_SECONDS - (now - timestamps[0])) + 1
        wait_minutes = max(1, (wait_seconds + 59) // 60)
        return False, wait_minutes
    if consume:
        timestamps.append(now)
    return True, 0


def trim_history(user_id: int) -> None:
    history = user_histories.get(user_id)
    if history and len(history) > MAX_HISTORY_ITEMS:
        user_histories[user_id] = history[-MAX_HISTORY_ITEMS:]


async def send_long_text(message: types.Message, text: str) -> None:
    safe = html.escape(text)
    for i in range(0, len(safe), 4000):
        await message.answer(safe[i:i + 4000], parse_mode="HTML")


@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    user_histories[user_id] = []
    cfg = get_user_config(user_id)
    await message.answer(
        f"Привет! Я {html.escape(cfg['name'])}.\n"
        "Пиши любой вопрос, записывай голосовое, скидывай картинку или отправь геопозицию.\n\n"
        "Команды:\n"
        "/search [запрос] — найти информацию в интернете\n"
        "/settings — настроить имя, пол, возраст, модель и стиль речи\n"
        "/clear — сбросить память диалога"
    )


@dp.message(Command("clear"))
async def cmd_clear(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    user_histories[user_id] = []
    await message.answer("Память диалога очищена.")


@dp.message(Command("settings"))
async def cmd_settings(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    await message.answer(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )


@dp.message(Command("search"))
async def cmd_search(message: types.Message):
    user_id = message.from_user.id
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer(
            "Напиши после команды, что найти в интернете, например:\n"
            "<code>/search курс доллара сегодня</code>",
            parse_mode="HTML",
        )
        return

    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(f"Лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час) исчерпан. Попробуй через {wait_minutes} мин.")
        return

    query = parts[1].strip()
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    search_results = await search_web(query)
    if not search_results:
        await message.answer("По этому запросу ничего не нашлось.")
        return

    if user_id not in user_histories:
        user_histories[user_id] = []

    cfg = get_user_config(user_id)
    selected_text_model = AVAILABLE_TEXT_MODELS[cfg["model_key"]][1]
    system_prompt = build_system_prompt(user_id)

    augmented_prompt = (
        f"Запрос пользователя: {query}\n\n"
        f"[Результаты поиска в интернете:\n{search_results}]\n\n"
        "Ответь пользователю на основе этих данных."
    )
    user_histories[user_id].append({"role": "user", "content": augmented_prompt})
    trim_history(user_id)
    messages_payload = [system_prompt] + user_histories[user_id][-12:]

    try:
        response = await client.chat.completions.create(
            model=selected_text_model,
            messages=messages_payload,
            temperature=0.6,
            max_tokens=2048,
        )
        reply_text = response.choices[0].message.content
        user_histories[user_id].append({"role": "assistant", "content": reply_text})
        trim_history(user_id)
        await send_long_text(message, reply_text)
    except Exception as e:
        log.exception(f"Ошибка в /search: {e}")
        await message.answer("Не получилось обработать поиск.")


@dp.callback_query(F.data == "set_name")
async def cb_set_name(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(SettingsStates.waiting_for_name)
    await callback.message.answer("Напиши новое имя для бота:")
    await callback.answer()


@dp.message(SettingsStates.waiting_for_name, F.text)
async def process_new_name(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    cfg = get_user_config(user_id)
    cfg["name"] = message.text.strip()[:30] or "TeleAI"
    await state.clear()
    await message.answer(
        f"Готово. Теперь меня зовут <b>{html.escape(cfg['name'])}</b>.\n\n" + get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "set_age")
async def cb_set_age(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(SettingsStates.waiting_for_age)
    await callback.message.answer("Напиши, сколько лет должно быть боту (числом):")
    await callback.answer()


@dp.message(SettingsStates.waiting_for_age, F.text)
async def process_new_age(message: types.Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("Введи возраст числом.")
        return
    user_id = message.from_user.id
    cfg = get_user_config(user_id)
    cfg["age"] = message.text.strip()[:3]
    await state.clear()
    await message.answer(
        "Возраст обновлён.\n\n" + get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.in_({"gender_male", "gender_female"}))
async def cb_set_gender(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_config(user_id)
    cfg["gender"] = "Мужской" if callback.data == "gender_male" else "Женский"
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )
    await callback.answer("Пол обновлён.")


@dp.callback_query(F.data == "toggle_model")
async def cb_toggle_model(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_config(user_id)
    cfg["model_key"] = "120b" if cfg["model_key"] == "20b" else "20b"
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )
    await callback.answer("Модель переключена.")


@dp.callback_query(F.data == "toggle_ru_mode")
async def cb_toggle_ru_mode(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_config(user_id)
    cfg["clean_ru_no_latex"] = not cfg.get("clean_ru_no_latex", True)
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )
    await callback.answer("Режим переключён.")


@dp.callback_query(F.data == "reset_settings")
async def cb_reset_settings(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_settings[user_id] = dict(DEFAULT_SETTINGS)
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="HTML",
    )
    await callback.answer("Настройки сброшены.")


@dp.message(F.location)
async def handle_location(message: types.Message):
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(f"Лимит исчерпан. Попробуй через {wait_minutes} мин.")
        return

    lat = message.location.latitude
    lon = message.location.longitude

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    weather_report = await fetch_weather_by_coords(lat, lon, place_label="по геолокации")
    if weather_report:
        await message.answer(weather_report)
    else:
        await message.answer("Не удалось получить данные о погоде для вашей геолокации.")


@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(f"Лимит исчерпан. Попробуй через {wait_minutes} мин.")
        return

    if user_id not in user_histories:
        user_histories[user_id] = []

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    try:
        media = message.voice or message.audio
        buffer = io.BytesIO()
        await bot.download(media, destination=buffer)
        buffer.seek(0)
        buffer.name = "voice.ogg" if message.voice else (message.audio.file_name or "audio.mp3")

        transcription = await client.audio.transcriptions.create(
            file=buffer,
            model=AUDIO_MODEL_NAME,
            language="ru",
        )
        recognized_text = transcription.text.strip()

        if not recognized_text:
            await message.answer("Не удалось разобрать слова. Попробуй еще раз.")
            return

        cfg = get_user_config(user_id)
        selected_text_model = AVAILABLE_TEXT_MODELS[cfg["model_key"]][1]
        system_prompt = build_system_prompt(user_id)

        user_histories[user_id].append({"role": "user", "content": recognized_text})
        trim_history(user_id)
        messages_payload = [system_prompt] + user_histories[user_id][-12:]

        response = await client.chat.completions.create(
            model=selected_text_model,
            messages=messages_payload,
            temperature=0.7,
            max_tokens=2048,
        )

        reply_text = response.choices[0].message.content
        user_histories[user_id].append({"role": "assistant", "content": reply_text})
        trim_history(user_id)
        await send_long_text(message, reply_text)

    except Exception as e:
        log.exception(f"Ошибка в handle_voice: {e}")
        await message.answer("Не получилось обработать голосовое сообщение.")


@dp.message(F.photo)
async def handle_photo(message: types.Message):
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(f"Лимит исчерпан. Попробуй через {wait_minutes} мин.")
        return

    if user_id not in user_histories:
        user_histories[user_id] = []

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    try:
        photo = message.photo[-1]
        buffer = io.BytesIO()
        await bot.download(photo, destination=buffer)
        image_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

        caption_text = message.caption or "Посмотри на это изображение и подробно ответь, что на нём происходит."

        vision_message = {
            "role": "user",
            "content": [
                {"type": "text", "text": caption_text},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{image_base64}"
                    },
                },
            ],
        }

        system_prompt = build_system_prompt(user_id)
        messages_payload = [system_prompt] + user_histories[user_id][-8:] + [vision_message]

        response = await client.chat.completions.create(
            model=VISION_MODEL_NAME,
            messages=messages_payload,
            temperature=0.7,
            max_tokens=2048,
        )

        reply_text = response.choices[0].message.content

        user_histories[user_id].append({"role": "user", "content": f"[Фото]: {caption_text}"})
        user_histories[user_id].append({"role": "assistant", "content": reply_text})
        trim_history(user_id)

        await send_long_text(message, reply_text)

    except Exception as e:
        log.exception(f"Ошибка в handle_photo: {e}")
        await message.answer("Не получилось обработать картинку.")


@dp.message(F.text)
async def handle_message(message: types.Message):
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(f"Лимит исчерпан. Попробуй через {wait_minutes} мин.")
        return

    text_stripped = message.text.strip()
    text_lower = text_stripped.lower()

    if user_id not in user_histories:
        user_histories[user_id] = []

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    extra_context = ""

    # 1. Проверяем, не спрашивает ли пользователь погоду
    if "погод" in text_lower or "weather" in text_lower:
        city_name = extract_city_from_weather_query(text_stripped)
        if city_name:
            log.info(f"Распознан город для погоды: {city_name!r} (из запроса: {text_stripped!r})")
            live_weather = await fetch_weather_for_query(city_name)
            if live_weather:
                extra_context = f"\n[Актуальная сводка погоды для ответа пользователю:\n{live_weather}]"
            else:
                # Если API упали, ищем погоду через поисковик с текущим годом
                current_year = datetime.now().year
                log.info(f"API погоды не ответили, ищу через поиск: {city_name} ({current_year})")
                web_weather = await search_web(f"погода в {city_name} точный прогноз на завтра {current_year}")
                if web_weather:
                    extra_context = f"\n[Данные о погоде из поиска:\n{web_weather}]"

    # 2. Проверяем триггеры поиска в интернете
    search_triggers = (
        "найди в интернете", "поищи в интернете", "погугли",
        "последние новости", "курс доллара", "курс евро", "что нового",
    )
    if not extra_context and any(trigger in text_lower for trigger in search_triggers):
        web_results = await search_web(text_stripped)
        if web_results:
            extra_context = f"\n[Результаты поиска в интернете:\n{web_results}]"

    cfg = get_user_config(user_id)
    selected_text_model = AVAILABLE_TEXT_MODELS[cfg["model_key"]][1]
    system_prompt = build_system_prompt(user_id)

    user_histories[user_id].append({"role": "user", "content": text_stripped + extra_context})
    trim_history(user_id)
    messages_payload = [system_prompt] + user_histories[user_id][-12:]

    try:
        response = await client.chat.completions.create(
            model=selected_text_model,
            messages=messages_payload,
            temperature=0.7,
            max_tokens=2048,
        )

        reply_text = response.choices[0].message.content
        user_histories[user_id].append({"role": "assistant", "content": reply_text})
        trim_history(user_id)

        await send_long_text(message, reply_text)

    except Exception as e:
        log.exception(f"Ошибка в handle_message: {e}")
        await message.answer("Произошла ошибка при генерации ответа.")


async def health_check(request):
    return web.Response(text="TeleAI is running!")


async def start_web_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    return runner


async def main():
    runner = await start_web_server()
    print(f"Сервер TeleAI запущен! Лимит: {MAX_MESSAGES_PER_USER_HOUR} сообщ./час")
    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
