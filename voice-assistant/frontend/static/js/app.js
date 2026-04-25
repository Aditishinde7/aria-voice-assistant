/**
 * ARIA Voice Assistant — Frontend Application
 * Handles: Web Speech API (STT/TTS), chat UI, backend comms, orb animation,
 *          wake word detection, reminders, custom commands, settings.
 */

// ── Config ────────────────────────────────────────────────────────────────────
let BACKEND = localStorage.getItem('aria_backend') || 'http://localhost:8000';
let speechRate  = parseFloat(localStorage.getItem('aria_rate'))  || 1.0;
let speechPitch = parseFloat(localStorage.getItem('aria_pitch')) || 1.0;
let ttsEnabled  = localStorage.getItem('aria_tts') !== 'false';
let continuousMode = false;
let wakeWordActive = false;
let selectedVoice = null;

// ── DOM refs ──────────────────────────────────────────────────────────────────
const orbContainer  = document.getElementById('orbContainer');
const orb           = document.getElementById('orb');
const orbLabel      = document.getElementById('orbLabel');
const chatContainer = document.getElementById('chatContainer');
const textInput     = document.getElementById('textInput');
const sendBtn       = document.getElementById('sendBtn');
const micBtn        = document.getElementById('micBtn');
const statusPill    = document.getElementById('statusPill');
const statusText    = document.getElementById('statusText');
const statusDot     = statusPill.querySelector('.status-dot');
const ttsToggle     = document.getElementById('ttsToggle');
const continuousToggle = document.getElementById('continuousToggle');
const voiceSelect   = document.getElementById('voiceSelect');
const clearBtn      = document.getElementById('clearBtn');
const settingsBtn   = document.getElementById('settingsBtn');
const rateSlider    = document.getElementById('rateSlider');
const pitchSlider   = document.getElementById('pitchSlider');
const rateVal       = document.getElementById('rateVal');
const pitchVal      = document.getElementById('pitchVal');
const wakeWordToggle = document.getElementById('wakeWordToggle');
const backendUrlInput = document.getElementById('backendUrl');
const waveCanvas    = document.getElementById('waveCanvas');
const remindersList = document.getElementById('remindersList');
const customCmdList = document.getElementById('customCmdList');

// ── Canvas wave animation ─────────────────────────────────────────────────────
const ctx = waveCanvas.getContext('2d');
let wavePhase = 0;
let waveAmplitude = 12;
let targetAmplitude = 12;
let animFrame;

