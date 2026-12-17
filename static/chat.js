const form = document.querySelector('#chat-form');
const question = document.querySelector('#question');
const messages = document.querySelector('#messages');
const statusLine = document.querySelector('#status');
let busy = false;
let assistantName = 'Pawli';

function setBusy(value) {
  busy = value;
  document.querySelectorAll('button').forEach(button => button.disabled = value);
  messages.setAttribute('aria-busy', String(value));
}

function welcome() {
  messages.replaceChildren();
  addMessage('assistant', `Hi, I'm ${assistantName}, your friendly adoption and basic-care guide. Compare six fictional pets, plan a budget, prepare your home, or ask about daily care and training. How can I help?`);
}

async function initialize() {
  setBusy(true);
  try {
    const profile = await fetch('/api/persona').then(response => response.ok ? response.json() : Promise.reject());
    assistantName = profile.name;
    document.querySelector('#assistant-heading').textContent = `${assistantName}, your adoption companion`;
    welcome();
    const response = await fetch('/api/history');
    if (!response.ok) throw new Error('history');
    const data = await response.json();
    data.messages.forEach(message => addMessage(message.role, message.content));
    statusLine.textContent = data.messages.length ? 'Your saved conversation has been restored.' : 'Fictional shelter · Enter to send · Shift + Enter for a new line';
  } catch {
    statusLine.textContent = 'Could not load the assistant profile or saved chat. Check that the local server is running.';
  } finally { setBusy(false); }
}

function hasPersonalDetails(text) {
  const explicitDetails = /[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:\+?\d[\s().-]*){10,}|\b[1-4][a-z]{2}\d{2}[a-z]{2,3}\d{3}\b|\bmy\s+(?:full\s+)?name\s*(?:is\b|:|=)|\b(?:i\s+am|i['’]m)\s+called\b|\bcall\s+me\b|\bmy\s+(?:home\s+|email\s+)?address\s*(?:is\b|:|=)|\bi\s+live\s+at\b|\bmy\s+(?:usn|student\s+id|phone\s+number|mobile\s+number)\s*(?:is|:)/i;
  if (explicitDetails.test(text)) return true;
  const descriptions = new Set([
    'ready', 'looking', 'interested', 'considering', 'planning', 'thinking',
    'new', 'not', 'unsure', 'worried', 'happy', 'excited', 'concerned',
    'confused', 'curious', 'trying', 'going', 'asking', 'sorry', 'your',
    'a', 'an', 'the', 'very', 'really', 'quite', 'so', 'still', 'already',
    'just', 'only', 'also', 'now', 'here', 'away', 'working', 'studying',
    'living', 'moving', 'adopting', 'busy', 'home', 'at', 'in', 'on', 'from',
    'with', 'without', 'able', 'unable', 'allergic', 'afraid', 'tired',
    'pawconnect', 'pawli',
  ]);
  const introductions = text.matchAll(/\b(?:i\s+am|i['’]m)\s+([a-z][a-z'-]*)\b/gi);
  return [...introductions].some(match => !descriptions.has(match[1].split(/\s+/)[0].toLowerCase()));
}

function addMessage(role, text, isError = false) {
  const bubble = document.createElement('div');
  bubble.className = `message ${role}${isError ? ' error' : ''}`;
  const speaker = document.createElement('span');
  speaker.className = 'speaker';
  speaker.textContent = role === 'user' ? 'YOU' : assistantName.toUpperCase();
  const content = document.createElement('p');
  content.textContent = text; // Render answers as text, never executable HTML.
  bubble.append(speaker, content);
  messages.append(bubble);
  messages.scrollTop = messages.scrollHeight;
}

async function sendQuestion() {
  const text = question.value.trim();
  if (busy) return;
  if (!text) { question.focus(); return; }
  if (hasPersonalDetails(text)) {
    statusLine.textContent = 'Please remove personal details such as names, addresses, IDs, email addresses or phone numbers before sending.';
    question.focus();
    return;
  }
  setBusy(true);
  addMessage('user', text);
  question.value = '';
  statusLine.textContent = `${assistantName} is thinking…`;
  const controller = new AbortController();
  // Give the backend's 60-second HTTP timeout time to return a helpful error.
  const timer = setTimeout(() => controller.abort(), 70000);
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text }),
      signal: controller.signal,
    });
    const data = await response.json();
    if (!response.ok) {
      addMessage('assistant', typeof data.error === 'string' ? data.error : 'Please keep your question under 2,000 characters.', true);
      statusLine.textContent = 'Your question was not completed. You can try again.';
    } else {
      addMessage('assistant', data.reply);
      const tokenNote = data.tokens_used == null ? '' : ` · ${data.tokens_used} tokens`;
      const storageNote = data.log_saved === true ? ' · Saved locally'
        : data.log_saved === false ? ' · Answer received, but could not save locally' : '';
      statusLine.textContent = `Response: ${(data.response_time_ms / 1000).toFixed(1)}s${tokenNote}${storageNote} · Fictional shelter`;
    }
  } catch (error) {
    addMessage('assistant', error.name === 'AbortError'
      ? 'This request took too long. Please try again.'
      : 'Could not reach PawConnect. Check that the local server is running.', true);
    statusLine.textContent = 'No answer received.';
  } finally {
    clearTimeout(timer);
    setBusy(false);
    question.focus();
  }
}

form.addEventListener('submit', event => { event.preventDefault(); sendQuestion(); });
question.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault(); sendQuestion();
  }
});

document.querySelector('#clear-chat').addEventListener('click', async () => {
  if (busy || !window.confirm('Delete this conversation from this laptop and start a new chat? This cannot be undone.')) return;
  setBusy(true);
  try {
    const response = await fetch('/api/reset', {method: 'POST'});
    if (!response.ok) throw new Error('reset');
    welcome();
    question.value = '';
    statusLine.textContent = 'This conversation was deleted. You can start a new one.';
  } catch {
    statusLine.textContent = 'Could not clear the conversation. Wait for any answer to finish, then try again.';
  } finally { setBusy(false); question.focus(); }
});

if (typeof window !== 'undefined') initialize();
document.querySelectorAll('.suggestions button').forEach(button => {
  button.addEventListener('click', () => {
    question.value = button.textContent.replace(/\s+/g, ' ').trim();
    sendQuestion();
  });
});
