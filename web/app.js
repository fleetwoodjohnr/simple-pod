// Simple Pod UI: plain JS, no build step, so it runs from a Pi as-is.
const $ = (s) => document.querySelector(s);

// lucide icons (ISC licence)
const ICONS = {
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M16 13H8"/><path d="M16 17H8"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  monitor: '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
  wave: '<path d="M2 10v3"/><path d="M6 6v11"/><path d="M10 3v18"/><path d="M14 8v7"/><path d="M18 5v13"/><path d="M22 10v3"/>',
  back: '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
  settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
  phone: '<rect width="14" height="20" x="5" y="2" rx="2" ry="2"/><path d="M12 18h.01"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  wifi: '<path d="M12 20h.01"/><path d="M2 8.82a15 15 0 0 1 20 0"/><path d="M5 12.86a10 10 0 0 1 14 0"/><path d="M8.5 16.43a5 5 0 0 1 7 0"/>',
  bluetooth: '<path d="m7 7 10 10-5 5V2l5 5L7 17"/>',
  lock: '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>`;
document.querySelectorAll('[data-icon]').forEach((el) => el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)));
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

async function api(path, body, method = body ? 'POST' : 'GET') {
  const res = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  if (res.status === 401 && path !== '/api/login') {
    showLogin();
    throw new Error('Sign in with the access code.');
  }
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || res.statusText);
  return res;
}
const getJSON = (path, body, method) => api(path, body, method).then((r) => r.json());

function toast(msg, kind = 'ok') {
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.innerHTML = icon(kind === 'error' ? 'alert' : 'check') + `<span>${esc(msg)}</span>`;
  $('#toasts').append(el);
  setTimeout(() => el.remove(), kind === 'error' ? 6000 : 3500);
}

