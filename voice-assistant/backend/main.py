"""
Voice Assistant Backend - FastAPI
AI-powered voice assistant with LLM integration, command recognition,
context memory, automation, weather, news, reminders, and more.
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import os
import json
import re
import datetime
import subprocess
import platform
import webbrowser
import math
import sqlite3
from pathlib import Path
from dotenv import load_dotenv

# ── Optional heavy deps (graceful fallback) ───────────────────────────────────
try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

try:
    import anthropic
    HAS_ANTHROPIC = True
except ImportError:
    HAS_ANTHROPIC = False

load_dotenv()

# ── App setup ─────────────────────────────────────────────────────────────────
app = FastAPI(title="Voice Assistant API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the frontend
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")

# ── Database (reminders / custom commands / history) ─────────────────────────
DB_PATH = Path(__file__).parent / "assistant.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS custom_commands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trigger TEXT UNIQUE NOT NULL,
            response TEXT NOT NULL,
            action TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ── Conversation memory (in-memory, last 20 turns) ────────────────────────────
conversation_history: list[dict] = []
MAX_HISTORY = 20

def add_to_history(role: str, content: str):
    conversation_history.append({"role": role, "content": content})
    if len(conversation_history) > MAX_HISTORY * 2:
        del conversation_history[:2]
    # persist to db
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT INTO history (role, content) VALUES (?, ?)", (role, content))
    conn.commit()
    conn.close()

# ── Pydantic models ───────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "default"

class ReminderRequest(BaseModel):
    text: str
    remind_at: str   # ISO datetime string or natural language

class CustomCommandRequest(BaseModel):
    trigger: str
    response: str
    action: Optional[str] = None

class CommandResponse(BaseModel):
    response: str
    intent: str
    action: Optional[dict] = None
    suggestions: list[str] = []

# ── Intent classifier ─────────────────────────────────────────────────────────
COMMAND_PATTERNS = {
    "open_website": [
        r"open\s+(\w+)",
        r"go to\s+(\w+)",
        r"launch\s+(\w+)",
        r"navigate to\s+(\w+)",
    ],
    "search_web": [
        r"search(?:\s+for)?\s+(.+)",
        r"find\s+(.+)\s+online",
        r"google\s+(.+)",
        r"look up\s+(.+)",
    ],
    "play_music": [
        r"play\s+(.+)\s+on youtube",
        r"play\s+(.+)\s+music",
        r"play\s+(.+)",
    ],
    "time_date": [
        r"what(?:'s| is)(?: the)? time",
        r"what(?:'s| is)(?: the)? date",
        r"tell me the time",
        r"current time",
        r"today(?:'s)? date",
    ],
    "calculate": [
        r"calculate\s+(.+)",
        r"what(?:'s| is)\s+(.+[\+\-\*\/\^].+)",
        r"compute\s+(.+)",
        r"math\s+(.+)",
    ],
    "set_reminder": [
        r"remind me to\s+(.+)\s+(?:at|in)\s+(.+)",
        r"set(?:\s+a)?\s+reminder(?:\s+to|\s+for)?\s+(.+)",
        r"remind me\s+(.+)",
    ],
    "get_reminders": [
        r"(?:show|list|get)(?: my)? reminders",
        r"what(?:'s| are)(?: my)? reminders",
        r"do i have(?:\s+any)? reminders",
    ],
    "weather": [
        r"weather(?:\s+in)?\s*(.*)",
        r"what(?:'s| is)(?: the)? weather",
        r"temperature(?:\s+in)?\s*(.*)",
        r"forecast(?:\s+for)?\s*(.*)",
    ],
    "news": [
        r"(?:latest|recent|today(?:'s)?)?\s*news(?:\s+about)?\s*(.*)",
        r"what(?:'s| is) happening",
        r"top headlines",
    ],
    "system": [
        r"open notepad",
        r"open calculator",
        r"open file manager",
        r"take(?:\s+a)? screenshot",
        r"open terminal",
    ],
    "joke": [
        r"tell me a joke",
        r"say something funny",
        r"joke",
    ],
    "clear_history": [
        r"clear(?:\s+(?:chat|conversation|history))?",
        r"forget(?:\s+everything)?",
        r"start over",
        r"reset",
    ],
}

WEBSITE_MAP = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "twitter": "https://twitter.com",
    "x": "https://twitter.com",
    "instagram": "https://instagram.com",
    "facebook": "https://facebook.com",
    "linkedin": "https://linkedin.com",
    "reddit": "https://reddit.com",
    "netflix": "https://netflix.com",
    "amazon": "https://amazon.com",
    "wikipedia": "https://wikipedia.org",
    "stackoverflow": "https://stackoverflow.com",
    "chatgpt": "https://chat.openai.com",
    "claude": "https://claude.ai",
    "spotify": "https://spotify.com",
    "maps": "https://maps.google.com",
    "translate": "https://translate.google.com",
    "news": "https://news.google.com",
}

def classify_intent(text: str) -> tuple[str, dict]:
    """Returns (intent_name, extracted_params)"""
    lower = text.lower().strip()

    for intent, patterns in COMMAND_PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, lower)
            if match:
                groups = match.groups()
                return intent, {"match": groups[0] if groups else "", "groups": groups}

    # Check custom commands
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT response, action FROM custom_commands WHERE ? LIKE '%' || trigger || '%' OR trigger LIKE '%' || ? || '%'",
        (lower, lower)
    ).fetchone()
    conn.close()
    if row:
        return "custom_command", {"response": row[0], "action": row[1]}

    return "llm_chat", {}

# ── Intent handlers ───────────────────────────────────────────────────────────
def handle_time_date(_: dict) -> CommandResponse:
    now = datetime.datetime.now()
    time_str = now.strftime("%I:%M %p")
    date_str = now.strftime("%A, %B %d, %Y")
    return CommandResponse(
        response=f"It's currently {time_str} on {date_str}.",
        intent="time_date",
        action={"type": "info", "time": time_str, "date": date_str}
    )

def handle_calculate(params: dict) -> CommandResponse:
    expr = params.get("match", "")
    # sanitize
    expr_clean = re.sub(r"[^0-9\+\-\*\/\(\)\.\^ ]", "", expr)
    expr_clean = expr_clean.replace("^", "**")
    try:
        result = eval(expr_clean, {"__builtins__": {}, "math": math})
        return CommandResponse(
            response=f"The result of {expr} is **{result}**.",
            intent="calculate",
            action={"type": "calculation", "expression": expr, "result": result}
        )
    except Exception:
        return CommandResponse(
            response=f"I couldn't calculate that. Please try something like '5 + 3 * 2'.",
            intent="calculate"
        )

def handle_open_website(params: dict, raw: str) -> CommandResponse:
    query = params.get("match", "").lower()
    url = WEBSITE_MAP.get(query)
    if not url:
        # Try partial match
        for name, link in WEBSITE_MAP.items():
            if name in query or query in name:
                url = link
                query = name
                break
    if url:
        return CommandResponse(
            response=f"Opening {query.capitalize()} for you! 🌐",
            intent="open_website",
            action={"type": "open_url", "url": url, "name": query}
        )
    # Try as raw domain
    if "." in query:
        return CommandResponse(
            response=f"Opening {query} for you!",
            intent="open_website",
            action={"type": "open_url", "url": f"https://{query}", "name": query}
        )
    return CommandResponse(
        response=f"I don't know the URL for '{query}'. Try saying 'search for {query}' instead.",
        intent="open_website",
        suggestions=[f"Search for {query}"]
    )

def handle_search_web(params: dict) -> CommandResponse:
    query = params.get("match", "")
    url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
    return CommandResponse(
        response=f"Searching Google for **'{query}'**... 🔍",
        intent="search_web",
        action={"type": "open_url", "url": url, "name": f"Search: {query}"}
    )

def handle_play_music(params: dict) -> CommandResponse:
    query = params.get("match", "")
    url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
    return CommandResponse(
        response=f"Playing **'{query}'** on YouTube! 🎵",
        intent="play_music",
        action={"type": "open_url", "url": url, "name": f"YouTube: {query}"}
    )

def handle_set_reminder(params: dict, raw_text: str) -> CommandResponse:
    # Extract from raw with regex
    match = re.search(
        r"remind me to\s+(.+?)\s+(?:at|in)\s+(.+)", raw_text.lower()
    )
    if match:
        task, when = match.group(1), match.group(2)
    else:
        task = params.get("match", raw_text)
        when = "soon"

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO reminders (text, remind_at) VALUES (?, ?)",
        (task, when)
    )
    conn.commit()
    conn.close()
    return CommandResponse(
        response=f"✅ Reminder set! I'll remind you to **{task}** {when}.",
        intent="set_reminder",
        action={"type": "reminder_set", "task": task, "when": when}
    )

def handle_get_reminders() -> CommandResponse:
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT text, remind_at, done FROM reminders ORDER BY id DESC LIMIT 10"
    ).fetchall()
    conn.close()
    if not rows:
        return CommandResponse(response="You have no reminders set.", intent="get_reminders")
    lines = []
    for text, at, done in rows:
        status = "✅" if done else "🔔"
        lines.append(f"{status} {text} — {at}")
    return CommandResponse(
        response="Here are your reminders:\n" + "\n".join(lines),
        intent="get_reminders",
        action={"type": "reminders_list", "reminders": [{"text": r[0], "at": r[1], "done": r[2]} for r in rows]}
    )

def handle_weather(params: dict, raw: str) -> CommandResponse:
    city = params.get("match", "").strip() or "your city"
    # Use open-meteo (free, no key needed) with a geocode step
    # For simplicity, return a helpful redirect
    url = f"https://wttr.in/{city.replace(' ', '+')}?format=3"
    return CommandResponse(
        response=f"Fetching weather for **{city or 'your location'}**! ☁️\nOpening weather info...",
        intent="weather",
        action={"type": "open_url", "url": f"https://www.google.com/search?q=weather+{city.replace(' ', '+')}"}
    )

def handle_news(params: dict) -> CommandResponse:
    topic = params.get("match", "").strip()
    query = f"latest news {topic}" if topic else "top news today"
    url = f"https://news.google.com/search?q={query.replace(' ', '+')}"
    return CommandResponse(
        response=f"Getting the latest {'news about ' + topic if topic else 'headlines'} for you! 📰",
        intent="news",
        action={"type": "open_url", "url": url}
    )

def handle_system(raw: str) -> CommandResponse:
    os_name = platform.system()
    cmd_map = {
        "notepad": {"Windows": "notepad", "Darwin": "open -a TextEdit", "Linux": "gedit"},
        "calculator": {"Windows": "calc", "Darwin": "open -a Calculator", "Linux": "gnome-calculator"},
        "file manager": {"Windows": "explorer", "Darwin": "open .", "Linux": "nautilus"},
        "terminal": {"Windows": "cmd", "Darwin": "open -a Terminal", "Linux": "gnome-terminal"},
    }
    for app_name, cmds in cmd_map.items():
        if app_name in raw.lower():
            cmd = cmds.get(os_name)
            if cmd:
                try:
                    subprocess.Popen(cmd.split())
                    return CommandResponse(
                        response=f"Opening {app_name.title()}! 🖥️",
                        intent="system",
                        action={"type": "system_app", "app": app_name}
                    )
                except Exception:
                    pass
    return CommandResponse(
        response="I tried to open that application, but couldn't. Make sure you're running on a desktop system.",
        intent="system"
    )

def handle_joke() -> CommandResponse:
    jokes = [
        "Why do programmers prefer dark mode? Because light attracts bugs! 🐛",
        "Why did the AI go to therapy? It had too many deep issues. 🤖",
        "What do you call a bear with no teeth? A gummy bear! 🐻",
        "Why don't scientists trust atoms? Because they make up everything! ⚛️",
        "I told my computer I needed a break. Now it won't stop sending me Kit-Kat ads. 🍫",
        "Why is Python the best snake? Because it doesn't bite — unless you mess up the indentation! 🐍",
    ]
    import random
    return CommandResponse(response=random.choice(jokes), intent="joke")

# ── LLM integration ───────────────────────────────────────────────────────────
def call_llm(user_message: str) -> str:
    """Call Claude API via Anthropic SDK if available, else fallback."""
    api_key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")

    if HAS_ANTHROPIC and api_key:
        try:
            client = anthropic.Anthropic(api_key=api_key)
            messages = []
            for msg in conversation_history[-10:]:
                messages.append({"role": msg["role"], "content": msg["content"]})
            messages.append({"role": "user", "content": user_message})

            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=512,
                system=(
                    "You are ARIA, an advanced AI voice assistant — intelligent, helpful, witty, "
                    "and concise. You answer questions, assist with tasks, have conversations, and "
                    "remember the context of this session. Keep responses conversational and under "
                    "3 sentences unless asked for detail. You can use light emoji occasionally."
                ),
                messages=messages
            )
            return response.content[0].text
        except Exception as e:
            return f"LLM error: {str(e)[:100]}. Please check your ANTHROPIC_API_KEY."

    # Groq fallback
    groq_key = os.getenv("GROQ_API_KEY")
    if HAS_HTTPX and groq_key:
        try:
            import httpx
            msgs = [{"role": m["role"], "content": m["content"]} for m in conversation_history[-10:]]
            msgs.append({"role": "user", "content": user_message})
            r = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json={"model": "llama3-8b-8192", "messages": msgs, "max_tokens": 512},
                timeout=15
            )
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            return f"Groq LLM error: {e}"

    # OpenAI fallback
    openai_key = os.getenv("OPENAI_API_KEY")
    if HAS_HTTPX and openai_key and not openai_key.startswith("sk-proj-"):
        try:
            msgs = [{"role": m["role"], "content": m["content"]} for m in conversation_history[-10:]]
            msgs.insert(0, {"role": "system", "content": "You are ARIA, a helpful AI voice assistant."})
            msgs.append({"role": "user", "content": user_message})
            r = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                json={"model": "gpt-3.5-turbo", "messages": msgs, "max_tokens": 512},
                timeout=15
            )
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            return f"OpenAI error: {e}"

    # No API key — smart local fallback
    return smart_fallback(user_message)


def smart_fallback(message: str) -> str:
    """Rule-based intelligent fallback when no LLM is configured."""
    m = message.lower()
    if any(w in m for w in ["hello", "hi", "hey", "greetings"]):
        return "Hello! I'm ARIA, your AI assistant. I can help you open websites, search the web, set reminders, tell time, and much more! 👋"
    if "your name" in m or "who are you" in m:
        return "I'm ARIA — Advanced Responsive Intelligent Assistant. Nice to meet you! 🤖"
    if "how are you" in m:
        return "I'm running smoothly and ready to assist you! How can I help? 😊"
    if "thank" in m:
        return "You're welcome! Anything else I can help with? 🙌"
    if "bye" in m or "goodbye" in m:
        return "Goodbye! Have a wonderful day! 👋"
    if "help" in m or "what can you do" in m:
        return (
            "I can: open websites (try 'open YouTube'), search the web, tell time/date, "
            "do math, set reminders, fetch weather, get news, open apps, tell jokes, "
            "and chat! Add an ANTHROPIC_API_KEY to .env for full AI conversations. 🚀"
        )
    return (
        "I understand your message, but I need an LLM API key for full conversational AI. "
        "Add ANTHROPIC_API_KEY to your .env file. Meanwhile, try commands like "
        "'open YouTube', 'what time is it', or 'search Python tutorials'! 💡"
    )

# ── Main chat endpoint ─────────────────────────────────────────────────────────
@app.post("/chat", response_model=CommandResponse)
async def chat(req: ChatRequest):
    text = req.message.strip()
    if not text:
        raise HTTPException(400, "Message cannot be empty")

    intent, params = classify_intent(text)
    add_to_history("user", text)

    try:
        if intent == "time_date":
            result = handle_time_date(params)
        elif intent == "calculate":
            result = handle_calculate(params)
        elif intent == "open_website":
            result = handle_open_website(params, text)
        elif intent == "search_web":
            result = handle_search_web(params)
        elif intent == "play_music":
            result = handle_play_music(params)
        elif intent == "set_reminder":
            result = handle_set_reminder(params, text)
        elif intent == "get_reminders":
            result = handle_get_reminders()
        elif intent == "weather":
            result = handle_weather(params, text)
        elif intent == "news":
            result = handle_news(params)
        elif intent == "system":
            result = handle_system(text)
        elif intent == "joke":
            result = handle_joke()
        elif intent == "clear_history":
            conversation_history.clear()
            result = CommandResponse(
                response="Conversation cleared! Fresh start. ✨",
                intent="clear_history"
            )
        elif intent == "custom_command":
            result = CommandResponse(
                response=params.get("response", "Custom command executed."),
                intent="custom_command",
                action={"type": "custom", "action": params.get("action")} if params.get("action") else None
            )
        else:  # llm_chat
            llm_response = call_llm(text)
            result = CommandResponse(response=llm_response, intent="llm_chat")

        add_to_history("assistant", result.response)
        return result

    except Exception as e:
        error_msg = f"Something went wrong: {str(e)[:100]}"
        add_to_history("assistant", error_msg)
        return CommandResponse(response=error_msg, intent="error")


# ── Reminders endpoints ───────────────────────────────────────────────────────
@app.get("/reminders")
async def get_reminders():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT id, text, remind_at, done, created_at FROM reminders ORDER BY id DESC").fetchall()
    conn.close()
    return [{"id": r[0], "text": r[1], "remind_at": r[2], "done": r[3], "created_at": r[4]} for r in rows]

@app.post("/reminders")
async def add_reminder(req: ReminderRequest):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT INTO reminders (text, remind_at) VALUES (?, ?)", (req.text, req.remind_at))
    conn.commit()
    conn.close()
    return {"status": "ok", "message": f"Reminder set for: {req.remind_at}"}

@app.delete("/reminders/{reminder_id}")
async def delete_reminder(reminder_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
    conn.commit()
    conn.close()
    return {"status": "ok"}

# ── Custom commands endpoints ─────────────────────────────────────────────────
@app.get("/custom-commands")
async def get_custom_commands():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT id, trigger, response, action FROM custom_commands").fetchall()
    conn.close()
    return [{"id": r[0], "trigger": r[1], "response": r[2], "action": r[3]} for r in rows]

@app.post("/custom-commands")
async def add_custom_command(req: CustomCommandRequest):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT OR REPLACE INTO custom_commands (trigger, response, action) VALUES (?, ?, ?)",
            (req.trigger.lower(), req.response, req.action)
        )
        conn.commit()
        conn.close()
        return {"status": "ok", "message": f"Command '{req.trigger}' saved!"}
    except Exception as e:
        raise HTTPException(400, str(e))

@app.delete("/custom-commands/{cmd_id}")
async def delete_custom_command(cmd_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM custom_commands WHERE id = ?", (cmd_id,))
    conn.commit()
    conn.close()
    return {"status": "ok"}

# ── History & health ──────────────────────────────────────────────────────────
@app.get("/history")
async def get_history():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT role, content, timestamp FROM history ORDER BY id DESC LIMIT 50").fetchall()
    conn.close()
    return [{"role": r[0], "content": r[1], "timestamp": r[2]} for r in rows]

@app.delete("/history")
async def clear_history():
    conversation_history.clear()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM history")
    conn.commit()
    conn.close()
    return {"status": "ok"}

@app.get("/health")
async def health():
    has_llm = bool(
        os.getenv("ANTHROPIC_API_KEY") or
        os.getenv("GROQ_API_KEY") or
        os.getenv("OPENAI_API_KEY")
    )
    return {
        "status": "running",
        "llm_configured": has_llm,
        "platform": platform.system(),
        "history_length": len(conversation_history),
        "version": "2.0.0"
    }

@app.get("/")
async def root():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
