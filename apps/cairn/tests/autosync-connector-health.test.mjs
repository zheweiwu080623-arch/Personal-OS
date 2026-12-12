import { classifyConnectorFailure, createAutoSync } from '../lib/autosync.mjs';

let failures = 0;
const ok = (condition, message) => {
  if (!condition) {
    failures += 1;
    console.error(`FAIL: ${message}`);
  }
};

ok(classifyConnectorFailure(new Error('连接超时')) === 'timeout', 'Chinese timeout');
ok(classifyConnectorFailure(Object.assign(new Error('socket timeout'), { code: 'ETIMEDOUT' })) === 'timeout', 'ETIMEDOUT');
ok(classifyConnectorFailure(new Error('AUTHENTICATIONFAILED')) === 'auth', 'authentication');
ok(classifyConnectorFailure(new Error('getaddrinfo ENOTFOUND imap.example')) === 'network', 'network');
ok(classifyConnectorFailure(new Error('来源已停用')) === 'disabled', 'disabled source');
ok(classifyConnectorFailure(new Error('unexpected parser response')) === 'interface', 'interface fallback');

const notifications = [];
const decisions = [];
const failureRecords = [];
const successRecords = [];
const syncStates = [];
let failWith = new Error('连接超时');
let connectorMode = 'failure';

const store = {
  listConnectors: () => [{ source: 'email', config_json: '{}' }],
  getConnector: (source) => source === 'email' ? { source, config_json: '{}' } : null,
  clearConnectorData: () => {},
  insertConnectorData: () => {},
  listNotifications: () => notifications,
  createNotification: (row) => {
    const saved = {
      id: `n${notifications.length + 1}`,
      is_deleted: 0,
      enabled: 1,
      ...row,
    };
    notifications.push(saved);
    return saved;
  },
  appendDecision: (row) => decisions.push(row),
  recordConnectorFailure: (...args) => failureRecords.push(args),
  recordConnectorSuccess: (...args) => successRecords.push(args),
};

const ctx = {
  store,
  getConnector: (id) => id === 'email'
    ? {
        fetchAll: async () => {
          if (connectorMode === 'failure') throw failWith;
          return { items: [], raw: { messages: 0 } };
        },
      }
    : null,
  normalizeForStore: (item) => item,
  scoreItem: () => ({ verdict: 'review', score: null, reasons: [] }),
  summarizeVerdicts: () => ({ push: 0, review: 0, drop: 0 }),
  effectiveProfile: () => ({ enabled: false }),
  pushItemToPlanner: () => 0,
  getAutoSync: () => ({ connectors: { email: true } }),
  setAutoSync: (state) => syncStates.push(state),
};

const sync = createAutoSync(ctx);
const first = await sync.runAutoSync({ connectors: { email: true } });
ok(first.total === 0 && first.pushed === 0, 'failed source contributes no records');
ok(first.results.email.error === '连接超时', 'failure remains explicit');
ok(first.results.email.failure_kind === 'timeout', 'failure is classified');
ok(failureRecords.length === 1 && failureRecords[0][1] === 'timeout', 'source health records failure');
ok(notifications.length === 1, 'first failure creates one notification candidate');
ok(notifications[0].source === 'system:connector-health', 'notification has explicit system source');
ok(notifications[0].external_id === 'sync-failure:email:timeout', 'notification has stable dedupe key');
ok(decisions.some((row) => row.outcome === 'failed' && row.reason_code === 'sync-failed'), 'failure remains in decision log');

await sync.runAutoSync({ connectors: { email: true } });
ok(notifications.length === 1, 'repeated same failure does not spam duplicates');

failWith = Object.assign(new Error('LOGIN failed'), { code: 'AUTHENTICATIONFAILED' });
await sync.runAutoSync({ connectors: { email: true } });
ok(notifications.length === 2, 'different failure class creates a separate candidate');
ok(notifications[1].external_id === 'sync-failure:email:auth', 'auth candidate is separately deduped');

connectorMode = 'success';
failWith = null;
const success = await sync.runAutoSync({ connectors: { email: true } });
ok(success.total === 0 && !success.results.email.error, 'success is reported as success');
ok(successRecords.length === 1 && successRecords[0][0] === 'email', 'success clears source health error');
ok(syncStates.at(-1).last_result.results.email.failure_kind === undefined, 'last result does not retain a stale failure');

console.log(failures === 0
  ? 'autosync-connector-health.test: PASS'
  : `autosync-connector-health.test: FAIL (${failures})`);
if (failures) process.exitCode = 1;