const fmtSpan = (sec) => {
  if (sec < 60) return 'under a minute';
  const m = Math.round(sec / 60);
  return `about ${m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`}`;
};
const fmtClock = (sec) => {
  const s = Math.round(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`;
};
const fmtWhen = (t) => new Date(t * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
const pct = (m) => (m.total ? Math.floor((100 * m.done) / m.total) : 0);
const segmented = (name, value, opts) =>
  `<div class="segmented" role="radiogroup">${opts.map(([v, label]) => `<button type="button" role="radio" aria-checked="${v === value}" data-${name}="${v}">${label}</button>`).join('')}</div>`;

// ---- theme: system → light → dark ----
const media = matchMedia('(prefers-color-scheme: dark)');
function applyTheme() {
  const t = localStorage.theme || 'system';
  document.documentElement.classList.toggle('dark', t === 'dark' || (t === 'system' && media.matches));
  $('#theme').innerHTML = icon({ system: 'monitor', light: 'sun', dark: 'moon' }[t]);
  $('#theme').title = `Theme: ${t} (click to change)`;
  $('#theme').setAttribute('aria-label', $('#theme').title);
  document.querySelectorAll('#s-theme [data-theme]').forEach((b) => b.setAttribute('aria-checked', b.dataset.theme === t));
  window.simplePodDesktop?.theme(document.documentElement.classList.contains('dark')); // window buttons
}
$('#theme').onclick = () => {
  const order = ['system', 'light', 'dark'];
  localStorage.theme = order[(order.indexOf(localStorage.theme || 'system') + 1) % 3];
  applyTheme();
};
$('#s-theme').onclick = (e) => {
  const b = e.target.closest('[data-theme]');
  if (b) (localStorage.theme = b.dataset.theme), applyTheme();
};
media.addEventListener('change', applyTheme);
applyTheme();

const hour = new Date().getHours();
$('#greeting').textContent = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';

// ---- sign in ----
function showLogin() {
  if (!$('#login').hidden) return;
  $('#login').hidden = false;
  $('#code').focus();
}
$('#login-form').onsubmit = async (e) => {
  e.preventDefault();
  $('#login-error').textContent = '';
  try {
    await api('/api/login', { code: $('#code').value });
    $('#login').hidden = true;
    $('#code').value = '';
    start();
  } catch (err) {
    $('#login-error').textContent = err.message;
  }
};

// ---- views ----
function setView(v) {
  document.body.dataset.view = v;
  $('#editor').hidden = v !== 'edit';
  $('#player').hidden = v !== 'play';
  $('#settings').hidden = v !== 'settings';
  if (v !== 'play') $('#p-audio').pause();
  if (v !== 'settings') clearTimeout(settingsTimer);
  renderLibrary();
  window.scrollTo(0, 0); // phones: the library sits below the page
}

// ---- editor ----
let status = { voices: [], defaults: [], urls: [] };
let session = { local: false };
let speakers = [];
const choice = {}; // speaker name → voice id
const lengthScale = () => 1 / Number($('#speed').value);

$('#speed').oninput = () => ($('#speed-out').value = `${Number($('#speed').value).toFixed(2)}×`);
$('#pause').oninput = () => ($('#pause-out').value = `${$('#pause').value} ms`);

let parseTimer;
$('#transcript').addEventListener('input', () => {
  clearTimeout(parseTimer);
  parseTimer = setTimeout(parseNow, 350);
});

async function parseNow() {
  const text = $('#transcript').value;
  if (!text.trim()) {
    speakers = [];
    $('#summary').textContent = '';
    return renderSpeakers();
  }
  try {
    const r = await getJSON('/api/parse', { transcript: text });
    speakers = r.speakers;
    $('#summary').textContent = speakers.length
      ? `${speakers.length} speakers · ${r.turns} lines · ${fmtSpan(r.minutes * 60)} of audio`
      : 'No speakers found yet. Start each line with a name, like “ALEX: Welcome to the show.”';
  } catch (e) {
    $('#summary').textContent = e.message;
  }
  renderSpeakers();
}

function renderSpeakers() {
  const box = $('#speakers');
  $('#generate').disabled = !speakers.length || !status.voices.length;
  if (!status.voices.length) {
    box.innerHTML = '<p class="muted">No voices installed. Run <b>scripts/install.sh</b> on the device.</p>';
    return;
  }
  if (!speakers.length) {
    box.innerHTML = '<p class="muted">Speakers show up here once the transcript has lines like <b>ALEX:</b> …</p>';
    $('#gen-hint').textContent = '';
    return;
  }
  box.innerHTML = speakers
    .map((s, i) => {
      const v = (choice[s.name] ||= status.defaults[i % status.defaults.length]);
      const opts = status.voices.map((o) => `<option value="${esc(o.id)}"${o.id === v ? ' selected' : ''}>${esc(o.name)} · ${esc(o.quality)}</option>`).join('');
      return `<div class="speaker">
        <div class="speaker-head"><span class="dot" style="--dot:var(--voice-${(i % 2) + 1})"></span><b>${esc(s.name)}</b><span class="muted">${s.turns} lines</span></div>
        <div class="row">
          <select class="input" data-i="${i}" aria-label="Voice for ${esc(s.name)}">${opts}</select>
          <button class="icon-btn" type="button" data-preview="${i}" title="Preview voice" aria-label="Preview voice for ${esc(s.name)}">${icon('play')}</button>
        </div></div>`;
    })
    .join('');
  $('#gen-hint').textContent = `${status.format === 'mp3' ? 'MP3' : 'WAV'} · generation runs in the background, you can close this page.`;
}

$('#speakers').addEventListener('change', (e) => {
  const s = speakers[e.target.dataset.i];
  if (s) choice[s.name] = e.target.value;
});

let previewAudio;
$('#speakers').addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-preview]');
  if (!btn) return;
  const s = speakers[btn.dataset.preview];
  btn.disabled = true;
  try {
    const blob = await (await api('/api/preview', { voice: choice[s.name], text: s.sample, length_scale: lengthScale() })).blob();
    previewAudio?.pause();
    previewAudio = new Audio(URL.createObjectURL(blob));
    await previewAudio.play();
  } catch (err) {
    toast(err.message, 'error');
  } finally {
    btn.disabled = false;
  }
});