function drawWave() {
  const W = waveCanvas.width, H = waveCanvas.height;
  ctx.clearRect(0, 0, W, H);

  // Smooth amplitude transition
  waveAmplitude += (targetAmplitude - waveAmplitude) * 0.08;

  for (let i = 0; i < 3; i++) {
    ctx.beginPath();
    const freq = 0.03 + i * 0.012;
    const amp  = waveAmplitude * (1 - i * 0.25);
    const phase = wavePhase + i * 1.2;
    const alpha = 0.5 - i * 0.12;

    for (let x = 0; x < W; x++) {
      const y = H/2 + Math.sin(x * freq + phase) * amp
                    + Math.sin(x * freq * 1.7 + phase * 0.7) * amp * 0.4;
      if (x === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }

    const color = i === 0 ? '#00d4ff' : i === 1 ? '#7c3aed' : '#10b981';
    ctx.strokeStyle = color + Math.round(alpha * 255).toString(16).padStart(2,'0');
    ctx.lineWidth = 2 - i * 0.4;
    ctx.stroke();
  }
  wavePhase += 0.04;
  animFrame = requestAnimationFrame(drawWave);
}
drawWave();

// ── State management ──────────────────────────────────────────────────────────
let currentState = 'idle'; // idle | listening | processing | speaking

function setState(state) {
  currentState = state;
  orbContainer.classList.remove('listening', 'processing', 'speaking');
  statusText.classList.remove('status-listening', 'status-processing', 'status-speaking');

  if (state === 'idle') {
    statusText.textContent = 'Ready';
    orbLabel.textContent   = 'Tap the mic or type to begin';
    targetAmplitude = 12;
    micBtn.classList.remove('listening');
    statusDot.style.background = 'var(--accent3)';
    statusDot.style.boxShadow  = '0 0 8px var(--accent3)';
  } else if (state === 'listening') {
    orbContainer.classList.add('listening');
    statusText.textContent = 'Listening...';
    statusText.classList.add('status-listening');
    orbLabel.textContent   = '🎙 Listening — speak now';
    targetAmplitude = 28;
    micBtn.classList.add('listening');
    statusDot.style.background = 'var(--danger)';
    statusDot.style.boxShadow  = '0 0 8px var(--danger)';
  } else if (state === 'processing') {
    orbContainer.classList.add('processing');
    statusText.textContent = 'Processing...';
    statusText.classList.add('status-processing');
    orbLabel.textContent   = '⚡ Processing your request';
    targetAmplitude = 20;
    micBtn.classList.remove('listening');
    statusDot.style.background = 'var(--accent2)';
    statusDot.style.boxShadow  = '0 0 8px var(--accent2)';
  } else if (state === 'speaking') {
    orbContainer.classList.add('speaking');
    statusText.textContent = 'Speaking...';
    statusText.classList.add('status-speaking');
    orbLabel.textContent   = '🔊 ARIA is speaking';
    targetAmplitude = 22;
    statusDot.style.background = 'var(--accent3)';
    statusDot.style.boxShadow  = '0 0 8px var(--accent3)';
  }
}

// ── Chat UI ───────────────────────────────────────────────────────────────────
function removeWelcome() {
  const welcome = chatContainer.querySelector('.chat-welcome');
  if (welcome) welcome.remove();
}

function addMessage(role, content, meta = {}) {
  removeWelcome();
  const div = document.createElement('div');
  div.className = `msg ${role}`;

  const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

  // Format markdown-ish content
  const formatted = content
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>')
    .replace(/\n/g, '<br/>');

  let actionHtml = '';
  if (meta.action?.type === 'open_url') {
    actionHtml = `
      <div class="msg-action">
        <a class="action-link" href="${meta.action.url}" target="_blank" rel="noopener">
          🔗 Open ${meta.action.name || meta.action.url}
        </a>
      </div>`;
  }

  let intentHtml = '';
  if (meta.intent && meta.intent !== 'llm_chat' && meta.intent !== 'error') {
    intentHtml = `<div class="msg-intent">${meta.intent.replace(/_/g,' ')}</div>`;
  }

  div.innerHTML = `
    <div class="msg-avatar">${role === 'user' ? '👤' : '🤖'}</div>
    <div>
      <div class="msg-bubble">
        ${intentHtml}
        <p>${formatted}</p>
        ${actionHtml}
      </div>
      <div class="msg-time">${time}</div>
    </div>`;

  chatContainer.appendChild(div);
  chatContainer.scrollTop = chatContainer.scrollHeight;

  // Auto-open URLs on assistant's behalf
  if (role === 'assistant' && meta.action?.type === 'open_url' && meta.autoOpen !== false) {
    setTimeout(() => window.open(meta.action.url, '_blank', 'noopener'), 600);
  }
}

function addTypingIndicator() {
  removeWelcome();
  const div = document.createElement('div');
  div.className = 'msg assistant typing-msg';
  div.id = 'typingIndicator';
  div.innerHTML = `
    <div class="msg-avatar">🤖</div>
    <div><div class="msg-bubble">
      <div class="typing-dots"><span></span><span></span><span></span></div>
    </div></div>`;
  chatContainer.appendChild(div);
  chatContainer.scrollTop = chatContainer.scrollHeight;
}

function removeTypingIndicator() {
  document.getElementById('typingIndicator')?.remove();
}

// ── API communication ─────────────────────────────────────────────────────────
async function sendMessage(message) {
  if (!message.trim()) return;
  addMessage('user', message);
  textInput.value = '';
  setState('processing');
  addTypingIndicator();

  try {
    const res = await fetch(`${BACKEND}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, session_id: 'aria-web' })
    });

    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    removeTypingIndicator();
    addMessage('assistant', data.response, {
      intent: data.intent,
      action: data.action,
      autoOpen: true
    });

    if (ttsEnabled) {
      speak(data.response);
    } else {
      setState('idle');
    }

    // Refresh reminders panel if relevant
    if (data.intent === 'set_reminder' || data.intent === 'get_reminders') {
      loadReminders();
    }

  } catch (err) {
    removeTypingIndicator();
    const errMsg = err.message.includes('Failed to fetch')
      ? `⚠️ Can't reach the backend at ${BACKEND}. Make sure it's running with: uvicorn main:app --reload`
      : `⚠️ Error: ${err.message}`;
    addMessage('assistant', errMsg, { intent: 'error' });
    setState('idle');
  }
}

// ── Text-to-Speech ────────────────────────────────────────────────────────────
let currentUtterance = null;

function speak(text) {
  if (!window.speechSynthesis) { setState('idle'); return; }
  window.speechSynthesis.cancel();

  // Strip markdown symbols for cleaner speech
  const clean = text
    .replace(/\*\*/g, '').replace(/\*/g, '').replace(/`/g, '')
    .replace(/🌐|🔍|⚡|🎵|✅|🔔|☁|📰|🖥|🤖|😄|👋|🙌|💡|🚀/g, '')
    .replace(/\n/g, '. ');

  const utt = new SpeechSynthesisUtterance(clean);
  utt.rate  = speechRate;
  utt.pitch = speechPitch;
  if (selectedVoice) utt.voice = selectedVoice;

  utt.onstart = () => setState('speaking');
  utt.onend   = () => {
    setState('idle');
    if (continuousMode) setTimeout(() => startListening(), 500);
  };
  utt.onerror = () => setState('idle');

  currentUtterance = utt;
  window.speechSynthesis.speak(utt);
}

// ── Speech Recognition ────────────────────────────────────────────────────────
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let isListening = false;
let wakeWordRecognition = null;

if (SpeechRecognition) {
  recognition = new SpeechRecognition();
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.lang = 'en-US';

  recognition.onresult = (e) => {
    const transcript = Array.from(e.results)
      .map(r => r[0].transcript).join('');

    if (e.results[e.results.length - 1].isFinal) {
      textInput.value = '';
      sendMessage(transcript);
    } else {
      textInput.value = transcript;
      textInput.placeholder = '';
    }
  };

  recognition.onend = () => {
    isListening = false;
    if (currentState === 'listening') setState('idle');
    micBtn.classList.remove('listening');
    textInput.placeholder = 'Type a command or question...';
  };

  recognition.onerror = (e) => {
    isListening = false;
    if (e.error !== 'no-speech') {
      addMessage('assistant', `🎙 Mic error: ${e.error}. Check browser permissions.`, { intent: 'error' });
    }
    setState('idle');
  };
} else {
  micBtn.title = 'Voice not supported in this browser (use Chrome)';
  micBtn.style.opacity = '0.4';
}

function startListening() {
  if (!recognition) {
    addMessage('assistant', '🎙 Voice input requires Chrome or Edge browser.', { intent: 'error' });
    return;
  }
  if (currentState === 'speaking') {
    window.speechSynthesis.cancel();
  }
  if (isListening) {
    recognition.stop();
    isListening = false;
    setState('idle');
    return;
  }
  try {
    recognition.start();
    isListening = true;
    setState('listening');
  } catch (e) {
    isListening = false;
    setState('idle');
  }
}

// ── Wake word detection ───────────────────────────────────────────────────────
function startWakeWordDetection() {
  if (!SpeechRecognition) return;
  wakeWordRecognition = new SpeechRecognition();
  wakeWordRecognition.continuous = true;
  wakeWordRecognition.interimResults = true;
  wakeWordRecognition.lang = 'en-US';

  wakeWordRecognition.onresult = (e) => {
    const transcript = Array.from(e.results)
      .map(r => r[0].transcript).join('').toLowerCase();
    if (transcript.includes('hey aria') || transcript.includes('hey area')) {
      wakeWordRecognition.stop();
      addMessage('assistant', "I'm here! What can I do for you? 👋", { intent: 'wake_word' });
      if (ttsEnabled) speak("I'm here! What can I do for you?");
      setTimeout(() => startListening(), 1200);
      if (wakeWordActive) setTimeout(() => startWakeWordDetection(), 4000);
    }
  };
  wakeWordRecognition.onend = () => {
    if (wakeWordActive && !isListening) {
      setTimeout(() => startWakeWordDetection(), 500);
    }
  };
  try { wakeWordRecognition.start(); } catch(e) {}
}

// ── Voice list loader ─────────────────────────────────────────────────────────
function loadVoices() {
  const voices = window.speechSynthesis?.getVoices() || [];
  voiceSelect.innerHTML = '<option value="">Default voice</option>';
  voices.filter(v => v.lang.startsWith('en')).forEach((v, i) => {
    const opt = document.createElement('option');
    opt.value = i;
    opt.textContent = `${v.name} (${v.lang})`;
    voiceSelect.appendChild(opt);
  });
}
if (window.speechSynthesis) {
  loadVoices();
  window.speechSynthesis.onvoiceschanged = loadVoices;
}

voiceSelect.addEventListener('change', () => {
  const voices = window.speechSynthesis.getVoices().filter(v => v.lang.startsWith('en'));
  selectedVoice = voiceSelect.value ? voices[parseInt(voiceSelect.value)] : null;
});

// ── Reminders ─────────────────────────────────────────────────────────────────
async function loadReminders() {
  try {
    const res = await fetch(`${BACKEND}/reminders`);
    const data = await res.json();
    remindersList.innerHTML = data.length
      ? data.map(r => `
          <div class="reminder-item">
            <span>🔔 ${r.text}<span class="r-time">${r.remind_at}</span></span>
            <button class="r-del" onclick="deleteReminder(${r.id})">✕</button>
          </div>`).join('')
      : '<div class="empty-state">No reminders yet</div>';
  } catch (e) { /* backend not running */ }
}

async function deleteReminder(id) {
  try {
    await fetch(`${BACKEND}/reminders/${id}`, { method: 'DELETE' });
    loadReminders();
  } catch(e) {}
}

// ── Custom commands ───────────────────────────────────────────────────────────
async function loadCustomCommands() {
  try {
    const res = await fetch(`${BACKEND}/custom-commands`);
    const data = await res.json();
    customCmdList.innerHTML = data.length
      ? data.map(c => `
          <div class="custom-cmd-item">
            <span>⚡ <strong>${c.trigger}</strong><span class="r-time">${c.response.slice(0,40)}${c.response.length>40?'...':''}</span></span>
            <button class="c-del" onclick="deleteCustomCmd(${c.id})">✕</button>
          </div>`).join('')
      : '<div class="empty-state">No custom commands</div>';
  } catch(e) {}
}

async function deleteCustomCmd(id) {
  try {
    await fetch(`${BACKEND}/custom-commands/${id}`, { method: 'DELETE' });
    loadCustomCommands();
  } catch(e) {}
}

// ── Modal helpers ─────────────────────────────────────────────────────────────
function openModal(id) { document.getElementById(id).classList.add('open'); }
function closeModal(id) { document.getElementById(id).classList.remove('open'); }

// Close modals on overlay click
document.querySelectorAll('.modal-overlay').forEach(overlay => {
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) overlay.classList.remove('open');
  });
});

