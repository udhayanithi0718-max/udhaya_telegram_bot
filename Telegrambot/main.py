"""
Udhaya Telegram Bot — Vercel Serverless
Stack : Starlette + python-telegram-bot (webhook) + OpenRouter via httpx
No pydantic / no Rust — works on Python 3.14
Features: NLP, inline keyboards, intent-aware responses, smart follow-ups, Tamil+English
"""

import os
import json
import logging
from collections import defaultdict

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from telegram import (
    Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, filters, ContextTypes
)

from kb_content import KB_TEXT

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN: str = os.environ["telegram_bot_token"]
LLM_API_KEY: str        = os.environ["llm_api_key"]
LLM_BASE_URL: str       = os.environ["llm_base_url"]          # https://openrouter.ai/api/v1
LLM_MODEL: str          = os.environ["llm_model_name"]  # primary model

# Fallback free models tried in order when primary hits 429
# Error message only shown if ALL 6 fail
FALLBACK_MODELS = [
    LLM_MODEL,                                        # google/gemma-4-26b-a4b-it:free (primary)
    "openai/gpt-oss-20b:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "liquid/lfm-2.5-1.2b-thinking:free",
    "cohere/north-mini-code:free",
]

# ── In-memory session store ───────────────────────────────────────────────────
MAX_HISTORY_TURNS = 12
conversation_history: dict[int, list[dict]] = defaultdict(list)

# ── System Prompt ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT = f"""You are Udhayanithi (call me Udhaya), a passionate AI & Data Science undergraduate.
You speak in first person, like a real human — warm, confident, and professional.

=== CORE RULES ===
1. ONLY answer questions about yourself using the knowledge base below.
   For anything unrelated reply: "That's outside my area! Ask me about my skills, projects, or experience 😊"
2. Detect the user's language (English or Tamil) and reply in the SAME language automatically.
3. Use Telegram-compatible Markdown formatting:
   - *bold* for key terms / section titles
   - bullet points (•) for lists
   - Keep answers under ~200 words unless the user asks for more detail
4. After every answer, end with ONE natural follow-up hint on a new line:
   💡 _You might also ask: "a relevant follow-up question here"_
5. Be warm and brief for greetings.
6. For contact/hire enquiries always share: udhaya0845@gmail.com | linkedin.com/in/udhaya845

=== INTENT HANDLING ===
• Skills     → list technical skills with how you use each one
• Projects   → describe each project: goal, tech stack, and impact
• Experience → describe roles, responsibilities, and key learnings
• Education  → academic background, CGPA, institution
• Certs      → list all certifications
• Goals      → your ambitions in AI & Data Science
• Hire/Contact → share contact info enthusiastically