function loadFile(file) {
  if (!file) return;
  if (file.size > 2e6) return toast('That file is larger than 2 MB.', 'error');
  file.text().then((t) => {
    $('#transcript').value = t;
    $('#title').value = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ');
    showEditor();
    parseNow();
  });
}
$('#file').onchange = (e) => {
  loadFile(e.target.files[0]);
  e.target.value = '';
};
const drop = $('#drop');
drop.addEventListener('dragover', (e) => {
  e.preventDefault();
  drop.classList.add('dragging');
});
drop.addEventListener('dragleave', () => drop.classList.remove('dragging'));
drop.addEventListener('drop', (e) => {
  e.preventDefault();
  drop.classList.remove('dragging');
  loadFile(e.dataTransfer.files[0]);
});

$('#generate').onclick = async () => {
  const btn = $('#generate');
  btn.disabled = true;
  try {
    const m = await getJSON('/api/podcasts', {
      title: $('#title').value,
      transcript: $('#transcript').value,
      voices: choice,
      length_scale: lengthScale(),
      pause_ms: Number($('#pause').value),
    });
    toast(`“${m.title}” is queued`);
    await refresh();
    select(m.id);
  } catch (e) {
    toast(e.message, 'error');
  } finally {
    btn.disabled = !speakers.length;
  }
};

// ---- library + player ----
let pods = [];
let selected = null;

function subline(m) {
  if (m.status === 'generating') return `Generating · ${pct(m)}%` + (m.eta != null && m.done ? ` · ${fmtSpan(m.eta)} left` : '');
  if (m.status === 'queued') return 'Queued';
  if (m.status === 'failed') return 'Failed';
  return `${fmtClock(m.duration)} · ${new Date(m.created * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`;
}

function renderLibrary() {
  const busy = pods.filter((m) => m.status === 'generating' || m.status === 'queued').length;
  $('#queue-status').textContent = busy ? `${busy} in progress` : '';
  $('#library').innerHTML = pods.length
    ? pods
        .map(
          (m) => `<li><button class="lib-item${m.id === selected ? ' active' : ''}" type="button" data-id="${m.id}">
        <span class="lib-title">${esc(m.title)}</span><span class="lib-sub">${esc(subline(m))}</span>
        ${m.status === 'generating' ? `<div class="bar"><i style="width:${pct(m)}%"></i></div>` : ''}</button></li>`,
        )
        .join('')
    : '<li class="lib-empty">No podcasts yet. Generated episodes and Bluetooth drops appear here.</li>';
}

$('#library').addEventListener('click', (e) => {
  const b = e.target.closest('[data-id]');
  if (b) select(b.dataset.id);
});

function renderPlayer() {
  const m = pods.find((p) => p.id === selected);
  if (!m) return showEditor();
  const active = m.status === 'generating' || m.status === 'queued';
  $('#p-title').textContent = m.title;
  $('#p-meta').textContent = `${Object.entries(m.voices).map(([s, v]) => `${s}: ${status.voices.find((x) => x.id === v)?.name || v}`).join(' · ')} · ${m.total} lines`;
  $('#p-progress').hidden = !active;
  $('#p-bar').style.width = `${pct(m)}%`;
  $('#p-eta').textContent =
    m.status === 'queued' ? 'Waiting for the current podcast to finish…'
      : `Line ${m.done} of ${m.total}` + (m.done ? ` · ${fmtClock(m.duration)} recorded · ${fmtSpan(m.eta)} left` : ' · loading voices…');
  $('#p-error').hidden = m.status !== 'failed';
  $('#p-error').textContent = m.error || '';
  const audio = $('#p-audio');
  const ready = m.status === 'done';
  audio.hidden = $('#p-download').hidden = $('#p-send').hidden = !ready;
  // Only Simple Pod's own window: it starts Simple Vault on this computer, not on a phone.
  $('#p-vault').hidden = !ready || !window.simplePodDesktop;
  if (ready && audio.dataset.id !== m.id) {
    audio.dataset.id = m.id;
    audio.src = `/api/podcasts/${m.id}/audio`;
    $('#p-download').href = `/api/podcasts/${m.id}/audio?download=1`;
  }
  $('#p-delete').lastChild.textContent = active ? 'Cancel and delete' : 'Delete';
  renderSendProgress(m.send);
}