// Settings modal
settingsBtn.addEventListener('click', () => openModal('settingsModal'));
document.getElementById('settingsClose').addEventListener('click', () => closeModal('settingsModal'));

rateSlider.value = speechRate;
pitchSlider.value = speechPitch;
rateVal.textContent = `${speechRate.toFixed(1)}×`;
pitchVal.textContent = speechPitch.toFixed(1);

rateSlider.addEventListener('input', () => {
  speechRate = parseFloat(rateSlider.value);
  rateVal.textContent = `${speechRate.toFixed(1)}×`;
  localStorage.setItem('aria_rate', speechRate);
});
pitchSlider.addEventListener('input', () => {
  speechPitch = parseFloat(pitchSlider.value);
  pitchVal.textContent = speechPitch.toFixed(1);
  localStorage.setItem('aria_pitch', speechPitch);
});

backendUrlInput.value = BACKEND;
backendUrlInput.addEventListener('change', () => {
  BACKEND = backendUrlInput.value.replace(/\/$/, '');
  localStorage.setItem('aria_backend', BACKEND);
});

document.getElementById('checkHealth').addEventListener('click', async () => {
  const el = document.getElementById('healthStatus');
  try {
    const res = await fetch(`${BACKEND}/health`);
    const data = await res.json();
    el.innerHTML = `<pre>${JSON.stringify(data, null, 2)}</pre>`;
  } catch(e) {
    el.innerHTML = `<pre style="color:var(--danger)">Cannot reach ${BACKEND}\nStart backend with:\nuvicorn main:app --reload</pre>`;
  }
});

