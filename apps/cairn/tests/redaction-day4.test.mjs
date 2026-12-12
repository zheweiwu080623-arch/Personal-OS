import {
  installConsoleRedaction, publicCodexSnapshot, publicPlanExport,
  redactHeaders, redactObject, redactText, redactUrl,
} from '../lib/redaction.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('redaction-day4.test.mjs');
const text = 'Authorization: Bearer abc123 api_key=sk-test password=hunter2 '
  + 'https://user:password@example.com/api?token=secret&ok=1 '
  + 'D:\\Users\\alice\\project\\mail.json /home/alice/private.txt';
const safe = redactText(text);
for (const bad of ['abc123', 'sk-test', 'hunter2', 'secret', 'alice']) {
  ok(`text redacts ${bad}`, !safe.includes(bad), safe);
}
ok('text keeps non-sensitive URL query and local path marker',
  safe.includes('ok=1') && safe.includes('[LOCAL_PATH_REDACTED]'));
const url = redactUrl('https://user:pass@example.com/x?token=secret&safe=yes');
ok('URL redacts userinfo and token only', !url.includes('pass') && !url.includes('secret')
  && url.includes('safe=yes'), url);
const headers = redactHeaders({ Authorization: 'Bearer secret', Accept: 'json' });
ok('header redaction keeps non-secret header', headers.Accept === 'json' && headers.Authorization === '[REDACTED]');
const nested = redactObject({
  password: 'nested-secret', local_path: 'C:\\Users\\alice\\x',
  nested: { token: 'nested-token', note: 'safe' }, list: [{ secret: 'list-secret' }],
});
const blob = JSON.stringify(nested);
ok('nested object redaction is recursive and bounded',
  !blob.includes('nested-secret') && !blob.includes('alice')
  && !blob.includes('nested-token') && !blob.includes('list-secret')
  && nested.nested.note === 'safe');
const snapshot = publicCodexSnapshot({
  connected: true,
  home: 'C:\\Users\\alice\\.codex',
  automations: [{ id: 'a', path: 'C:\\Users\\alice\\automation.toml', prompt: 'token=secret' }],
});
ok('Codex public projection removes home and automation paths',
  snapshot.home_configured === true && !('home' in snapshot)
  && !('path' in snapshot.automations[0])
  && !JSON.stringify(snapshot).includes('alice')
  && !JSON.stringify(snapshot).includes('secret'), JSON.stringify(snapshot));
const plan = publicPlanExport({
  formats: ['md'], paths: ['C:\\Users\\alice\\.codex\\planner\\daily-plan.md'],
  exports: ['D:\\ExampleWorkspace\\data\\export\\tasks.json'],
});
ok('plan export returns file names, not absolute locations',
  plan.paths[0] === 'daily-plan.md' && plan.exports[0] === 'tasks.json'
  && !JSON.stringify(plan).includes('alice'));
const captured = [];
const fakeConsole = {
  log: (...args) => captured.push(args), info() {}, warn() {}, error() {}, debug() {},
};
installConsoleRedaction(fakeConsole);
fakeConsole.log('token=secret C:\\Users\\alice\\private.txt', { password: 'nested' });
ok('console output is redacted at the shared boundary',
  !JSON.stringify(captured).includes('secret')
  && !JSON.stringify(captured).includes('alice')
  && !JSON.stringify(captured).includes('nested'), JSON.stringify(captured));

console.log('');
if (failures) process.exit(1);
console.log('redaction-day4.test: PASS');