// "Send to a phone": Download covers any phone that opened this page; Bluetooth (Pi) pushes to a paired one.
async function renderSend() {
  const box = $('#p-bt');
  if (!status.bluetooth) {
    box.innerHTML = session.local
      ? `<p class="hint">To get it onto a phone on the same Wi-Fi, open <b>${esc(status.urls[0])}</b> there, sign in with the access code from Settings, and tap Download.</p>`
      : '';
    return;
  }
  let devices;
  try {
    devices = await getJSON('/api/bluetooth/devices');
  } catch (e) {
    box.innerHTML = `<p class="error-text">${esc(e.message)}</p>`;
    return;
  }
  box.innerHTML = devices.length
    ? `<div class="set-form">
        <label class="field"><span class="field-label">Send over Bluetooth to</span>
          <select class="input" id="bt-device">${devices.map((d) => `<option value="${esc(d.address)}">${esc(d.name)}</option>`).join('')}</select></label>
        <button class="btn secondary" type="button" id="bt-send">${icon('bluetooth')}Send</button>
      </div>
      <div id="bt-progress" aria-live="polite"></div>
      <p class="hint">Your phone asks you to accept the file. iPhones can’t receive files over Bluetooth, so use Download on an iPhone.</p>`
    : `<p class="hint">To send over Bluetooth, first pair your phone in <a href="#" data-open-settings>Settings → Bluetooth</a>. iPhones can’t receive files over Bluetooth, so use Download on an iPhone.</p>`;
  renderPlayer();
}

function renderSendProgress(send) {
  const box = $('#bt-progress');
  if (!box) return;
  $('#bt-send').disabled = send?.state === 'sending';
  if (!send) return (box.innerHTML = '');
  const p = send.size ? Math.floor((100 * send.sent) / send.size) : 0;
  box.innerHTML =
    send.state === 'sending' ? `<div class="progress"><div class="bar"><i style="width:${p}%"></i></div><p class="hint">Sending… ${p}%</p></div>`
      : send.state === 'done' ? `<p class="hint">${icon('check')} Sent.</p>`
        : `<p class="error-text">${esc(send.error || 'The transfer failed.')}</p>`;
}

$('#p-bt').addEventListener('click', async (e) => {
  if (e.target.closest('#bt-send')) {
    try {
      await api(`/api/podcasts/${selected}/bluetooth`, { device: $('#bt-device').value });
      await refresh();
    } catch (err) {
      toast(err.message, 'error');
    }
  }
});

function select(id) {
  if (selected !== id) {
    const audio = $('#p-audio');
    audio.pause();
    audio.removeAttribute('src');
    delete audio.dataset.id;
    $('#p-bt').innerHTML = '';
  }
  selected = id;
  setView('play');
  renderPlayer();
  renderSend();
}

function showEditor() {
  selected = null;
  setView('edit');
}

document.querySelectorAll('[data-home], #new, #home-tab').forEach((b) =>
  b.addEventListener('click', () => {
    showEditor();
    $('#transcript').focus();
  }),
);

$('#p-vault').onclick = async () => {
  try {
    await api(`/api/podcasts/${selected}/vault`, {});
    toast('Sent to Simple Vault');
  } catch (e) {
    toast(e.message, 'error');
  }
};

$('#p-delete').onclick = async () => {
  const m = pods.find((p) => p.id === selected);
  if (!m || !confirm(`Delete “${m.title}”? This can’t be undone.`)) return;
  await api(`/api/podcasts/${m.id}`, null, 'DELETE');
  toast(`Deleted “${m.title}”`);
  showEditor();
  refresh();
};

async function refresh() {
  pods = await getJSON('/api/podcasts');
  renderLibrary();
  if (selected) renderPlayer();
}

// ---- settings ----
let settings = null;
let settingsTimer;
let scan = null; // Wi-Fi networks in range, after Scan
let netNotice = '';

async function openSettings() {
  selected = null;
  setView('settings');
  await loadSettings();
}
$('#settings-btn').onclick = () => (document.body.dataset.view === 'settings' ? showEditor() : openSettings());
document.addEventListener('click', (e) => {
  if (e.target.closest('[data-open-settings]')) e.preventDefault(), openSettings();
});

