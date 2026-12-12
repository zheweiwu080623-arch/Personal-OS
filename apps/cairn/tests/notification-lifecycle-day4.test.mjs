// Day 4 notification aggregation/lifecycle contract.
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const tmp = mkdtempSync(join(process.env.PLANNER_TEST_TMP || tmpdir(), 'cairn-d4-notify-'));
process.env.PLANNER_DATA_DIR = tmp;
const { store } = await import('../lib/store.mjs');
const { notificationFingerprint } = await import('../lib/notification-events.mjs');

let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log(`  PASS ${label}`);
  else { failures += 1; console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`); }
};

console.log('notification-lifecycle-day4.test.mjs');
const key = notificationFingerprint({
  source: 'mail-bridge', event: 'mail-failure', operation: 'imap',
  accountRef: 'account_safe', errorCode: 'AUTHENTICATION_FAILED', targetRef: 'account_safe',
});
const base = {
  notification_key: key, title: '邮箱认证失败', message: '需要更新授权',
  trigger_at: new Date().toISOString(), source: 'mail-bridge',
  external_id: 'account_safe', severity: 'error', retry_state: 'MANUAL_REQUIRED',
};
const first = store.upsertNotificationEvent(base);
const second = store.upsertNotificationEvent({ ...base, message: '重复失败' });
const third = store.upsertNotificationEvent({ ...base, message: '再次重复' });
ok('same fingerprint produces one notification row', store.listNotifications().filter((n) => n.notification_key === key).length === 1);
ok('repeated failures increment occurrence_count', Number(third.occurrence_count) === 3, JSON.stringify(third));
ok('first notification is OPEN and carries stable key', second.lifecycle_state === 'OPEN' && first.notification_key === key);

const acknowledged = store.acknowledgeNotification(second.id);
ok('acknowledgment changes lifecycle without changing delivery state',
  acknowledged.lifecycle_state === 'ACKNOWLEDGED' && acknowledged.delivery_state === first.delivery_state);
const delivered = store.setNotificationDelivery(second.id, 'FAILED', 'mailrcpt_test');
ok('delivery state is independent from acknowledgment',
  delivered.lifecycle_state === 'ACKNOWLEDGED' && delivered.delivery_state === 'FAILED');
const unknownDelivery = store.setNotificationDelivery(second.id, 'DELIVERY_UNKNOWN', 'mailrcpt_unknown');
ok('DELIVERY_UNKNOWN remains distinct from ordinary delivery failure',
  unknownDelivery.delivery_state === 'DELIVERY_UNKNOWN'
  && unknownDelivery.lifecycle_state === 'ACKNOWLEDGED');
const resolvedWithoutReceipt = store.resolveNotification(second.id, 'nope');
ok('resolution requires a verification receipt', resolvedWithoutReceipt === null);
const resolved = store.resolveNotification(second.id, 'mailrcpt_verified');
ok('verified recovery marks RESOLVED', resolved.lifecycle_state === 'RESOLVED');
const recurrence = store.upsertNotificationEvent({ ...base, message: 'recurrence' });
ok('recurrence reopens a resolved event and preserves count',
  recurrence.lifecycle_state === 'OPEN' && Number(recurrence.occurrence_count) === 4);
const suppressed = store.suppressNotification(second.id);
ok('suppression does not imply recovery', suppressed.lifecycle_state === 'SUPPRESSED' && suppressed.enabled === 0);

const otherKey = notificationFingerprint({ source: 'mail-bridge', event: 'mail-failure',
  operation: 'imap', accountRef: 'account_safe', errorCode: 'DNS_FAILURE', targetRef: 'account_safe' });
ok('different normalized error creates a distinct notification key', otherKey !== key);

console.log('');
if (failures) process.exit(1);
console.log('notification-lifecycle-day4.test: PASS');
