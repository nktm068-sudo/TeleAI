# 🤖 TeleAI — Smart AI Assistant for Telegram

**TeleAI** is a fast, lightweight, and cloud-ready AI assistant bot for Telegram built with Python and `aiogram`. It understands text, voice messages, and images, keeps conversation context, and protects API quotas with per-user rate limiting.

## ✨ Features

- 🧠 **Natural Text Conversations:** Fast, accurate, and context-aware replies in multiple languages.
- 👁️ **Image Recognition (Vision):** Send any photo or screenshot (with or without a caption) and get a detailed explanation.
- 🎙️ **Voice Messages:** Send a voice note and the bot will transcribe it and reply to your question.
- 🌤️ **Live Weather:** Ask for the weather in any city or just send your location. Includes a smart fallback to web search if weather APIs fail.
- 🔍 **Web Search:** Use the `/search` command to get up-to-date information, news, or current exchange rates from the internet.
- ⚙️ **Personalization:** Use `/settings` to customize the bot's name, gender, age, and choose between different language models.
- 💬 **Conversation Memory:** Remembers recent messages in the chat for smooth follow-up questions. Use `/clear` anytime to reset context.
- 🛡️ **Per-User Rate Limiting:** Built-in sliding window limiter (`200 messages/hour` per user).
- ☁️ **Cloud-Ready Architecture:** Includes a lightweight `aiohttp` health-check server for seamless 24/7 deployment on Render.
- 🔒 **Secure Configuration:** All tokens and API keys are loaded via environment variables (`.env` / cloud secrets).

## 🕹️ Commands

| Command | Description |
| :--- | :--- |
| `/start` | Start the bot and reset the current dialog context |
| `/clear` | Clear conversation history |
| `/search [query]` | Search the internet for up-to-date information |
| `/settings` | Open the personal settings menu (name, age, model, etc.) |

## 📁 Project Structure

```text
TeleAI/
├── main.py            # Main bot logic, handlers, weather, web search & web server
├── requirements.txt   # Python dependencies
├── .gitignore         # Excludes .env and cache files from Git
└── README.md          # Project documentation
## 🚀 Setup & Deployment (Render)

1. **Fork or clone** this repository to your GitHub account.
2. Create a new **Web Service** on **Render** (`render.com`) and connect this repository.
3. Configure the build and start commands:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python main.py`
4. Add the following **Environment Variables** in your Render dashboard:
   - `TG_TOKEN` — Your Telegram Bot Token from `@BotFather`
   - `GROQ_API_KEY` — Your API key for the inference backend (from `console.groq.com`)
5. Click **Deploy Web Service** — your bot is now live in the cloud!

### ☕ Keeping the bot awake (Optional)
If you are using Render's Free Tier, the service will spin down after 15 minutes of inactivity. To keep the bot online 24/7, set up a free cron job (e.g., on `cron-job.org`) to ping your health-check URL (`https://your-service-name.onrender.com/`) every 10 minutes.

<br>

# 🤖 TeleAI — Умный ИИ-ассистент для Telegram

**TeleAI** — это быстрый, легкий и облачный ИИ-ассистент для Telegram, созданный на Python с использованием библиотеки `aiogram`. Он понимает текстовые сообщения, голосовые и картинки, хранит контекст диалога и защищает ваши API-лимиты с помощью индивидуального ограничения скорости.

## ✨ Возможности

- 🧠 **Естественное общение (Текст):** Быстрые, точные и контекстно-зависимые ответы на любых языках.
- 👁️ **Распознавание изображений (Vision):** Отправьте любое фото или скриншот (с подписью или без) и получите подробное объяснение или ответ на вопрос.
- 🎙️ **Голосовые сообщения:** Отправьте голосовое, и бот распознает его в текст, а затем ответит на ваш вопрос.
- 🌤️ **Актуальная погода:** Спросите погоду в любом городе или просто отправьте геолокацию. Включает умный резервный поиск в интернете, если погодные API не отвечают.
- 🔍 **Поиск в интернете:** Используйте команду `/search`, чтобы найти свежие новости, курсы валют или любую другую актуальную информацию.
- ⚙️ **Персонализация:** С помощью команды `/settings` настройте имя, пол, возраст бота и выберите нужную языковую модель.
- 💬 **Память диалога:** Бот запоминает последние сообщения для плавного продолжения беседы. Используйте `/clear`, чтобы сбросить контекст.
- 🛡️ **Ограничение запросов (Rate Limit):** Встроенный лимит — `200 сообщений в час` на одного пользователя.
- ☁️ **Готовность к облаку:** Включает в себя легкий `aiohttp`-сервер для health-check, что позволяет развернуть бота на Render 24/7.
- 🔒 **Безопасная конфигурация:** Все токены и API-ключи загружаются через переменные окружения (`.env` / облачные секреты).
## 🕹️ Команды

| Команда | Описание |
| :--- | :--- |
| `/start` | Запуск бота и сброс текущего контекста диалога |
| `/clear` | Очистка истории диалога |
| `/search [запрос]` | Поиск актуальной информации в интернете |
| `/settings` | Открыть меню персональных настроек (имя, возраст, модель и т.д.) |

## 📁 Структура проекта

```text
TeleAI/
├── main.py            # Основная логика бота, обработчики, погода, поиск и веб-сервер
├── requirements.txt   # Python-зависимости
├── .gitignore         # Исключает .env и кэш-файлы из Git
└── README.md          # Документация проекта