async function loadSettings() {
  clearTimeout(settingsTimer);
  try {
    settings = await getJSON('/api/settings');
    renderSettings();
  } catch (e) {
    return toast(e.message, 'error');
  }
  if (settings.bluetooth?.pairing_left > 0 && document.body.dataset.view === 'settings') settingsTimer = setTimeout(loadSettings, 3000);
}

function renderSettings() {
  const s = settings;
  $('#s-updates').innerHTML = renderUpdates(s);
  $('#s-network').innerHTML = renderNetwork(s);
  $('#s-bluetooth').innerHTML = renderBluetooth(s);
  $('#s-security').innerHTML = renderSecurity(s);
}

function renderUpdates(s) {
  const u = s.update;
  const working = ['installing', 'downloading', 'restarting'].includes(u.state);
  let html = `<div class="set-row"><div><b>Simple Pod ${esc(s.version)}</b>
      <p class="hint">${s.last_check ? `Last checked ${fmtWhen(s.last_check)}` : 'Not checked yet'}</p></div>
    <button class="btn secondary sm" type="button" data-action="check"${working ? ' disabled' : ''}>Check now</button></div>`;
  if (u.state === 'installing') html += '<p class="hint">Downloading and checking the update…</p>';
  else if (u.state === 'downloading') html += `<p class="hint">Downloading and checking the update… ${u.progress ?? 0}%</p>`;
  else if (u.state === 'restarting') html += '<p class="hint">Installed. Restarting as soon as nothing is generating or sending…</p>';
  else if (u.state === 'reopen') html += '<p class="hint">Updated. Close Simple Pod and open it again to use the new version.</p>';
  else if (u.available && s.packaged && !installsItself(s)) html += packageUpdate(s, u.latest);
  else if (u.available)
    html += `<div class="set-row"><div><b>${esc(u.latest.name)} is available</b></div>
      <button class="btn primary sm" type="button" data-action="install">Install and restart</button></div>
      ${u.latest.notes ? `<div class="notes">${esc(u.latest.notes)}</div>` : ''}`;
  else if (u.latest && !u.error) html += '<p class="hint">You’re up to date.</p>';
  if (u.error) html += `<p class="error-text">${esc(u.error)}</p>`;
  html += `<div class="set-row"><div><b>Automatic updates</b>
      <p class="hint">${s.packaged ? 'Checks GitHub and tells you here when a new version is out.'
        : 'Installs signed releases from GitHub when nothing is generating.'} Needs Wi-Fi with internet.</p></div>
    ${segmented('auto', s.auto_update, [['off', 'Off'], ['daily', 'Daily'], ['weekly', 'Weekly']])}</div>`;
  return html;
}

// Installed from a package or AppImage, on this computer: the server downloads and checks the update.
// The desktop window installs a package (asking for the password); an AppImage is replaced in place.
const installsItself = (s) => s.local && (s.packaged.endsWith('.AppImage') || !!window.simplePodDesktop?.installUpdate);

async function installPackage(run) {
  const image = settings.packaged.endsWith('.AppImage');
  if (!confirm(image ? 'Download the update? It replaces this AppImage; open Simple Pod again to use it.'
    : 'Download and install the update? Your computer asks for your password, then Simple Pod restarts.')) return;
  if (settings.update.state !== 'ready' && !(await run(() => api('/api/update/install', {})))) return;
  do {
    if (settings.update.state === 'downloading') await new Promise((r) => setTimeout(r, 1000));
    settings = await getJSON('/api/settings');
    renderSettings();
  } while (settings.update.state === 'downloading');
  if (settings.update.state !== 'ready') return; // it failed and says why, or the AppImage was replaced
  const r = await window.simplePodDesktop.installUpdate();
  if (r.error) return toast(r.error, 'error');
  settings.update.state = 'restarting';
  renderSettings();
  // The server restarts into the new files once the package manager is done (watch_upgrade).
  const from = status.version;
  const poll = async () => {
    const now = await fetch('/api/session').then((x) => x.json()).catch(() => null);
    if (now && now.version !== from) return location.reload();
    setTimeout(poll, 3000);
  };
  setTimeout(poll, 3000);
}

