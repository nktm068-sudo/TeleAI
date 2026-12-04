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

---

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

TeleAI/
├── main.py            # Основная логика бота, обработчики, погода, поиск и веб-сервер
├── requirements.txt   # Python-зависимости
├── .gitignore         # Исключает .env и кэш-файлы из Git
└── README.md          # Документация проекта

## 🚀 Установка и развертывание (Render)

1. **Сделайте форк или клонируйте** этот репозиторий в свой аккаунт GitHub.
2. Создайте новый **Web Service** на **Render** (`render.com`) и подключите этот репозиторий.(P.S. Сначала сделайте аккаунт на `render.com`)
3. Настройте команды сборки и запуска:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python main.py`
4. Добавьте следующие **Переменные окружения** в панели управления Render:
   - `TG_TOKEN` — Токен вашего Telegram-бота от `@BotFather`
   - `GROQ_API_KEY` — Ваш API-ключ для бэкенда (получить можно на `console.groq.com`)
5. Нажмите **Deploy Web Service** — ваш бот запущен в облаке!

### ☕ Поддержание работы бота (Опционально)
Если вы используете бесплатный тариф Render, сервис будет засыпать после 15 минут неактивности. Чтобы бот работал круглосуточно, настройте бесплатный cron-джоб (например, на `cron-job.org`), который будет пинговать ваш health-check URL (`https://your-service-name.onrender.com/`) каждые 10 минут.
