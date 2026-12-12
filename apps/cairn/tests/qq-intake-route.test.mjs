import { createQqIntakeRoutes } from '../lib/routes/qq-intake.mjs';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (!condition) failures += 1;
  console.log(`${condition ? 'PASS' : 'FAIL'} ${label}${!condition && detail ? ` -- ${detail}` : ''}`);
};

const calls = [];
const routes = createQqIntakeRoutes({
  dataDir: 'isolated',
  sendJson: (res, code, body) => { res.code = code; res.body = body; },
  readBody: async (req) => req.body || {},
  run: async (args, options) => {
    calls.push({ args, options });
    if (args[0] === 'pair-start') {
      return { ok: true, challenge: '123456', expires_in_seconds: 600 };
    }
    if (args[0] === 'setup') {
      return { ok: true, configured: true, app_secret_present: true };
    }
    if (args[0] === 'mock-receive') {
      return { ok: true, cairn_ref: 'cairn:learning-material:test' };
    }
    return { ok: true, paired: true, configured: true };
  },
});
const response = () => ({ code: null, body: null });
const request = (method, body) => ({ method, body });
const url = (path) => new URL(`http://127.0.0.1:3210${path}`);

const status = response();
await routes.handleQq(request('GET'), status, url('/api/learning/qq/status'));
ok('QQ status is a bounded Pigeon helper call',
  status.code === 200 && calls.at(-1).args[0] === 'status');

const setup = response();
await routes.handleQq(request('POST', {
  app_id: 'app', app_secret: 'secret', scenario: 'channel',
}), setup, url('/api/learning/qq/setup'));
ok('QQ setup passes credentials over stdin instead of argv',
  setup.code === 200
    && calls.at(-1).args.join(' ').includes('--json-stdin')
    && !calls.at(-1).args.join(' ').includes('secret')
    && calls.at(-1).options.stdin.includes('"app_secret":"secret"'));

const pair = response();
await routes.handleQq(request('POST', {}), pair, url('/api/learning/qq/pair/start'));
ok('QQ pairing challenge is generated locally',
  pair.code === 200 && pair.body.challenge === '123456');

const mock = response();
await routes.handleQq(request('POST', {
  event: { t: 'C2C_MESSAGE_CREATE', id: 'mock-event' },
}), mock, url('/api/learning/qq/mock-receive'));
ok('mock QQ event is handed to the Pigeon intake boundary',
  mock.code === 200 && calls.at(-1).args[0] === 'mock-receive');

console.log(failures ? `qq-intake-route.test: FAIL (${failures})` : 'qq-intake-route.test: PASS');
process.exit(failures ? 1 : 0);
