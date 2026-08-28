# 🤖 Udhaya Telegram Bot

A personal Telegram bot deployed on **Vercel Serverless** that responds as **D. Udhayanithi** — an AI & Data Science undergraduate. Powered by **OpenRouter** (LLM) and **python-telegram-bot**.

---

## 📁 Project Structure

```
Telegrambot/
├── main.py            # FastAPI app — webhook handler + Telegram bot logic
├── kb_content.py      # Knowledge base extracted from resume PDF
├── requirements.txt   # Python dependencies
├── vercel.json        # Vercel deployment configuration
├── .env               # Local env vars (never commit to git!)
└── KB/
    └── Udhayanithi_D_Professional_Resume_V3.pdf
```

---

## 🚀 Deployment to Vercel

### 1. Install Vercel CLI
```bash
npm install -g vercel
```

### 2. Login & Deploy
```bash
vercel login
vercel --prod
```

### 3. Set Environment Variables in Vercel Dashboard
Go to your project → **Settings → Environment Variables** and add:

| Key | Value |
|-----|-------|
| `telegram_bot_token` | `<your token>` |
| `llm_api_key` | `<your openrouter key>` |
| `llm_base_url` | `https://openrouter.ai/api/v1` |
| `llm_model_name` | `qwen/qwen3-next-80b-a3b-instruct:free` |

### 4. Register the Webhook (one-time)
After deployment, open this URL in your browser:
```
https://<your-vercel-url>/api/set-webhook
```
You'll get a JSON response confirming the webhook is registered. ✅

---

## 🧪 Local Testing

```bash
pip install -r requirements.txt

# Set env vars temporarily
$env:telegram_bot_token="..."
$env:llm_api_key="..."
$env:llm_base_url="https://openrouter.ai/api/v1"
$env:llm_model_name="qwen/qwen3-next-80b-a3b-instruct:free"

uvicorn main:app --reload --port 8000
```

Use **ngrok** to expose your local server for webhook testing:
```bash
ngrok http 8000
# Then visit: http://localhost:8000/api/set-webhook (with the ngrok URL as host)
```

---

## 💬 Bot Commands

| Command | Description |
|---------|-------------|
| `/start` | Welcome message |
| `/help` | What you can ask Udhaya |
| `/clear` | Reset conversation history |

---

## ⚠️ Notes

- **Memory**: In-memory history works within a warm Vercel container but resets on cold starts (stateless serverless limitation).
- **Languages**: Supports English and Tamil — bot auto-detects and replies in the same language.
- **Off-topic**: The bot politely redirects non-Udhaya questions.
