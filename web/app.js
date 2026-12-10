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
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>`;
document.querySelectorAll('[data-icon]').forEach((el) => el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)));
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

async function api(path, body, method = body ? 'POST' : 'GET') {
  const res = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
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
const pct = (m) => (m.total ? Math.floor((100 * m.done) / m.total) : 0);

// ---- theme: system → light → dark ----
const media = matchMedia('(prefers-color-scheme: dark)');
function applyTheme() {
  const t = localStorage.theme || 'system';
  document.documentElement.classList.toggle('dark', t === 'dark' || (t === 'system' && media.matches));
  $('#theme').innerHTML = icon({ system: 'monitor', light: 'sun', dark: 'moon' }[t]);
  $('#theme').title = `Theme: ${t} (click to change)`;
  $('#theme').setAttribute('aria-label', $('#theme').title);
}
$('#theme').onclick = () => {
  const order = ['system', 'light', 'dark'];
  localStorage.theme = order[(order.indexOf(localStorage.theme || 'system') + 1) % 3];
  applyTheme();
};
media.addEventListener('change', applyTheme);
applyTheme();

const hour = new Date().getHours();
$('#greeting').textContent = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';

// ---- editor ----
let status = { voices: [], defaults: [], urls: [] };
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
  audio.hidden = $('#p-download').hidden = !ready;
  if (ready && audio.dataset.id !== m.id) {
    audio.dataset.id = m.id;
    audio.src = `/api/podcasts/${m.id}/audio`;
    $('#p-download').href = `/api/podcasts/${m.id}/audio?download=1`;
  }
  $('#p-delete').lastChild.textContent = active ? 'Cancel and delete' : 'Delete';
}

function select(id) {
  if (selected !== id) {
    const audio = $('#p-audio');
    audio.pause();
    audio.removeAttribute('src');
    delete audio.dataset.id;
  }
  selected = id;
  document.body.dataset.view = 'play';
  $('#editor').hidden = true;
  $('#player').hidden = false;
  renderLibrary();
  renderPlayer();
  window.scrollTo(0, 0); // phones: the library sits below the player
}

function showEditor() {
  selected = null;
  $('#p-audio').pause();
  document.body.dataset.view = 'edit';
  $('#editor').hidden = false;
  $('#player').hidden = true;
  renderLibrary();
}

$('#back').onclick = $('#new').onclick = $('#home-tab').onclick = () => {
  showEditor();
  $('#transcript').focus();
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

async function init() {
  status = await getJSON('/api/status');
  const url = status.urls[0];
  $('#sb-url').innerHTML = `<a href="${esc(url)}">${esc(url.replace('http://', ''))}</a>`;
  $('#sb-url').title = `Also at ${status.urls.slice(1).join(', ')}`;
  $('#sb-engine').textContent = `Piper · ${status.voices.length} voices · ${status.format.toUpperCase()}`;
  $('#sb-bt').textContent = status.bluetooth ? `Bluetooth: ${status.bluetooth}` : '';
  renderSpeakers();
  if ($('#transcript').value.trim()) parseNow();
  await refresh();
  setInterval(() => refresh().catch(() => {}), 3000);
}
init().catch((e) => toast(`Can’t reach Simple Pod: ${e.message}`, 'error'));
