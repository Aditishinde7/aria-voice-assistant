# 🤖 ARIA — Advanced Responsive Intelligence Assistant

A fully functional AI Voice Assistant web app built with FastAPI + HTML/CSS/JS.  
Works like a simplified Siri/Alexa — listens, understands, acts, and speaks back.

---

## 🚀 Quick Start

### 1. Clone / Extract the project
```bash
cd voice-assistant
```

### 2. Set up your API key (at least one)
```bash
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY (or GROQ_API_KEY for free)
```
Get a free Groq key at: https://console.groq.com  
Get Anthropic key at: https://console.anthropic.com

### 3. Install & Run
```bash
# Option A: Bash script (Linux/Mac)
chmod +x start.sh && ./start.sh

# Option B: Manual
cd backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 4. Open in browser
```
http://localhost:8000
```
> ⚠️ Use **Chrome** or **Edge** for full voice support (Web Speech API)

---

## 🎯 Features

### Voice Capabilities
- 🎙 **Speech-to-Text** — Web Speech API (browser-native, no cost)
- 🔊 **Text-to-Speech** — Browser TTS with voice/rate/pitch controls
- 🔄 **Continuous Mode** — Keeps listening after each response (like Siri)
- 👂 **Wake Word** — Say "Hey ARIA" to activate (enable in Settings)

### Built-in Commands (no API key needed)
| Say... | Action |
|--------|--------|
| "Open YouTube" | Opens youtube.com |
| "Search Python tutorials" | Google search |
| "What time is it?" | Current time & date |
| "Calculate 25 * 4 + 12" | Math calculation |
| "Tell me a joke" | Random joke |
| "Remind me to call mom at 5pm" | Saves reminder |
| "Show my reminders" | Lists all reminders |
| "What's the weather in Mumbai?" | Opens weather |
| "Latest news about AI" | Opens news |
| "Play jazz music" | YouTube search |
| "Open Notepad" | Opens system app |
| "Clear" | Clears conversation |

### AI Chat (requires API key)
- Full conversational AI via Claude/Groq/OpenAI
- Context memory (remembers last 20 turns)
- Smart intent detection — routes to commands first, then LLM
- Fallback responses when no API key configured

### Advanced Features
- 📋 **Custom Commands** — Train your own commands via UI
- 🔔 **Reminders** — Stored in SQLite database
- 🔧 **Settings Panel** — Speech rate, pitch, voice selection, backend URL
- 🌐 **Multi-command** — "Open YouTube and search music"
- 💾 **Conversation History** — Persisted in SQLite

---

## 🏗️ Project Structure

```
voice-assistant/
├── backend/
│   ├── main.py          ← FastAPI app (all routes & logic)
│   ├── requirements.txt
│   └── assistant.db     ← SQLite (auto-created)
├── frontend/
│   ├── index.html       ← Main UI
│   └── static/
│       ├── css/style.css
│       └── js/app.js
├── .env.example         ← Copy to .env and add keys
├── start.sh             ← One-command startup
└── README.md
```

---

## 🔌 API Endpoints

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/chat` | Main chat endpoint |
| GET | `/reminders` | List reminders |
| POST | `/reminders` | Add reminder |
| DELETE | `/reminders/{id}` | Delete reminder |
| GET | `/custom-commands` | List custom commands |
| POST | `/custom-commands` | Add custom command |
| DELETE | `/custom-commands/{id}` | Delete custom command |
| GET | `/history` | Conversation history |
| DELETE | `/history` | Clear history |
| GET | `/health` | Backend status |
| GET | `/docs` | Swagger API docs |

---

## 🔑 API Keys Priority

The backend tries LLMs in this order:
1. **Anthropic** (`ANTHROPIC_API_KEY`) — Claude Sonnet (recommended)
2. **Groq** (`GROQ_API_KEY`) — Llama 3 (free tier available!)  
3. **OpenAI** (`OPENAI_API_KEY`) — GPT-3.5-turbo
4. **Smart fallback** — Rule-based responses (no key needed for commands)

---

## 🛠️ Troubleshooting

**Voice not working?**  
→ Use Chrome/Edge browser. Check microphone permissions in browser settings.

**Backend not connecting?**  
→ Ensure `uvicorn main:app --reload` is running. Check Settings → Backend URL.

**No AI responses?**  
→ Add an API key to `.env`. Even without one, commands still work!

**CORS errors?**  
→ Backend already has CORS enabled for all origins.

---

## 🧠 Tech Stack

- **Frontend**: HTML5, CSS3, JavaScript (Vanilla)
- **Backend**: Python 3.11+, FastAPI, Uvicorn
- **AI**: Anthropic Claude / Groq Llama / OpenAI GPT
- **Voice**: Web Speech API (STT + TTS)
- **Database**: SQLite (via stdlib)
- **Automation**: Python `subprocess`, `webbrowser`, `os`

---

*Built with ❤️ — ARIA v2.0*
