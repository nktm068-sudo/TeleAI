# TeleAI — Smart AI Assistant for Telegram

**TeleAI** is a fast, lightweight, and cloud-ready AI assistant bot for Telegram built with Python and `aiogram`. It understands both text messages and images, keeps conversation context, and protects API quotas with per-user rate limiting.

---

## Features

- **Natural Text Conversations:** Fast, accurate, and context-aware replies in multiple languages.
- **Image Recognition (Vision):** Send any photo or screenshot (with or without a caption) and get a detailed explanation or answer.
- **Conversation Memory:** Remembers recent messages in the chat for smooth follow-up questions. Use `/clear` anytime to reset context.
- **Per-User Rate Limiting:** Built-in sliding window limiter (`200 messages/hour` per user) to prevent spam and distribute API quotas fairly.
- **Cloud-Ready Architecture:** Includes a lightweight `aiohttp` health-check server for seamless 24/7 deployment on Render or any cloud host.
- **Secure Configuration:** All tokens and API keys are loaded via environment variables (`.env` / cloud secrets).

---

## Commands

| Command | Description |
| :--- | :--- |
| `/start` | Start the bot and reset the current dialog context |
| `/clear` | Clear conversation history |

---

## Project Structure

```text
TeleAI/
├── main.py            # Main bot logic, vision handler, rate limiter & web server
├── requirements.txt   # Python dependencies
├── .gitignore         # Excludes .env and cache files from Git
└── README.md          # Project documentation
```

---

## Setup & Deployment (Render)

1. **Fork or clone** this repository to your GitHub account.
2. Create a new **Web Service** on **Render** (`render . com`) and connect this repository.
3. Configure the build and start commands:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python main.py`
4. Add the following **Environment Variables** in your Render dashboard:
   - `TG_TOKEN` — Your Telegram Bot Token from `@BotFather`
   - `GROQ_API_KEY` — Your API key for the inference backend
5. Click **Deploy Web Service** — your bot is now live in the cloud!
