import { createHash } from 'node:crypto';
import { redactText, redactUrl } from './redaction.mjs';

export const NOTIFICATION_LIFECYCLE = Object.freeze({
  OPEN: 'OPEN', ACKNOWLEDGED: 'ACKNOWLEDGED', RESOLVED: 'RESOLVED', SUPPRESSED: 'SUPPRESSED',
});
export const DELIVERY_STATES = Object.freeze([
  'NOT_REQUIRED', 'QUEUED', 'SENDING', 'SENT', 'FAILED', 'DELIVERY_UNKNOWN',
]);

export function notificationFingerprint({
  source = '', event = '', operation = '', accountRef = '', errorCode = '', targetRef = '',
} = {}) {
  const raw = [source, event, operation, accountRef, errorCode, targetRef]
    .map((v) => String(v || '').trim().toLowerCase()).join('\u001f');
  return 'nf_' + createHash('sha256').update(raw).digest('hex').slice(0, 24);
}

export function failureNotification({
  source = 'connector:email', operation = 'imap', accountRef = '', errorCode = 'UNKNOWN',
  targetRef = '', title = '', summary = '', retryable = false, nextRetryAt = '',
  severity = 'error', deliveryState = 'NOT_REQUIRED', deliveryReceiptRef = '',
} = {}) {
  const at = new Date().toISOString();
  return {
    notification_key: notificationFingerprint({
      source, event: 'mail-failure', operation, accountRef, errorCode, targetRef,
    }),
    title: redactText(title || '通信失败'),
    message: redactText(summary || '通信操作没有完成'),
    trigger_at: at,
    repeat: 'none',
    source,
    external_id: targetRef || null,
    priority: severity === 'error' ? 1 : 0,
    severity,
    retry_state: retryable ? 'SCHEDULED' : 'MANUAL_REQUIRED',
    next_retry_at: nextRetryAt || null,
    lifecycle_state: NOTIFICATION_LIFECYCLE.OPEN,
    delivery_state: deliveryState,
    delivery_receipt_ref: deliveryReceiptRef || null,
    lifecycle_history: '[]',
  };
}

export function safeNotificationForRead(n) {
  if (!n || typeof n !== 'object') return n;
  return { ...n, title: redactText(n.title), message: redactText(n.message),
    url: n.url ? redactUrl(n.url) : n.url };
}

export function handleNotificationAction(store, id, action, body = {}) {
  if (action === 'acknowledge') return store.acknowledgeNotification(id);
  if (action === 'suppress') return store.suppressNotification(id, String(body.reason || 'user policy'));
  if (action === 'resolve') {
    const receipt = String(body.receipt_ref || '');
    if (!receipt) return { error: 'verified recovery receipt_ref is required' };
    const row = store.resolveNotification(id, receipt, String(body.reason || 'verified recovery'));
    return row || { error: 'recovery is not verified', status: 409 };
  }
  return { error: 'unknown notification action', status: 404 };
}
