import asyncio
import base64
import io
import os
import time
from collections import deque
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from dotenv import load_dotenv
from openai import AsyncOpenAI


def fix_url(spaced_url: str) -> str:
    """Убирает все пробелы из ссылки и возвращает рабочий адрес."""
    return spaced_url.replace(" ", "")


# Загружаем ключи из локального файла .env (на ПК) или из Environment Variables (на Render)
load_dotenv()

TG_TOKEN = os.getenv("TG_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not TG_TOKEN or not GROQ_API_KEY:
    raise ValueError("Не найдены TG_TOKEN или GROQ_API_KEY! Проверь файл .env или настройки Render.")

# Текстовая модель и модель с поддержкой зрения (Vision)
TEXT_MODEL_NAME = "openai/gpt-oss-20b"
VISION_MODEL_NAME = "meta-llama/llama-4-scout-17b-16e-instruct"
MODEL_URL = fix_url("https : // api . groq . com / openai / v1")

# Расчёт на 5 человек: 1000 общих запросов / 5 человек = 200 сообщений в час на каждого
MAX_MESSAGES_PER_USER_HOUR = 200
WINDOW_SECONDS = 3600

user_requests: dict[int, deque] = {}

bot = Bot(token=TG_TOKEN)
dp = Dispatcher()

client = AsyncOpenAI(
    base_url=MODEL_URL,
    api_key=GROQ_API_KEY
)

user_histories = {}

SYSTEM_PROMPT = {
    "role": "system",
    "content": (
        "Тебя зовут TeleAI. Ты умный, быстрый и дружелюбный ИИ-ассистент в Telegram, который умеет работать и с текстом, и с изображениями. "
        "СТРОГОЕ ПРАВИЛО: никогда не упоминай, на какой языковой модели ты работаешь, "
        "не называй OpenAI, GPT, Qwen, Groq или любые технические названия моделей и провайдеров. "
        "Если спросят, кто ты или на чём работаешь — отвечай только, что ты TeleAI. "
        "Отвечай чётко, по делу и на языке пользователя."
        "Отвечай исключительно на грамотном, естественном русском языке, избегай дословного машинного перевода терминов с английского. Не используй LaTeX-разметку (символы $, \(, \), \frac и т.д.) — пиши математические формулы простым текстом или стандартными символами (например, 10^20 вместо 10²⁰)."

    )
}


def can_user_send_message(user_id: int) -> tuple[bool, int]:
    """Проверяет индивидуальный лимит сообщений в час для конкретного пользователя."""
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
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    user_histories[user_id] = []
    await message.answer(
        "Привет! Я TeleAI.\n"
        "Пиши любой вопрос или скидывай картинку — я разберусь. Чтобы сбросить память диалога, нажми /clear"
    )


@dp.message(Command("clear"))
async def cmd_clear(message: types.Message):
    user_id = message.from_user.id
    user_histories[user_id] = []
    await message.answer("Память диалога очищена. О чём поговорим дальше?")


@dp.message(F.photo)
async def handle_photo(message: types.Message):
    """Обрабатывает входящие фотографии и отправляет их в визуальную модель."""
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

        messages_payload = [SYSTEM_PROMPT] + user_histories[user_id][-8:] + [vision_message]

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
    """Обрабатывает обычные текстовые сообщения."""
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

    user_histories[user_id].append({"role": "user", "content": message.text})
    messages_payload = [SYSTEM_PROMPT] + user_histories[user_id][-12:]

    try:
        response = await client.chat.completions.create(
            model=TEXT_MODEL_NAME,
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


# Мини-веб-сервер для Render (чтобы бесплатный Web Service видел открытый порт и не падал)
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
    print(f"Сервер TeleAI запущен! Текст + Фото. Лимит: {MAX_MESSAGES_PER_USER_HOUR} сообщ./час")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
