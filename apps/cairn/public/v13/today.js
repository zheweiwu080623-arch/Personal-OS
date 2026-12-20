const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => HTML_ESCAPES[char]);

async function read(path, { signal } = {}) {
  const response = await fetch(path, {
    cache: 'no-store',
    headers: { Accept: 'application/json' },
    signal,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) {
    throw new Error(payload?.error || `HTTP ${response.status}`);
  }
  return payload;
}

function settledValue(result) {
  return result.status === 'fulfilled' ? result.value : null;
}

function settledError(name, result) {
  return result.status === 'rejected' ? `${name}: ${String(result.reason?.message || result.reason)}` : '';
}

export async function loadToday({ signal } = {}) {
  const requests = [
    ['digest', '/api/digest?kind=both'],
    ['attention', '/api/attention'],
    ['state', '/api/state'],
    ['recommended', '/api/recommended'],
    ['jobs', '/api/job-runs?days=2'],
    ['pending', '/api/pending'],
    ['status', '/api/status'],
    ['habits', '/api/habits'],
    ['actionInbox', '/api/workspace/action-inbox'],
  ];
  const settled = await Promise.allSettled(requests.map(([, path]) => read(path, { signal })));
  const data = { loadedAt: new Date().toISOString(), errors: [], sources: {} };
  requests.forEach(([name], index) => {
    data[name] = settledValue(settled[index]);
    data.sources[name] = settled[index].status === 'fulfilled' ? 'ok' : 'unavailable';
    const error = settledError(name, settled[index]);
    if (error) data.errors.push(error);
  });
  return data;
}

function when(value) {
  if (!value) return 'unknown time';
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? String(value) : time.toLocaleString();
}

function list(value) {
  if (Array.isArray(value)) return value;
  if (Array.isArray(value?.items)) return value.items;
  if (Array.isArray(value?.data)) return value.data;
  return [];
}

function briefingCard(digest) {
  if (!digest) return '<section class="v13-panel unified-today-card"><div class="v13-empty-state"><h3>Briefing unavailable</h3><p>The digest owner did not return data. This is unavailable, not an empty day.</p></div></section>';
  const briefs = digest.briefs || {};
  const brief = briefs.morning || briefs.evening || digest.morning || digest.evening || digest;
  const rows = Array.isArray(brief.top) ? brief.top.slice(0, 3) : [];
  return `<section class="v13-panel unified-today-card unified-span-2" data-source="digest.v1">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">DAILY REPORT · BRIEFING</p><h2>${esc(brief.title || 'Daily Briefing')}</h2></div><span class="v13-badge badge-green">LIVE REPORT</span></div>
    <p class="v13-page-subtitle">${esc(brief.focus || 'Today')} · generated ${esc(when(brief.generated_at))}</p>
    <div class="unified-briefing-list">${rows.length ? rows.map((item, index) => `<article><b>${index + 1}</b><div><h3>${esc(item.title || item.text || 'Untitled')}</h3><p>${esc(item.why || item.reason || 'Why is not supplied by the digest owner.')}</p><small>${esc(item.source || 'source unknown')}</small></div></article>`).join('') : '<div class="v13-empty-inline">The briefing owner returned no Top priorities.</div>'}</div>
    <p class="v13-help">Briefing is a read-only projection. It is not Evidence, and a generated report is not a completed Task.</p>
  </section>`;
}

function priorityCard(attention) {
  const items = list(attention?.now).filter((item) => ['p0', 'p1'].includes(String(item.tier || '').toLowerCase())).slice(0, 5);
  return `<section class="v13-panel unified-today-card" data-source="attention.v1">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">TODAY PRIORITY</p><h2>What needs attention</h2></div><span class="v13-badge badge-blue">READ-ONLY</span></div>
    ${items.length ? `<div class="unified-priority-list">${items.map((item) => `<article><span class="unified-tier">${esc(String(item.tier || 'p?').toUpperCase())}</span><div><h3>${esc(item.title || item.ref_id || 'Untitled')}</h3><p>${esc(item.why || item.subtitle || 'No why supplied.')}</p><small>${esc(item.source || 'source unknown')} · ${esc(item.ref_kind || 'item')}:${esc(item.ref_id || item.id || '')}</small></div></article>`).join('')}</div>` : '<div class="v13-empty-inline">No P0/P1 item is present in the attention projection.</div>'}
  </section>`;
}

function needsYouCard(inbox) {
  const items = list(inbox).filter((item) => item?.requires_user_action === true || item?.source === 'action-inbox' || item?.action_id || item?.required_action);
  return `<section class="v13-panel unified-today-card" data-source="action-inbox">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">NEEDS YOU</p><h2>Explicit user actions only</h2></div><span class="v13-badge ${items.length ? 'badge-yellow' : 'badge-green'}">${items.length} REQUIRED</span></div>
    ${items.length ? items.slice(0, 6).map((item) => `<article class="unified-action-row"><div><h3>${esc(item.title || item.action_id || 'Required action')}</h3><p>${esc(item.reason || item.required_action || 'The owner requested an explicit user action.')}</p></div><a class="v13-btn v13-btn--soft" href="#/activity">Review in Activity</a></article>`).join('') : '<div class="v13-empty-inline">No explicit owner action is waiting. Observed warnings are not promoted into Needs You.</div>'}
  </section>`;
}

function observedHandledNext(data) {
  const sources = data.attention?.system?.sources || [];
  const observed = sources.length
    ? sources.slice(0, 6).map((source) => `<li><b>${esc(source.label || source.id)}</b><span>${esc(source.state || 'unknown')}${source.age_hours != null ? ` · ${esc(source.age_hours)}h old` : ''}</span></li>`).join('')
    : '<li><span>Source observations unavailable.</span></li>';
  const jobs = list(data.jobs?.runs || data.jobs?.jobs || data.jobs).slice(0, 6);
  const handled = jobs.length
    ? jobs.map((run) => `<li><b>${esc(run.job || run.name || run.kind || 'system job')}</b><span>${esc(run.status || run.result || 'unknown')} · ${esc(when(run.finished_at || run.at || run.started_at))}</span></li>`).join('')
    : '<li><span>No job-run history returned. This is not proof that nothing ran.</span></li>';
  const blocks = Array.isArray(data.attention?.today?.blocks) ? data.attention.today.blocks.slice(0, 6) : [];
  const next = blocks.length
    ? blocks.map((block) => `<li><b>${esc(block.title || 'Untitled')}</b><span>${esc(block.origin_label || block.origin || 'source unknown')} · ${esc(block.start || '')}</span></li>`).join('')
    : '<li><span>No upcoming block is present in the today projection.</span></li>';
  return `<section class="v13-panel unified-triple"><div><p class="v13-eyebrow">OBSERVED</p><h2>Source facts</h2><ul class="unified-fact-list">${observed}</ul></div><div><p class="v13-eyebrow">SYSTEM HANDLED</p><h2>Runs with receipts</h2><ul class="unified-fact-list">${handled}</ul></div><div><p class="v13-eyebrow">NEXT</p><h2>Proposed or planned</h2><ul class="unified-fact-list">${next}</ul></div></section>`;
}

function habitsCard(state, habitsPayload) {
  const habits = list(habitsPayload?.habits || state?.habits || habitsPayload);
  const logs = list(habitsPayload?.habit_logs || state?.habit_logs);
  const today = new Date();
  const key = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  return `<section class="v13-panel unified-today-card" data-source="habits-owner">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">GROWTH · HABITS</p><h2>Real habit history</h2></div><span class="v13-badge badge-blue">LIVE OWNER</span></div>
    ${habits.length ? `<div class="unified-habit-list">${habits.map((habit) => {
      const days = logs.filter((log) => log.habit_id === habit.id && log.done).map((log) => log.date);
      const doneToday = days.includes(key);
      return `<article><div><h3>${esc(habit.icon || '△')} ${esc(habit.name || habit.title || habit.id)}</h3><small>${days.length} recorded day${days.length === 1 ? '' : 's'} · streak is derived from owner logs</small></div><button class="v13-btn ${doneToday ? 'v13-btn--primary' : 'v13-btn--soft'}" data-habit-toggle="${esc(habit.id)}" data-date="${key}">${doneToday ? 'Done today' : 'Record today'}</button></article>`;
    }).join('')}</div>` : '<div class="v13-empty-state v13-empty-state--small"><h3>No habits in this isolated Owner</h3><p>The empty state is real. No sample history is shown.</p></div>'}
  </section>`;
}

function musicCard(music) {
  const tracks = music?.tracks || [];
  const track = music?.track || tracks[music?.index || 0] || null;
  return `<section class="v13-panel unified-today-card" data-source="local-music">
    <div class="v13-panel-head"><div><p class="v13-eyebrow">LOCAL MUSIC</p><h2>${track ? esc(track.title || track.name || 'Current track') : 'No current track'}</h2></div><span class="v13-badge badge-purple">LOCAL-ONLY</span></div>
    <p class="v13-page-subtitle">${track ? esc(track.artist || 'Local library') : music?.error ? esc(music.error) : 'Choose a local music directory in settings or use Scan.'}</p>
    <div class="unified-music-controls"><button class="v13-btn v13-btn--soft" data-music-action="previous">Previous</button><button class="v13-btn v13-btn--primary" data-music-action="${music?.status === 'playing' ? 'pause' : 'play'}">${music?.status === 'playing' ? 'Pause' : 'Play'}</button><button class="v13-btn v13-btn--soft" data-music-action="next">Next</button><button class="v13-btn v13-btn--soft" data-music-action="scan">Scan library</button></div>
    <p class="v13-help">${tracks.length} track${tracks.length === 1 ? '' : 's'} returned by the local Owner. Playback continues across Shell routes.</p>
  </section>`;
}

export function renderToday(data, { state, live, music } = {}) {
  const errors = data.errors?.length ? `<details class="unified-source-warning"><summary>${data.errors.length} Today source warning${data.errors.length === 1 ? '' : 's'}</summary><ul>${data.errors.map((error) => `<li>${esc(error)}</li>`).join('')}</ul></details>` : '';
  const inbox = live?.actionInbox
    || data.actionInbox?.data?.items
    || data.actionInbox?.items
    || (Array.isArray(data.actionInbox?.data) ? data.actionInbox.data : [])
    || [];
  return `<div class="v13-page unified-today-page" data-page="today" data-source="owner-backed">
    <header class="v13-page-header"><div><p class="v13-eyebrow">PERSONAL LIFE & ATTENTION</p><h1>Today</h1><p class="v13-page-subtitle">Briefing, priority, habits, local music and explicit user actions in one owner-backed surface.</p></div><div class="v13-page-actions"><span class="v13-badge badge-green">LIVE / PARTIAL</span><button class="v13-btn v13-btn--soft" data-action="refresh-today">Refresh</button></div></header>
    ${errors}
    <div class="unified-today-grid">${briefingCard(data.digest)}${priorityCard(data.attention)}${needsYouCard(inbox)}${observedHandledNext(data)}${habitsCard(data.state, data.habits)}${musicCard(music || {})}</div>
  </div>`;
}