// Elsewhere (a phone, or a browser without the desktop window): offer the right file and command.
function packageUpdate(s, latest) {
  const a = latest.asset;
  const n = a && esc(a.name);
  const how = !a ? '' : a.name.endsWith('.rpm') ? `<code>sudo dnf install ./${n}</code> (openSUSE: <code>sudo zypper install ./${n}</code>)`
    : a.name.endsWith('.deb') ? `<code>sudo apt install ./${n}</code>` : a.name.endsWith('.pkg.tar.zst') ? `<code>sudo pacman -U ${n}</code>` : '';
  const get = !s.local ? '<p class="hint">Install it on the computer that runs Simple Pod.</p>'
    : a ? `<div class="set-row"><div><p class="hint">${how ? `Then install it with ${how}. Simple Pod restarts into the new version by itself.`
        : 'Then start the new AppImage instead of this one.'}</p></div>
        <a class="btn primary sm" href="${esc(a.url)}">${icon('download')}Download</a></div>`
      : `<p class="hint">Get it from <a href="${esc(latest.url)}" target="_blank" rel="noopener">the release page</a>.</p>`;
  return `<div><b>${esc(latest.name)} is available</b></div>${get}
    ${latest.notes ? `<div class="notes">${esc(latest.notes)}</div>` : ''}`;
}

function renderNetwork(s) {
  if (!s.wifi)
    return `<p class="hint">This computer manages its own Wi-Fi. Phones on the same network can open Simple Pod at:</p>
      <ul class="set-list">${s.urls.map((u) => `<li><span class="grow">${esc(u)}</span></li>`).join('')}</ul>`;
  const w = s.wifi;
  const pill = w.mode === 'hotspot' ? '<span class="pill on">Hotspot on</span>'
    : w.mode === 'wifi' ? `<span class="pill on">Connected to ${esc(w.ssid)}</span>` : '<span class="pill">Not connected</span>';
  let html = `<div class="set-row"><div>${pill}</div>${w.mode === 'hotspot' ? ''
    : '<button class="btn secondary sm" type="button" data-action="hotspot">Switch to hotspot</button>'}</div>`;
  if (netNotice) html += `<p class="hint"><b>${esc(netNotice)}</b></p>`;
  if (w.message) html += `<p class="error-text">${esc(w.message)}</p>`;
  if (w.saved.length)
    html += `<ul class="set-list">${w.saved.map((n) => `<li>${icon('wifi')}<span class="grow">${esc(n)}</span>${
      n === w.ssid ? '<span class="pill">Connected</span>' : `<button class="btn ghost sm" type="button" data-join="${esc(n)}">Connect</button>`}</li>`).join('')}</ul>`;
  html += `<form class="set-form" id="wifi-form">
      <label class="field"><span class="field-label">Network name</span><input class="input" name="ssid" required maxlength="32" autocomplete="off"></label>
      <label class="field"><span class="field-label">Password</span><input class="input" name="password" type="password" autocomplete="off" placeholder="Leave empty if open"></label>
      <button class="btn primary" type="submit">Join</button>
      <button class="btn ghost" type="button" data-action="scan">Scan</button>
    </form>`;
  if (scan)
    html += scan.length
      ? `<ul class="set-list">${scan.map((n) => `<li>${icon(n.secure ? 'lock' : 'wifi')}<span class="grow">${esc(n.ssid)}</span><span class="hint">${n.signal}%</span>
          <button class="btn ghost sm" type="button" data-pick="${esc(n.ssid)}">Use</button></li>`).join('')}</ul>`
      : '<p class="hint">No networks found.</p>';
  html += `<div class="set-row"><div><b>Hotspot</b><p class="hint">Wi-Fi network “Simple Pod”. On it, open https://10.42.0.1</p></div>
    ${w.hotspot_password ? `<span class="hint">Password <span class="mono">${esc(w.hotspot_password)}</span></span>` : ''}</div>`;
  html += '<p class="hint">Switching drops this page’s connection. Afterwards, join the same network on your phone and open https://simple-pod.local. If joining fails, the hotspot comes back by itself.</p>';
  return html;
}

