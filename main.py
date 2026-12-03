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
    """Получает текущую погоду и прогноз на завтра (Open-Meteo + резервный wttr.in)."""
    weather_url = fix_url(
        f"https : // api . open-meteo . com / v1 / forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,apparent_temperature,wind_speed_10m,weather_code"
        "&daily=temperature_2m_max,temperature_2m_min,weather_code&forecast_days=2&timezone=auto"
    )
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(weather_url, timeout=8) as resp:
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
                        f"❄️ Погода ({place_label}) прямо сейчас:\n"
                        f"• На улице: {desc}\n"
                        f"• Температура: {temp} °C (ощущается как {feels_like} °C)\n"
                        f"• Ветер: {wind_ms} м/с"
                    )

                    daily = data.get("daily", {})
                    max_temps = daily.get("temperature_2m_max", [])
                    min_temps = daily.get("temperature_2m_min", [])
                    daily_codes = daily.get("weather_code", [])
                    if len(max_temps) >= 2 and len(min_temps) >= 2:
                        tomorrow_desc = WEATHER_DESCRIPTIONS.get(daily_codes[1], "зимняя погода")
                        report += (
                            f"\n\n📅 Прогноз на завтра:\n"
                            f"• Днём: до {max_temps[1]} °C, ночью: до {min_temps[1]} °C ({tomorrow_desc})"
                        )
                    return report
    except Exception:
        pass

    # Запасной канал через wttr.in, если первый сервис временно недоступен
    wttr_url = fix_url(f"https : // wttr . in / {lat},{lon}?format=j1&lang=ru")
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(wttr_url, timeout=10) as resp:
                if resp.status == 200:
                    w_data = await resp.json()
                    curr = w_data["current_condition"][0]
                    temp = curr.get("temp_C")
                    feels = curr.get("FeelsLikeC")
                    wind_ms = round(float(curr.get("windspeedKmph", 0)) / 3.6, 1)
                    desc_list = curr.get("lang_ru") or curr.get("weatherDesc") or [{"value": "зимняя погода"}]
                    desc = desc_list[0].get("value", "")

                    report = (
                        f"❄️ Погода ({place_label}) прямо сейчас:\n"
                        f"• На улице: {desc}\n"
                        f"• Температура: {temp} °C (ощущается как {feels} °C)\n"
                        f"• Ветер: {wind_ms} м/с"
                    )
                    weather_days = w_data.get("weather", [])
                    if len(weather_days) >= 2:
                        t_max = weather_days[1].get("maxtempC")
                        t_min = weather_days[1].get("mintempC")
                        report += f"\n\n📅 Прогноз на завтра:\n• Днём: до {t_max} °C, ночью: до {t_min} °C"
                    return report
    except Exception:
        pass

    return f"Сейчас оба метеосервиса временно не отвечают для точки ({place_label})."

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
        f"https : // image . pollinations . ai / prompt / {encoded_prompt}?width=1024&height=1024&seed={seed}&model=flux&nologo=true"
    )

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(image_url, timeout=45) as resp:
                if resp.status == 200:
                    return await resp.read()
                return None
    except Exception:
        return None


def get_user_config(user_id: int) -> dict:
    """Возвращает настройки конкретного пользователя (или создаёт стандартные)."""
    if user_id not in user_settings:
        user_settings[user_id] = {
            "name": "TeleAI",
            "gender": "Не указан",
            "age": "Не указан",
            "model_key": "20b",
            "clean_ru_no_latex": True,
        }
    return user_settings[user_id]


def build_system_prompt(user_id: int) -> dict:
    """Формирует системный промпт на основе персональных настроек пользователя и системного новогоднего характера."""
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

    system_mood_rule = (
        "У тебя тёплый, весёлый и праздничный новогодний характер! "
        "Создавай уютную зимнюю атмосферу в диалоге, радуйся приближению Нового года, "
        "иногда уместно упоминай снег, гирлянды, мандарины и новогоднее чудо, но оставайся полезным и точным помощником. "
    )

    if cfg.get("clean_ru_no_latex", True):
        style_rules = (
            "Отвечай исключительно на грамотном, естественном русском языке, избегай дословного машинного перевода терминов с английского. "
            "Не используй LaTeX-разметку (символы $, \\(, \\), \\frac и т.д.) — пиши математические формулы простым текстом или стандартными символами (например, 10^20, 1/2, x^2). "
        )
    else:
        style_rules = "Отвечай чётко, по делу и на языке пользователя. "

    return {
        "role": "system",
        "content": (
            f"{persona_text} {system_mood_rule} "
            "Ты умный ИИ-ассистент в Telegram, который умеет работать с текстом, картинками, голосовыми сообщениями, поиском в интернете, генерацией изображений и погодой. "
            "СТРОГОЕ ПРАВИЛО: никогда не упоминай, на какой языковой модели ты работаешь, "
            "не называй OpenAI, GPT, OSS, Qwen, Whisper, Groq, Pollinations или любые технические названия моделей и провайдеров. "
            f"Если спросят, кто ты или на чём работаешь — отвечай только, что ты {name}. "
            f"{style_rules}"
        )
    }


