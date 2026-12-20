import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { routeFromHash, ROUTES } from '../public/v13/model.js';
import { renderToday } from '../public/v13/today.js';
import { eventTruth, localDateKey, renderCalendar } from '../public/v13/calendar.js';
import { onboardingSteps, renderOnboarding, shouldShowFirstRun } from '../public/v13/onboarding.js';
import { renderWallpaperPreferences, wallpaperEngine } from '../public/v13/wallpaper-engine.js';
import { localMusic } from '../public/v13/music-service.js';

test('R1 canonical default is Today and calendar is a global route', () => {
  assert.equal(routeFromHash('').page, 'today');
  assert.equal(routeFromHash('#/today').page, 'today');
  assert.equal(routeFromHash('#/calendar?view=week').page, 'calendar');
  assert.equal(ROUTES.some(([id]) => id === 'today'), true);
  assert.equal(ROUTES.some(([id]) => id === 'calendar'), true);
});

test('Today view keeps briefing, priority, needs-you and life modules semantically separate', () => {
  const today = new Date();
  const key = localDateKey(today);
  const html = renderToday({
    errors: [],
    digest: { briefs: { morning: { title: 'Owner Morning Brief', generated_at: today.toISOString(), top: [{ title: 'Real digest priority', source: 'owner' }] } } },
    attention: { now: { items: [{ tier: 'p0', title: 'Owner attention item', why: 'Owner supplied why', source: 'owner' }] }, today: { blocks: [] }, system: { sources: [{ label: 'owner-source', state: 'ok' }] } },
    jobs: { runs: [{ job: 'digest-build', status: 'ok' }] },
    state: { habits: [{ id: 'h1', name: 'Owner Habit', icon: '△' }], habit_logs: [] },
    actionInbox: { data: { items: [] } },
  }, { music: { tracks: [], index: 0, status: 'ready', localOnly: true } });
  assert.match(html, /DAILY REPORT/);
  assert.match(html, /TODAY PRIORITY/);
  assert.match(html, /NEEDS YOU/);
  assert.match(html, /Explicit user actions only/);
  assert.match(html, /No explicit owner action is waiting/);
  assert.match(html, /OBSERVED/);
  assert.match(html, /SYSTEM HANDLED/);
  assert.match(html, /NEXT/);
  assert.match(html, /Owner Habit/);
  assert.match(html, /LOCAL-ONLY/);
  assert.equal(html.includes(`${key}`), true);
});

test('Calendar truth states are explicit and do not coerce unknown to fact', () => {
  assert.equal(eventTruth({ origin: 'confirmed' }).label, 'Fact / Confirmed');
  assert.equal(eventTruth({ truth_state: 'proposed' }).label, 'Proposed');
  assert.equal(eventTruth({ origin: 'inferred' }).label, 'Inferred');
  assert.equal(eventTruth({}).label, 'Unknown truth state');
  const date = new Date(2026, 11, 20, 10, 0, 0);
  const html = renderCalendar({
    timezone: 'Asia/Shanghai',
    errors: [],
    events: [
      { id: 'e1', title: 'Confirmed owner event', start: date, end: new Date(date.getTime() + 3600000), allDay: false, source: 'owner', origin: 'confirmed', truth: eventTruth({ origin: 'confirmed' }), timezone: 'Asia/Shanghai', freshness: '2m', conflict: false, notes: '' },
      { id: 'e2', title: 'Inferred review block', start: new Date(date.getTime() + 7200000), end: new Date(date.getTime() + 10800000), allDay: false, source: 'proposal', origin: 'inferred', truth: eventTruth({ origin: 'inferred' }), timezone: 'Asia/Shanghai', freshness: 'warning', conflict: false, notes: '' },
    ],
  }, { view: 'day', date: '2026-12-20' });
  assert.match(html, /Fact \/ Confirmed/);
  assert.match(html, /Inferred/);
  assert.match(html, /SOURCE & FRESHNESS/);
  assert.match(html, /does not start, stop or change Wallpaper Engine/);
});

test('Onboarding gate is first-run and completion can only come from preference state', () => {
  assert.equal(shouldShowFirstRun({ prefs: {} }), true);
  assert.equal(shouldShowFirstRun({ prefs: { wizard: { dismissed: true } } }), false);
  assert.equal(shouldShowFirstRun({ prefs: { wizard: { completed_at: '2026-12-20T00:00:00Z' } } }), false);
  const data = {
    prefs: { theme: 'p5', wizard: { done: { modules: true } } },
    connectors: { counts: { canvas: 1 } },
    profile: { profile: { keywords: ['research'] } },
    flows: { count: 1 },
    errors: [],
  };
  const steps = onboardingSteps(data);
  assert.equal(steps.length, 5);
  assert.equal(steps.filter((step) => step.done).length, 5);
  const html = renderOnboarding(data);
  assert.match(html, /5\/5 COMPLETE/);
  assert.match(html, /Skip onboarding and enter Today/);
});

test('Wallpaper picker preserves theme rotate random and is independent from Calendar modules', () => {
  const snapshot = {
    status: 'ready', error: '', theme: 'p5', dirConfigured: false, current: 'p5r', map: { p5: 'p5r', p3r: '3210179384' },
    prefs: { mode: 'rotate', period: 'hour' }, wallpapers: [{ id: 'p5r', name: 'P5R', has_video: true, style: 'p5', preview_url: '/api/wallpapers/p5r/preview' }],
  };
  const html = renderWallpaperPreferences(snapshot);
  assert.match(html, /Theme/);
  assert.match(html, /Rotate/);
  assert.match(html, /Random/);
  assert.match(html, /DESKTOP GLOBAL SERVICE/);
  assert.match(html, /independent from Calendar/);
  assert.equal('calendar' in wallpaperEngine.snapshot(), false);
  const serviceSource = readFileSync(new URL('../public/v13/wallpaper-engine.js', import.meta.url), 'utf8');
  assert.equal(/from\s+['"].*calendar/i.test(serviceSource), false);
  assert.equal(/\/api\/.*calendar/i.test(serviceSource), false);
});

test('Local music singleton is persistent shell-level state and local-only', () => {
  const snapshot = localMusic.snapshot();
  assert.equal(snapshot.localOnly, true);
  assert.equal(Array.isArray(snapshot.tracks), true);
  assert.equal(typeof localMusic.play, 'function');
  assert.equal(typeof localMusic.next, 'function');
});