function renderBluetooth(s) {
  if (!s.bluetooth)
    return '<p class="hint">Bluetooth transfers are part of the Raspberry Pi setup. Here, use Download on a podcast, or open Simple Pod on your phone and download it there.</p>';
  const b = s.bluetooth;
  let html = b.devices.length
    ? `<ul class="set-list">${b.devices.map((d) => `<li>${icon('phone')}<span class="grow">${esc(d.name)} <span class="mono">${esc(d.address)}</span></span>
        <button class="icon-btn" type="button" data-forget="${esc(d.address)}" title="Forget" aria-label="Forget ${esc(d.name)}">${icon('x')}</button></li>`).join('')}</ul>`
    : '<p class="hint">No phones paired yet.</p>';
  html += b.pairing_left > 0
    ? `<p class="hint" aria-live="polite"><b>Pairing is open for ${b.pairing_left} s.</b> On your phone, open Bluetooth settings and choose “${esc(b.name)}”.</p>`
    : `<div class="set-row"><div><b>Pair a phone</b><p class="hint">Opens pairing for 2 minutes. Only paired phones can send or receive files.</p></div>
        <button class="btn secondary sm" type="button" data-action="pair">Pair a phone</button></div>`;
  if (b.error) html += `<p class="error-text">${esc(b.error)}</p>`;
  html += '<p class="hint">Send a transcript from a paired Android phone: share a .txt file → Bluetooth → Simple Pod. iPhones can’t send or receive files over Bluetooth; use this page instead.</p>';
  return html;
}

function renderSecurity(s) {
  const others = s.sessions.length
    ? `<ul class="set-list">${s.sessions.map((x) => `<li>${icon(x.name.includes('iPhone') || x.name.includes('Android') ? 'phone' : 'monitor')}
        <span class="grow">${esc(x.name)}${x.current ? ' <span class="pill on">This device</span>' : ''}<br><span class="hint">Last used ${fmtWhen(x.seen)}</span></span>
        <button class="btn ghost sm" type="button" data-signout="${esc(x.id)}"${x.current ? ' data-current' : ''}>Sign out</button></li>`).join('')}</ul>`
    : '<p class="hint">No devices are signed in.</p>';
  return `<div class="set-row"><div><b>Access code</b><p class="hint">Other devices sign in with this code once.</p></div><span class="code">${esc(s.code)}</span></div>
    <div class="set-row"><div><b>Change the code</b><p class="hint">Devices already signed in stay signed in until you sign them out.</p></div>
      <button class="btn secondary sm" type="button" data-action="rotate">New code</button></div>
    <div><b>Signed-in devices</b></div>${others}
    <div class="set-row"><div><b>Certificate</b><p class="hint">Everything between your phone and Simple Pod is encrypted (HTTPS).
      Browsers warn about it until you install Simple Pod’s certificate on the phone.</p></div>
      <a class="btn secondary sm" href="/ca.crt" download="simple-pod-ca.crt">${icon('download')}Download</a></div>
    <details><summary>How to install the certificate</summary><ol class="steps">
      <li><b>iPhone or iPad:</b> download it, then Settings → General → VPN &amp; Device Management → Simple Pod local CA → Install. Then Settings → General → About → Certificate Trust Settings → turn on Simple Pod local CA.</li>
      <li><b>Android:</b> download it, then Settings → Security → Encryption &amp; credentials → Install a certificate → CA certificate. (Names vary; search Settings for “CA certificate”.)</li>
      <li><b>Firefox:</b> Settings → Privacy &amp; Security → View Certificates → Authorities → Import.</li>
    </ol></details>
    <p class="hint">Before trusting it, check the fingerprint matches the one Simple Pod printed when it started:</p>
    <p class="mono">SHA-256 ${esc(s.fingerprint)}</p>`;
}

