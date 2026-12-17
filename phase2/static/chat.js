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

// Quick-reply chips shown under Pawli's follow-up questions (Yes / No / Not sure, Dog / Cat ...).
// Only the newest set is kept, so old chips cannot answer a question that has moved on.
function clearQuickReplies() {
  messages.querySelectorAll('.quick-replies').forEach(node => node.remove());
  messages.querySelectorAll('.message.awaiting').forEach(node => node.classList.remove('awaiting'));
}

function showQuickReplies(options) {
  clearQuickReplies();
  if (!Array.isArray(options) || !options.length) return;
  const row = document.createElement('div');
  row.className = 'quick-replies';
  row.setAttribute('aria-label', 'Quick replies');
  options.forEach(option => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = String(option);
    button.addEventListener('click', () => { question.value = String(option); sendQuestion(); });
    row.append(button);
  });
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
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
    'above', 'over', 'under', 'below', 'older', 'younger',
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
  clearQuickReplies();
  addMessage('user', text);
  question.value = ''; autoGrow();
  statusLine.textContent = `${assistantName} is thinking…`;
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text }),
    });
    const data = await response.json();
    if (!response.ok) {
      addMessage('assistant', typeof data.error === 'string' ? data.error : 'Please keep your question under 2,000 characters.', true);
      statusLine.textContent = 'Your question was not completed. You can try again.';
    } else {
      addMessage('assistant', data.reply);
      if (data.awaiting_followup) messages.lastElementChild.classList.add('awaiting');
      showQuickReplies(data.quick_replies);
      const storageNote = data.log_saved === true ? ' · Saved locally'
        : data.log_saved === false ? ' · Answer received, but could not save locally' : '';
      const waiting = data.awaiting_followup ? ' · Waiting for your answer' : '';
      statusLine.textContent = `Response: ${(data.response_time_ms / 1000).toFixed(2)}s${storageNote}${waiting} · Offline`;
    }
  } catch {
    addMessage('assistant', 'Could not reach PawConnect. Check that the local server is running.', true);
    statusLine.textContent = 'No answer received.';
  } finally {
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
    question.value = ''; autoGrow();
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

function autoGrow() {
  question.style.height = 'auto';
  question.style.height = `${Math.min(question.scrollHeight, 120)}px`;
}
question.addEventListener('input', autoGrow);

// ---- Pet cards (values mirror data/knowledge.json; breed and sex are unspecified there, so they are not shown) ----
const PETS = [
  {name: 'Buddy', species: 'dog', age: 2, size: 'Medium', traits: ['Playful', 'Energetic'], fur: '#e9a25a', ear: '#b8692a', bg: '#ffe7cf'},
  {name: 'Luna', species: 'cat', age: 3, size: 'Small', traits: ['Quiet', 'Shy at first'], fur: '#a3a9b3', ear: '#7d8591', bg: '#efeae4'},
  {name: 'Max', species: 'dog', age: 7, size: 'Large', traits: ['Gentle', 'Relaxed'], fur: '#8d5d3d', ear: '#5d3b26', bg: '#f6e3d3'},
  {name: 'Ruby', species: 'dog', age: 4, size: 'Small', traits: ['Curious', 'Attentive'], fur: '#d97a4a', ear: '#a24f2a', bg: '#ffe1d6'},
  {name: 'Milo', species: 'cat', age: 2, size: 'Medium', traits: ['Playful', 'Inquisitive'], fur: '#f3a85c', ear: '#d97f2e', bg: '#fff0d6'},
  {name: 'Cleo', species: 'cat', age: 8, size: 'Medium', traits: ['Reserved', 'Affectionate'], fur: '#4b4650', ear: '#36323a', bg: '#f1e6dc'},
];

function petFace(pet) {
  const eyes = '<circle cx="38" cy="50" r="4.5" fill="#2b2118"/><circle cx="62" cy="50" r="4.5" fill="#2b2118"/><circle cx="39.5" cy="48.5" r="1.4" fill="#fff"/><circle cx="63.5" cy="48.5" r="1.4" fill="#fff"/>';
  if (pet.species === 'dog') {
    return `<svg viewBox="0 0 100 100" aria-hidden="true">
      <path d="M22 30c-10 4-14 24-8 40 3 8 13 8 15 0l6-28z" fill="${pet.ear}"/>
      <path d="M78 30c10 4 14 24 8 40-3 8-13 8-15 0l-6-28z" fill="${pet.ear}"/>
      <ellipse cx="50" cy="52" rx="30" ry="30" fill="${pet.fur}"/>
      <ellipse cx="50" cy="66" rx="17" ry="13" fill="#fde9d2"/>${eyes}
      <ellipse cx="50" cy="61" rx="6" ry="4.2" fill="#2b2118"/>
      <path d="M44 69q6 5 12 0" stroke="#2b2118" stroke-width="2" fill="none" stroke-linecap="round"/></svg>`;
  }
  return `<svg viewBox="0 0 100 100" aria-hidden="true">
    <path d="M24 44 22 14 44 28z" fill="${pet.fur}"/><path d="M76 44 78 14 56 28z" fill="${pet.fur}"/>
    <path d="M27 36 26 21 37 29z" fill="#f7b7a3"/><path d="M73 36 74 21 63 29z" fill="#f7b7a3"/>
    <ellipse cx="50" cy="55" rx="31" ry="28" fill="${pet.fur}"/>
    <ellipse cx="50" cy="66" rx="13" ry="9" fill="#fbeee2" opacity=".9"/>${eyes}
    <path d="M47 60h6l-3 3.5z" fill="#e8798b"/>
    <path d="M46 66q4 3 4-2q0 5 4 2" stroke="#2b2118" stroke-width="1.6" fill="none" stroke-linecap="round"/>
    <g stroke="#2b2118" stroke-width="1" opacity=".45"><path d="M30 62h-12M30 66l-11 3M70 62h12M70 66l11 3"/></g></svg>`;
}

const savedPets = new Set();

function renderPets(filter = 'all') {
  const grid = document.querySelector('#pet-grid');
  if (!grid) return;
  grid.replaceChildren();
  PETS.filter(pet => filter === 'all' || pet.species === filter).forEach(pet => {
    const card = document.createElement('article');
    card.className = 'pet-card';
    card.innerHTML = `
      <div class="pet-photo">${petFace(pet)}</div>
      <button type="button" class="heart" data-pet="${pet.name}" aria-pressed="${savedPets.has(pet.name)}" aria-label="Save ${pet.name}">${savedPets.has(pet.name) ? '♥' : '♡'}</button>
      <button type="button" class="pet-open" data-ask="Tell me about ${pet.name}">
        <strong>${pet.name}</strong>
        <span class="meta">${pet.species === 'dog' ? 'Dog' : 'Cat'} · ${pet.age} yrs · ${pet.size}</span>
        <span class="trait">${pet.traits[0]}</span>
      </button>`;
    card.querySelector('.pet-photo').style.background = pet.bg; // CSSOM is allowed by the CSP; inline style attributes are not
    grid.append(card);
  });
}

function ask(text) {
  if (busy) return;
  question.value = text;
  sendQuestion();
  question.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}

document.addEventListener('click', event => {
  const heart = event.target.closest('.heart');
  if (heart) {
    const on = heart.getAttribute('aria-pressed') !== 'true';
    heart.setAttribute('aria-pressed', String(on));
    heart.textContent = on ? '♥' : '♡';
    if (on) savedPets.add(heart.dataset.pet); else savedPets.delete(heart.dataset.pet);
    return;
  }
  const tab = event.target.closest('.tab');
  if (tab) {
    document.querySelectorAll('.tab').forEach(t => { t.classList.toggle('active', t === tab); t.setAttribute('aria-pressed', String(t === tab)); });
    renderPets(tab.dataset.filter);
    return;
  }
  const asker = event.target.closest('[data-ask]');
  if (asker) ask(asker.dataset.ask);
});
renderPets();