wakeWordToggle.addEventListener('change', () => {
  wakeWordActive = wakeWordToggle.checked;
  if (wakeWordActive) {
    startWakeWordDetection();
    addMessage('assistant', '👂 Wake word active — say "Hey ARIA" to start!', { intent: 'system' });
  } else {
    wakeWordRecognition?.stop();
    wakeWordRecognition = null;
  }
});

// Reminder modal
document.getElementById('addReminderBtn').addEventListener('click', () => openModal('reminderModal'));
document.getElementById('reminderClose').addEventListener('click', () => closeModal('reminderModal'));
document.getElementById('saveReminder').addEventListener('click', async () => {
  const text = document.getElementById('reminderText').value.trim();
  const time = document.getElementById('reminderTime').value.trim();
  if (!text) return;
  try {
    await fetch(`${BACKEND}/reminders`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, remind_at: time || 'unspecified' })
    });
    closeModal('reminderModal');
    document.getElementById('reminderText').value = '';
    document.getElementById('reminderTime').value = '';
    loadReminders();
    addMessage('assistant', `✅ Reminder "${text}" saved!`, { intent: 'set_reminder' });
  } catch(e) {}
});

// Custom command modal
document.getElementById('addCmdBtn').addEventListener('click', () => openModal('customCmdModal'));
document.getElementById('customCmdClose').addEventListener('click', () => closeModal('customCmdModal'));
document.getElementById('saveCmd').addEventListener('click', async () => {
  const trigger  = document.getElementById('cmdTrigger').value.trim();
  const response = document.getElementById('cmdResponse').value.trim();
  const action   = document.getElementById('cmdAction').value.trim();
  if (!trigger || !response) return;
  try {
    await fetch(`${BACKEND}/custom-commands`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trigger, response, action: action || null })
    });
    closeModal('customCmdModal');
    document.getElementById('cmdTrigger').value = '';
    document.getElementById('cmdResponse').value = '';
    document.getElementById('cmdAction').value = '';
    loadCustomCommands();
    addMessage('assistant', `✅ Custom command "${trigger}" saved!`, { intent: 'custom_command' });
  } catch(e) {}
});