$('#settings').addEventListener('click', async (e) => {
  const t = e.target.closest('button');
  if (!t || t.closest('#s-theme')) return;
  const run = async (fn, done) => {
    t.disabled = true;
    try {
      const r = await fn();
      if (done) toast(done);
      return r;
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      t.disabled = false;
    }
  };
  const a = t.dataset;
  if (a.auto) await run(() => api('/api/settings', { auto_update: a.auto }), `Automatic updates: ${t.textContent.toLowerCase()}`);
  else if (a.action === 'check') {
    await run(() => api('/api/update/check', {}));
  } else if (a.action === 'install') {
    if (settings.packaged) return installPackage(run);
    if (!confirm('Install the update? Simple Pod restarts when nothing is generating.')) return;
    if (await run(() => api('/api/update/install', {}))) waitForUpdate();
  } else if (a.action === 'rotate') {
    if (!confirm('Make a new access code? The old one stops working.')) return;
    await run(() => api('/api/code', {}), 'New access code made');
  } else if (a.signout) {
    if (a.current !== undefined) {
      await api('/api/logout', {});
      return location.reload();
    }
    await run(() => api(`/api/sessions/${a.signout}`, null, 'DELETE'), 'Signed out');
  } else if (a.action === 'pair') {
    await run(() => api('/api/bluetooth/pair', {}));
  } else if (a.forget) {
    if (!confirm('Forget this phone? It has to pair again to send or receive files.')) return;
    await run(() => api(`/api/bluetooth/devices/${a.forget}`, null, 'DELETE'), 'Forgotten');
  } else if (a.action === 'scan') {
    t.textContent = 'Scanning…';
    scan = (await run(() => getJSON('/api/wifi/scan'))) || scan;
  } else if (a.pick) {
    $('#wifi-form').ssid.value = a.pick;
    return $('#wifi-form').password.focus();
  } else if (a.join) {
    return switchNetwork({ ssid: a.join });
  } else if (a.action === 'hotspot') {
    return switchNetwork({ hotspot: true });
  } else return;
  loadSettings();
});

$('#settings').addEventListener('submit', (e) => {
  if (e.target.id !== 'wifi-form') return;
  e.preventDefault();
  switchNetwork({ ssid: e.target.ssid.value, password: e.target.password.value });
});

async function switchNetwork(body) {
  const target = body.hotspot ? 'the Simple Pod hotspot' : `“${body.ssid}”`;
  const pw = settings.wifi.hotspot_password;
  const how = body.hotspot ? `\n\nThen join the Wi-Fi “Simple Pod”${pw ? ` (password ${pw})` : ''} on your phone and open https://10.42.0.1` : '';
  if (!confirm(`Switch Simple Pod to ${target}? This page will lose its connection.${how}`)) return;
  try {
    await api('/api/wifi', body);
  } catch (err) {
    return toast(err.message, 'error');
  }
  netNotice = body.hotspot
    ? `Starting the hotspot. On your phone, join the “Simple Pod” Wi-Fi${pw ? ` (password ${pw})` : ''}, then open https://10.42.0.1`
    : `Joining ${target}. Put your phone on the same network, then open https://simple-pod.local`;
  renderSettings();
}

// After "Install and restart": follow along until the new version answers.
function waitForUpdate() {
  const from = status.version;
  const poll = async () => {
    try {
      const r = await fetch('/api/session').then((x) => x.json());
      if (r.version !== from) return location.reload();
      settings = await getJSON('/api/settings');
      renderSettings();
      if (settings.update.state === 'idle') return; // it failed; the error is shown
    } catch {
      // restarting
    }
    setTimeout(poll, 3000);
  };
  setTimeout(poll, 2000);
}

// ---- start ----
let started = false;
async function start() {
  session = await getJSON('/api/session');
  if (!session.authed) return showLogin();
  status = await getJSON('/api/status');
  const url = status.urls[0];
  $('#sb-url').innerHTML = `<a href="${esc(url)}">${esc(url.replace('https://', ''))}</a>`;
  $('#sb-url').title = `Also at ${status.urls.slice(1).join(', ')}`;
  $('#sb-engine').textContent = `Piper · ${status.voices.length} voices · ${status.format.toUpperCase()}`;
  $('#sb-bt').textContent = status.bluetooth ? `Bluetooth: ${status.bluetooth}` : '';
  $('#sb-version').textContent = `Simple Pod ${status.version} · works offline`;
  renderSpeakers();
  if ($('#transcript').value.trim()) parseNow();
  await refresh();
  if (!started) setInterval(() => $('#login').hidden && refresh().catch(() => {}), 3000);
  started = true;
}
start().catch((e) => $('#login').hidden && toast(`Can’t reach Simple Pod: ${e.message}`, 'error'));
