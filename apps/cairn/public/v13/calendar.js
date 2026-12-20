const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ESC[char]);

async function read(path, { signal } = {}) {
  const response = await fetch(path, { cache: 'no-store', headers: { Accept: 'application/json' }, signal });
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.ok === false) throw new Error(payload?.error || `HTTP ${response.status}`);
  return payload;
}

export function localDateKey(date = new Date()) {
  const value = date instanceof Date ? date : new Date(date);
  return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`;
}

export function parseDateKey(value, fallback = new Date()) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ''));
  if (!match) return new Date(fallback.getFullYear(), fallback.getMonth(), fallback.getDate());
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
}

function eventDate(event) {
  const raw = event.start_at || event.start || event.startTime || event.date || '';
  const date = raw ? new Date(raw) : null;
  return date && !Number.isNaN(date.getTime()) ? date : null;
}

export function eventTruth(event) {
  const explicit = String(event.truth_state || event.epistemic_status || '').trim().toLowerCase();
  if (['fact', 'confirmed', 'verified', 'owner'].includes(explicit)) return { label: 'Fact / Confirmed', tone: 'green' };
  if (['proposed', 'proposal', 'planned'].includes(explicit)) return { label: 'Proposed', tone: 'yellow' };
  if (['inferred', 'predicted', 'suggested'].includes(explicit)) return { label: 'Inferred', tone: 'purple' };
  const origin = String(event.origin || event.kind || event.source_kind || '').toLowerCase();
  if (['inferred', 'suggestion', 'suggested'].includes(origin)) return { label: 'Inferred', tone: 'purple' };
  if (['proposed', 'proposal', 'plan'].includes(origin)) return { label: 'Proposed', tone: 'yellow' };
  if (['confirmed', 'external', 'manual', 'event', 'course', 'calendar-owner'].includes(origin)) return { label: 'Fact / Confirmed', tone: 'green' };
  if (event.authority === 'cairn' && event.source) return { label: 'Fact / Owner record', tone: 'green' };
  return { label: 'Unknown truth state', tone: 'blue' };
}

function normalizeEvent(event, origin) {
  const start = eventDate(event);
  return {
    id: event.id || event.ref_id || event.external_id || `${origin}_${start?.getTime() || 0}_${event.title || ''}`,
    title: event.title || event.summary || 'Untitled event',
    start,
    end: event.end_at || event.end ? new Date(event.end_at || event.end) : null,
    allDay: Boolean(event.all_day || event.allDay),
    source: event.source || event.origin_label || origin,
    origin: event.origin || origin,
    truth: eventTruth(event),
    timezone: event.timezone || event.tz || event.time_zone || 'browser local timezone',
    freshness: event.freshness || event.source_status || (event.age_hours != null ? `${event.age_hours}h old` : 'freshness not supplied'),
    conflict: event.conflict === true || String(event.status || '').toLowerCase() === 'conflict',
    notes: event.notes || event.description || '',
    raw: event,
  };
}

export async function loadCalendar({ signal } = {}) {
  const requests = [
    ['state', '/api/state'],
    ['blocks', '/api/schedule-loop/blocks'],
    ['status', '/api/status'],
  ];
  const settled = await Promise.allSettled(requests.map(([, path]) => read(path, { signal })));
  const data = { errors: [], sources: {} };
  requests.forEach(([name], index) => {
    data[name] = settled[index].status === 'fulfilled' ? settled[index].value : null;
    data.sources[name] = settled[index].status === 'fulfilled' ? 'ok' : 'unavailable';
    if (settled[index].status === 'rejected') data.errors.push(`${name}: ${String(settled[index].reason?.message || settled[index].reason)}`);
  });
  const stateEvents = Array.isArray(data.state?.events) ? data.state.events : [];
  const blockEvents = Array.isArray(data.blocks?.blocks) ? data.blocks.blocks : Array.isArray(data.blocks) ? data.blocks : [];
  const seen = new Set();
  data.events = [...stateEvents.map((event) => normalizeEvent(event, 'calendar-owner')), ...blockEvents.map((event) => normalizeEvent(event, 'schedule'))]
    .filter((event) => {
      if (!event.start) return false;
      if (seen.has(event.id)) return false;
      seen.add(event.id);
      return true;
    })
    .sort((left, right) => left.start - right.start);
  data.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'local';
  return data;
}

export function calendarHash(view = 'month', date = localDateKey()) {
  return `#/calendar?view=${encodeURIComponent(view)}&date=${encodeURIComponent(date)}`;
}