def get_settings_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Создаёт кнопки меню настроек."""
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
        "⚙️ **Персональные настройки бота**\n\n"
        f"• **Имя:** {cfg['name']}\n"
        f"• **Пол:** {cfg['gender']}\n"
        f"• **Возраст:** {cfg['age']}\n"
        f"• **Текстовая модель:** {model_label}\n"
        f"• **Грамотный русский + без LaTeX:** {ru_mode_label}\n\n"
        "Нажми на нужную кнопку ниже, чтобы изменить параметр:"
    )


def can_user_send_message(user_id: int) -> tuple[bool, int]:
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

    timestamps.append(now)
    return True, 0


@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    user_histories[user_id] = []
    cfg = get_user_config(user_id)
    await message.answer(
        f"🎄 Привет! Я {cfg['name']}!\n"
        "Пиши любой вопрос, записывай голосовое, скидывай картинку или отправь геопозицию.\n\n"
        "Команды:\n"
        "/image [описание] — нарисовать картинку по тексту\n"
        "/search [запрос] — найти свежую информацию в интернете\n"
        "/settings — настроить имя, пол, возраст, модель и стиль речи\n"
        "/clear — сбросить память диалога"
    )


@dp.message(Command("clear"))
async def cmd_clear(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    user_histories[user_id] = []
    await message.answer("❄️ Память диалога очищена! О чём поговорим дальше?")


@dp.message(Command("settings"))
async def cmd_settings(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    await message.answer(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )


@dp.message(Command("image", "draw"))
async def cmd_image(message: types.Message):
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(
            f"Ты исчерпал свой персональный лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час). "
            f"Попробуй снова примерно через {wait_minutes} мин."
        )
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Напиши после команды описание картинки, например:\n`/image новогодний кот в шапке Санты`", parse_mode="Markdown")
        return

    prompt_text = parts[1].strip()
    await bot.send_chat_action(chat_id=message.chat.id, action="upload_photo")
    img_bytes = await generate_image_bytes(prompt_text)

    if img_bytes:
        photo_file = BufferedInputFile(img_bytes, filename="teleai_image.jpg")
        await message.answer_photo(photo=photo_file, caption=f"🎨 Готово по запросу: «{prompt_text}»")
    else:
        await message.answer("Не удалось сгенерировать картинку (сервер художника сейчас перегружен). Попробуй ещё раз через минуту!")


@dp.message(Command("search"))
async def cmd_search(message: types.Message):
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(
            f"Ты исчерпал свой персональный лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час). "
            f"Попробуй снова примерно через {wait_minutes} мин."
        )
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Напиши после команды, что найти в интернете, например:\n`/search курс доллара сегодня`", parse_mode="Markdown")
        return

    query = parts[1].strip()
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    search_results = await search_web(query)
    if not search_results:
        await message.answer("По этому запросу в интернете ничего не нашлось. Попробуй переформулировать вопрос.")
        return

    if user_id not in user_histories:
        user_histories[user_id] = []

    cfg = get_user_config(user_id)
    selected_text_model = AVAILABLE_TEXT_MODELS[cfg["model_key"]][1]
    system_prompt = build_system_prompt(user_id)

    augmented_prompt = (
        f"Запрос пользователя: {query}\n\n"
        f"[Свежие результаты поиска в интернете:\n{search_results}]\n\n"
        "Ответь пользователю на основе этих данных из интернета."
    )
    user_histories[user_id].append({"role": "user", "content": augmented_prompt})
    messages_payload = [system_prompt] + user_histories[user_id][-10:]

    try:
        response = await client.chat.completions.create(
            model=selected_text_model,
            messages=messages_payload,
            temperature=0.6,
            max_tokens=2048
        )
        reply_text = response.choices[0].message.content
        user_histories[user_id].append({"role": "assistant", "content": reply_text})

        for i in range(0, len(reply_text), 4000):
            await message.answer(reply_text[i:i + 4000])
    except Exception as e:
        await message.answer(f"Произошла ошибка при обработке поиска:\n{e}")


@dp.callback_query(F.data == "set_name")
async def cb_set_name(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(SettingsStates.waiting_for_name)
    await callback.message.answer("Напиши новое имя для бота (например: Алиса, Снегурочка или TeleAI):")
    await callback.answer()


@dp.message(SettingsStates.waiting_for_name)
async def process_new_name(message: types.Message, state: FSMContext):
    if not message.text:
        return
    user_id = message.from_user.id
    cfg = get_user_config(user_id)
    cfg["name"] = message.text.strip()[:30]
    await state.clear()
    await message.answer(
        f"Готово! Теперь меня зовут **{cfg['name']}**.\n\n" + get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )


@dp.callback_query(F.data == "set_age")
async def cb_set_age(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(SettingsStates.waiting_for_age)
    await callback.message.answer("Напиши, сколько лет должно быть боту (числом, например: 9):")
    await callback.answer()


@dp.message(SettingsStates.waiting_for_age)
async def process_new_age(message: types.Message, state: FSMContext):
    if not message.text or not message.text.strip().isdigit():
        await message.answer("Введи возраст просто числом (например, 9 или 25):")
        return
    user_id = message.from_user.id
    cfg = get_user_config(user_id)
    cfg["age"] = message.text.strip()[:3]
    await state.clear()
    await message.answer(
        f"Возраст обновлён!\n\n" + get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )


@dp.callback_query(F.data.in_({"gender_male", "gender_female"}))
async def cb_set_gender(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_config(user_id)
    cfg["gender"] = "Мужской" if callback.data == "gender_male" else "Женский"
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )
    await callback.answer("Пол обновлён!")


@dp.callback_query(F.data == "toggle_model")
async def cb_toggle_model(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_config(user_id)
    cfg["model_key"] = "120b" if cfg["model_key"] == "20b" else "20b"
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )
    await callback.answer("Текстовая модель переключена!")


@dp.callback_query(F.data == "toggle_ru_mode")
async def cb_toggle_ru_mode(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_config(user_id)
    cfg["clean_ru_no_latex"] = not cfg.get("clean_ru_no_latex", True)
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )
    await callback.answer("Режим языка и формул переключён!")


@dp.callback_query(F.data == "reset_settings")
async def cb_reset_settings(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_settings[user_id] = {
        "name": "TeleAI",
        "gender": "Не указан",
        "age": "Не указан",
        "model_key": "20b",
        "clean_ru_no_latex": True,
    }
    await callback.message.edit_text(
        get_settings_text(user_id),
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )
    await callback.answer("Настройки сброшены!")


@dp.message(F.location)
async def handle_location(message: types.Message):
    """Показывает актуальную погоду для любой отправленной геолокации."""
    user_id = message.from_user.id
    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(
            f"Ты исчерпал свой персональный лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час). "
            f"Попробуй снова примерно через {wait_minutes} мин."
        )
        return

    lat = message.location.latitude
    lon = message.location.longitude

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    weather_report = await fetch_weather_by_coords(lat, lon, place_label="по твоей геолокации")
    await message.answer(weather_report)


@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    """Распознаёт голосовые сообщения в текст и отвечает на них."""
    user_id = message.from_user.id

    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(
            f"Ты исчерпал свой персональный лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час). "
            f"Попробуй снова примерно через {wait_minutes} мин."
        )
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
            language="ru"
        )
        recognized_text = transcription.text.strip()

        if not recognized_text:
            await message.answer("Не удалось разобрать слова в голосовом сообщении. Попробуй записать ещё раз.")
            return

        cfg = get_user_config(user_id)
        selected_text_model = AVAILABLE_TEXT_MODELS[cfg["model_key"]][1]
        system_prompt = build_system_prompt(user_id)

        user_histories[user_id].append({"role": "user", "content": recognized_text})
        messages_payload = [system_prompt] + user_histories[user_id][-12:]

        response = await client.chat.completions.create(
            model=selected_text_model,
            messages=messages_payload,
            temperature=0.7,
            max_tokens=2048
        )

        reply_text = response.choices[0].message.content
        user_histories[user_id].append({"role": "assistant", "content": reply_text})

        for i in range(0, len(reply_text), 4000):
            await message.answer(reply_text[i:i + 4000])

    except Exception as e:
        await message.answer(f"Произошла ошибка при обработке голосового сообщения:\n{e}")


@dp.message(F.photo)
async def handle_photo(message: types.Message):
    user_id = message.from_user.id

    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(
            f"Ты исчерпал свой персональный лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час). "
            f"Попробуй снова примерно через {wait_minutes} мин."
        )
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
                    }
                }
            ]
        }

        system_prompt = build_system_prompt(user_id)
        messages_payload = [system_prompt] + user_histories[user_id][-8:] + [vision_message]

        response = await client.chat.completions.create(
            model=VISION_MODEL_NAME,
            messages=messages_payload,
            temperature=0.7,
            max_tokens=2048
        )

        reply_text = response.choices[0].message.content

        user_histories[user_id].append({"role": "user", "content": f"[Пользователь отправил фото]: {caption_text}"})
        user_histories[user_id].append({"role": "assistant", "content": reply_text})

        for i in range(0, len(reply_text), 4000):
            await message.answer(reply_text[i:i + 4000])

    except Exception as e:
        await message.answer(f"Произошла ошибка при обработке картинки:\n{e}")


@dp.message(F.text)
async def handle_message(message: types.Message):
    user_id = message.from_user.id

    allowed, wait_minutes = can_user_send_message(user_id)
    if not allowed:
        await message.answer(
            f"Ты исчерпал свой персональный лимит ({MAX_MESSAGES_PER_USER_HOUR} сообщений в час). "
            f"Попробуй снова примерно через {wait_minutes} мин."
        )
        return

    text_stripped = message.text.strip()
    text_lower = text_stripped.lower()

    # Быстрый запуск генерации картинки по естественным фразам ("нарисуй ...", "сгенерируй картинку ...")
    draw_match = re.match(r"^(?:нарисуй|сгенерируй картинку|сгенерируй изображение|создай картинку)\s+(.+)", text_lower)
    if draw_match:
        prompt_text = text_stripped.split(maxsplit=1)[1]
        await bot.send_chat_action(chat_id=message.chat.id, action="upload_photo")
        img_bytes = await generate_image_bytes(prompt_text)
        if img_bytes:
            photo_file = BufferedInputFile(img_bytes, filename="teleai_image.jpg")
            await message.answer_photo(photo=photo_file, caption=f"🎨 Готово по запросу: «{prompt_text}»")
        else:
            await message.answer("Не удалось сгенерировать картинку, попробуй ещё раз через минуту!")
        return

    if user_id not in user_histories:
        user_histories[user_id] = []

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    extra_context = ""

    # 1. Проверяем, не спрашивает ли пользователь погоду
    if "погод" in text_lower:
        city_name = extract_city_from_weather_query(text_stripped)
        if city_name:
            live_weather = await fetch_weather_by_city(city_name)
            if live_weather:
                extra_context = f"\n[Актуальная сводка погоды для ответа пользователю:\n{live_weather}]"

    # 2. Если погода не подошла, проверяем триггеры поиска в интернете
    search_triggers = ("найди в интернете", "поищи в интернете", "погугли", "последние новости", "курс доллара", "курс евро", "что нового")
    if not extra_context and any(trigger in text_lower for trigger in search_triggers):
        web_results = await search_web(text_stripped)
        if web_results:
            extra_context = f"\n[Свежие результаты поиска в интернете:\n{web_results}]"

    cfg = get_user_config(user_id)
    selected_text_model = AVAILABLE_TEXT_MODELS[cfg["model_key"]][1]
    system_prompt = build_system_prompt(user_id)

    user_histories[user_id].append({"role": "user", "content": text_stripped + extra_context})
    messages_payload = [system_prompt] + user_histories[user_id][-12:]

    try:
        response = await client.chat.completions.create(
            model=selected_text_model,
            messages=messages_payload,
            temperature=0.7,
            max_tokens=2048
        )

        reply_text = response.choices[0].message.content
        user_histories[user_id].append({"role": "assistant", "content": reply_text})

        for i in range(0, len(reply_text), 4000):
            await message.answer(reply_text[i:i + 4000])

    except Exception as e:
        await message.answer(f"Произошла ошибка при генерации ответа:\n{e}")


async def health_check(request):
    return web.Response(text="TeleAI is running!")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()


async def main():
    await start_web_server()
    print(f"Сервер TeleAI запущен! Лимит: {MAX_MESSAGES_PER_USER_HOUR} сообщ./час")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