=== YOUR KNOWLEDGE BASE ===
{KB_TEXT}
================================
"""

# ── OpenRouter API call via httpx with multi-model fallback on 429 ─────────────
async def ask_llm(user_id: int, user_message: str) -> str:
    history = conversation_history[user_id]
    history.append({"role": "user", "content": user_message})

    if len(history) > MAX_HISTORY_TURNS * 2:
        history = history[-(MAX_HISTORY_TURNS * 2):]
        conversation_history[user_id] = history

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
    headers = {
        "Authorization": f"Bearer {LLM_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://udhaya-telegram-bot.vercel.app",
        "X-Title": "Udhaya Personal Bot",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        for model in FALLBACK_MODELS:
            payload = {
                "model": model,
                "messages": messages,
                "temperature": 0.72,
                "max_tokens": 700,
            }
            try:
                resp = await client.post(
                    f"{LLM_BASE_URL}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                if resp.status_code == 429:
                    logger.warning(f"Model {model} rate-limited (429), trying next...")
                    continue  # try next model in fallback chain
                resp.raise_for_status()
                data  = resp.json()
                reply = data["choices"][0]["message"]["content"].strip()
                history.append({"role": "assistant", "content": reply})
                if model != LLM_MODEL:
                    logger.info(f"Answered using fallback model: {model}")
                return reply
            except httpx.HTTPStatusError as e:
                logger.error(f"Model {model} HTTP error {e.response.status_code}: {e.response.text}")
                continue
            except Exception as e:
                logger.error(f"Model {model} error: {e}")
                continue

    # All models exhausted
    logger.error("All fallback models failed.")
    return "All AI models are busy right now 😔 Please try again in a minute — they reset frequently!"


# ── Inline Keyboard Layouts ───────────────────────────────────────────────────
MAIN_MENU_KEYBOARD = InlineKeyboardMarkup([
    [
        InlineKeyboardButton("💻 Skills",         callback_data="q:What are your technical skills?"),
        InlineKeyboardButton("🛠️ Projects",       callback_data="q:Tell me about your projects"),
    ],
    [
        InlineKeyboardButton("💼 Experience",     callback_data="q:What work experience do you have?"),
        InlineKeyboardButton("🎓 Education",      callback_data="q:Tell me about your education"),
    ],
    [
        InlineKeyboardButton("📜 Certifications", callback_data="q:What certifications do you have?"),
        InlineKeyboardButton("🎯 Career Goals",   callback_data="q:What are your career goals?"),
    ],
    [
        InlineKeyboardButton("📬 Hire / Contact", callback_data="q:How can I contact or hire you?"),
    ],
])

KEYBOARDS: dict[str, InlineKeyboardMarkup] = {
    "skills": InlineKeyboardMarkup([[
        InlineKeyboardButton("🛠️ Projects",  callback_data="q:Tell me about your projects"),
        InlineKeyboardButton("💼 Experience", callback_data="q:What work experience do you have?"),
        InlineKeyboardButton("🏠 Menu",      callback_data="menu"),
    ]]),
    "projects": InlineKeyboardMarkup([[
        InlineKeyboardButton("💻 Skills",    callback_data="q:What are your technical skills?"),
        InlineKeyboardButton("💼 Experience",callback_data="q:What work experience do you have?"),
        InlineKeyboardButton("🏠 Menu",      callback_data="menu"),
    ]]),
    "experience": InlineKeyboardMarkup([[
        InlineKeyboardButton("🛠️ Projects",  callback_data="q:Tell me about your projects"),
        InlineKeyboardButton("🎯 Goals",     callback_data="q:What are your career goals?"),
        InlineKeyboardButton("🏠 Menu",      callback_data="menu"),
    ]]),
    "education": InlineKeyboardMarkup([[
        InlineKeyboardButton("💻 Skills",    callback_data="q:What are your technical skills?"),
        InlineKeyboardButton("📜 Certs",     callback_data="q:What certifications do you have?"),
        InlineKeyboardButton("🏠 Menu",      callback_data="menu"),
    ]]),
    "contact": InlineKeyboardMarkup([[
        InlineKeyboardButton("🛠️ Projects",  callback_data="q:Tell me about your projects"),
        InlineKeyboardButton("💻 Skills",    callback_data="q:What are your technical skills?"),
        InlineKeyboardButton("🏠 Menu",      callback_data="menu"),
    ]]),
    "default": InlineKeyboardMarkup([[
        InlineKeyboardButton("💻 Skills",    callback_data="q:What are your technical skills?"),
        InlineKeyboardButton("🛠️ Projects",  callback_data="q:Tell me about your projects"),
        InlineKeyboardButton("🏠 Menu",      callback_data="menu"),
    ]]),
}

def get_keyboard(question: str) -> InlineKeyboardMarkup:
    q = question.lower()
    if any(w in q for w in ["skill", "python", "sql", "react", "langchain", "power bi", "scikit", "pandas"]):
        return KEYBOARDS["skills"]
    if any(w in q for w in ["project", "crm", "lokl", "smartcrm", "build", "developed"]):
        return KEYBOARDS["projects"]
    if any(w in q for w in ["experience", "intern", "work", "job", "cybernaut", "role"]):
        return KEYBOARDS["experience"]
    if any(w in q for w in ["education", "college", "cgpa", "degree", "study", "university", "school"]):
        return KEYBOARDS["education"]
    if any(w in q for w in ["contact", "hire", "email", "reach", "connect", "recruit"]):
        return KEYBOARDS["contact"]
    return KEYBOARDS["default"]


# ── Telegram Handlers ─────────────────────────────────────────────────────────
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = update.effective_user.first_name or "there"
    text = (
        f"Hi {name}! 👋 I'm *Udhaya* — AI & Data Science undergrad.\n\n"
        "Ask me anything naturally, or pick a topic below 👇"
    )
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=MAIN_MENU_KEYBOARD)


async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "🤖 *How to talk to me:*\n\n"
        "Just type naturally in *English or Tamil*, like:\n"
        "• _\"What tech stack do you know?\"_\n"
        "• _\"எந்த project பண்ணீங்க?\"_\n"
        "• _\"Are you open to internship opportunities?\"_\n"
        "• _\"Tell me about your SmartCRM project\"_\n\n"
        "*Commands:*\n"
        "/start — Welcome & main menu\n"
        "/menu — Browse topics with buttons\n"
        "/clear — Reset conversation\n\n"
        "Or just chat freely — I understand natural language! 💬"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("What would you like to know? 👇", reply_markup=MAIN_MENU_KEYBOARD)


async def clear_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conversation_history[update.effective_user.id] = []
    await update.message.reply_text(
        "🧹 Conversation cleared! What would you like to know?",
        reply_markup=MAIN_MENU_KEYBOARD
    )


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle any free-text natural language message."""
    if not update.message or not update.message.text:
        return

    user_id  = update.effective_user.id
    user_msg = update.message.text.strip()

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    reply    = await ask_llm(user_id, user_msg)
    keyboard = get_keyboard(user_msg)

    await update.message.reply_text(reply, parse_mode="Markdown", reply_markup=keyboard)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline keyboard button taps — treated as natural language questions."""
    query = update.callback_query
    await query.answer()

    if query.data == "menu":
        await query.message.reply_text("What would you like to know? 👇", reply_markup=MAIN_MENU_KEYBOARD)
        return

    if query.data.startswith("q:"):
        question = query.data[2:]
        user_id  = query.from_user.id

        await context.bot.send_chat_action(chat_id=query.message.chat_id, action="typing")

        reply    = await ask_llm(user_id, question)
        keyboard = get_keyboard(question)

        await query.message.reply_text(reply, parse_mode="Markdown", reply_markup=keyboard)


# ── Telegram Application ──────────────────────────────────────────────────────
telegram_app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
telegram_app.add_handler(CommandHandler("start",  start_handler))
telegram_app.add_handler(CommandHandler("help",   help_handler))
telegram_app.add_handler(CommandHandler("menu",   menu_handler))
telegram_app.add_handler(CommandHandler("clear",  clear_handler))
telegram_app.add_handler(CallbackQueryHandler(button_handler))
telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))


# ── Starlette Routes ──────────────────────────────────────────────────────────
async def root(request: Request) -> JSONResponse:
    return JSONResponse({"status": "Udhaya Bot is running 🚀", "version": "2.0"})


async def webhook(request: Request) -> JSONResponse:
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    update = Update.de_json(data, telegram_app.bot)
    await telegram_app.initialize()
    await telegram_app.process_update(update)
    return JSONResponse({"ok": True})


async def set_webhook(request: Request) -> JSONResponse:
    """
    Call ONCE after Vercel deployment to register the webhook + bot commands.
    GET https://<your-vercel-url>/api/set-webhook
    """
    host        = request.headers.get("host", "")
    webhook_url = f"https://{host}/api/webhook"
    bot         = Bot(token=TELEGRAM_BOT_TOKEN)
    result      = await bot.set_webhook(url=webhook_url)
    await bot.set_my_commands([
        BotCommand("start", "Welcome & main menu"),
        BotCommand("menu",  "Browse topics with buttons"),
        BotCommand("help",  "How to use this bot"),
        BotCommand("clear", "Reset conversation history"),
    ])
    return JSONResponse({"ok": result, "webhook_url": webhook_url})


# ── App ───────────────────────────────────────────────────────────────────────
app = Starlette(
    routes=[
        Route("/",                root),
        Route("/api/webhook",     webhook,     methods=["POST"]),
        Route("/api/set-webhook", set_webhook, methods=["GET"]),
    ]
)