// ── Controls ──────────────────────────────────────────────────────────────────
micBtn.addEventListener('click', startListening);
orb.addEventListener('click', startListening);

sendBtn.addEventListener('click', () => sendMessage(textInput.value));
textInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage(textInput.value);
  }
});

ttsToggle.checked = ttsEnabled;
ttsToggle.addEventListener('change', () => {
  ttsEnabled = ttsToggle.checked;
  localStorage.setItem('aria_tts', ttsEnabled);
  if (!ttsEnabled) window.speechSynthesis?.cancel();
});

continuousToggle.addEventListener('change', () => {
  continuousMode = continuousToggle.checked;
  if (continuousMode) {
    addMessage('assistant', '🔄 Continuous mode on — I\'ll keep listening after each response!', { intent: 'system' });
  }
});

clearBtn.addEventListener('click', async () => {
  chatContainer.innerHTML = `
    <div class="chat-welcome">
      <div class="welcome-icon">👋</div>
      <p>Hello! I'm <strong>ARIA</strong>, your AI voice assistant.<br/>
      Speak or type a command to get started.</p>
    </div>`;
  try { await fetch(`${BACKEND}/history`, { method: 'DELETE' }); } catch(e) {}
  setState('idle');
});

// Quick commands
document.querySelectorAll('.qcmd').forEach(btn => {
  btn.addEventListener('click', () => sendMessage(btn.dataset.cmd));
});

// ── Init ──────────────────────────────────────────────────────────────────────
loadReminders();
loadCustomCommands();

// Greet user on load
setTimeout(() => {
  if (ttsEnabled) {
    speak("Hello! I'm ARIA, your AI voice assistant. How can I help you today?");
  }
}, 800);