function shiftDate(date, unit, amount) {
  const next = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  if (unit === 'day') next.setDate(next.getDate() + amount);
  else if (unit === 'week') next.setDate(next.getDate() + amount * 7);
  else next.setMonth(next.getMonth() + amount);
  return next;
}

function startOfWeek(date) {
  const next = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const mondayOffset = (next.getDay() + 6) % 7;
  next.setDate(next.getDate() - mondayOffset);
  return next;
}

function timeLabel(event) {
  if (!event.start) return 'Time unknown';
  if (event.allDay) return 'All day';
  return event.start.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function eventChip(event) {
  const range = event.end && !Number.isNaN(event.end.getTime()) ? ` – ${event.end.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : '';
  return `<li class="unified-calendar-event ${event.conflict ? 'is-conflict' : ''}"><span class="v13-state-dot ${event.truth.tone}"></span><div><b>${esc(event.title)}</b><small>${esc(timeLabel(event))}${esc(range)} · ${esc(event.source)} · ${esc(event.truth.label)}</small></div></li>`;
}

function monthView(date, events) {
  const first = new Date(date.getFullYear(), date.getMonth(), 1);
  const gridStart = startOfWeek(first);
  const cells = Array.from({ length: 42 }, (_, index) => {
    const day = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + index);
    return { day, key: localDateKey(day), inMonth: day.getMonth() === date.getMonth() };
  });
  return `<div class="unified-calendar-grid unified-calendar-grid--month">${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((name) => `<div class="unified-calendar-dow">${name}</div>`).join('')}${cells.map(({ day, key, inMonth }) => {
    const rows = events.filter((event) => localDateKey(event.start) === key);
    return `<div class="unified-calendar-cell ${inMonth ? '' : 'is-outside'} ${key === localDateKey() ? 'is-today' : ''}"><a href="${calendarHash('day', key)}"><b>${day.getDate()}</b></a>${rows.slice(0, 3).map((event) => `<a class="unified-calendar-mini ${event.conflict ? 'is-conflict' : ''}" href="${calendarHash('day', key)}">${esc(event.title)}</a>`).join('')}${rows.length > 3 ? `<small>+${rows.length - 3} more</small>` : ''}</div>`;
  }).join('')}</div>`;
}

function weekView(date, events) {
  const start = startOfWeek(date);
  const days = Array.from({ length: 7 }, (_, index) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + index));
  return `<div class="unified-calendar-week">${days.map((day) => {
    const key = localDateKey(day);
    const rows = events.filter((event) => localDateKey(event.start) === key);
    return `<section class="${key === localDateKey() ? 'is-today' : ''}"><header><b>${day.toLocaleDateString([], { weekday: 'short' })}</b><span>${day.getDate()}</span></header>${rows.length ? `<ul>${rows.map(eventChip).join('')}</ul>` : '<p class="v13-help">No records returned.</p>'}</section>`;
  }).join('')}</div>`;
}

function dayView(date, events) {
  const rows = events.filter((event) => localDateKey(event.start) === localDateKey(date));
  return `<div class="unified-calendar-day"><h2>${esc(date.toLocaleDateString([], { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' }))}</h2>${rows.length ? `<ul class="unified-calendar-agenda">${rows.map((event) => `<li class="${event.conflict ? 'is-conflict' : ''}"><time>${esc(timeLabel(event))}</time><div><h3>${esc(event.title)}</h3><p>${esc(event.notes || 'No description supplied by the Owner.')}</p><div><span class="v13-badge badge-${event.truth.tone}">${esc(event.truth.label)}</span><span class="v13-badge">Source · ${esc(event.source)}</span><span class="v13-badge">TZ · ${esc(event.timezone)}</span><span class="v13-badge">${esc(event.freshness)}</span>${event.conflict ? '<span class="v13-badge badge-yellow">Conflict</span>' : ''}</div></div></li>`).join('')}</ul>` : '<div class="v13-empty-state"><h3>No calendar records for this day</h3><p>The Owner returned an empty set. No sample events were inserted.</p></div>'}</div>`;
}

export function renderCalendar(data, { view = 'month', date = localDateKey() } = {}) {
  const current = parseDateKey(date);
  const normalizedView = ['month', 'week', 'day'].includes(view) ? view : 'month';
  const unit = normalizedView === 'month' ? 'month' : normalizedView === 'week' ? 'week' : 'day';
  const title = normalizedView === 'month'
    ? current.toLocaleDateString([], { month: 'long', year: 'numeric' })
    : normalizedView === 'week'
      ? `${localDateKey(startOfWeek(current))} — ${localDateKey(shiftDate(startOfWeek(current), 'day', 6))}`
      : current.toLocaleDateString([], { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
  const body = normalizedView === 'month' ? monthView(current, data.events) : normalizedView === 'week' ? weekView(current, data.events) : dayView(current, data.events);
  const warnings = data.errors?.length ? `<details class="unified-source-warning"><summary>${data.errors.length} calendar source warning${data.errors.length === 1 ? '' : 's'}</summary><ul>${data.errors.map((error) => `<li>${esc(error)}</li>`).join('')}</ul></details>` : '';
  return `<div class="v13-page unified-calendar-page" data-page="calendar" data-calendar-view="${normalizedView}" data-source="calendar-owner">
    <header class="v13-page-header"><div><p class="v13-eyebrow">INDEPENDENT GLOBAL MODULE</p><h1>Calendar</h1><p class="v13-page-subtitle">Month, week and day from the calendar Owner. This page is independent from Wallpaper Engine.</p></div><div class="v13-page-actions"><span class="v13-badge badge-green">OWNER / CONNECTOR</span><span class="v13-badge">TZ · ${esc(data.timezone)}</span></div></header>
    ${warnings}
    <section class="v13-panel unified-calendar-toolbar"><div class="unified-segmented">${['month', 'week', 'day'].map((name) => `<a class="${name === normalizedView ? 'is-active' : ''}" href="${calendarHash(name, localDateKey(current))}">${name[0].toUpperCase() + name.slice(1)}</a>`).join('')}</div><div class="unified-calendar-nav"><a class="v13-btn v13-btn--soft" href="${calendarHash(normalizedView, localDateKey(shiftDate(current, unit, -1)))}">Previous</a><a class="v13-btn v13-btn--soft" href="${calendarHash(normalizedView, localDateKey())}">Today</a><a class="v13-btn v13-btn--soft" href="${calendarHash(normalizedView, localDateKey(shiftDate(current, unit, 1)))}">Next</a></div><h2>${esc(title)}</h2></section>
    <section class="v13-panel unified-calendar-canvas">${body}</section>
    <section class="v13-panel unified-calendar-source"><div><p class="v13-eyebrow">SOURCE & FRESHNESS</p><h2>Truth states stay explicit</h2></div><div class="unified-calendar-legend"><span><i class="v13-state-dot green"></i>Fact / Confirmed</span><span><i class="v13-state-dot yellow"></i>Proposed</span><span><i class="v13-state-dot purple"></i>Inferred</span><span><i class="v13-state-dot blue"></i>Unknown</span></div><p class="v13-help">${data.events.length} authoritative or projected record${data.events.length === 1 ? '' : 's'} returned. Calendar availability, switching view, or API failure does not start, stop or change Wallpaper Engine.</p></section>
  </div>`;
}
