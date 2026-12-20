'use strict';

const ppro = require('premierepro');
const contextProvider = require('./src/context-provider');
const { BridgeClient } = require('./src/bridge-client');

const $ = (selector) => document.querySelector(selector);
let client = null;
let currentContext = null;
let heartbeat = null;
let controlTimer = null;
let publishTimer = null;
let lastRefreshSequence = 0;
let disposed = false;

function status(message, error = false) {
  $('#status').textContent = message;
  $('#status').dataset.error = error ? 'true' : 'false';
}

async function publishCurrent() {
  if (!client || disposed) return null;
  const context = await contextProvider.buildContext(ppro, {
    contextId: currentContext && currentContext.context_id,
    instanceId: currentContext && currentContext.application_instance_id,
  });
  await client.publishContext(context);
  currentContext = context;
  const typed = context.typed_context;
  $('#project').textContent = typed.active_project.name || 'UNKNOWN_UNSUPPORTED';
  $('#sequence').textContent = typed.active_sequence && typed.active_sequence.name || 'No active sequence / UNKNOWN_UNSUPPORTED';
  $('#selection').textContent = context.selection_metadata ? `${context.selection_metadata.count} selected clip(s)` : 'UNKNOWN_UNSUPPORTED';
  $('#freshness').textContent = `live · ${context.observed_at}`;
  $('#host-state').textContent = typed.host_api.connected ? 'PREMIERE CONTEXT CONNECTED' : 'PREMIERE HOST UNAVAILABLE';
  $('#host-state').classList.toggle('live', Boolean(typed.host_api.connected));
  status('Connected. Unsupported API members remain null and are listed in the context capability probe.');
  return context;
}

function schedulePublish(delay = 300) {
  if (!client || disposed) return;
  clearTimeout(publishTimer);
  publishTimer = setTimeout(() => publishCurrent().catch((error) => status(`Context publish failed: ${error.message}`, true)), delay);
}

function stopTimers() {
  clearInterval(heartbeat);
  clearInterval(controlTimer);
  clearTimeout(publishTimer);
  heartbeat = null;
  controlTimer = null;
  publishTimer = null;
}

async function connect(event) {
  event.preventDefault();
  const bridgeUrl = $('#bridge-url').value.trim();
  const token = $('#bridge-token').value;
  try {
    client = new BridgeClient({ bridge_url: bridgeUrl, token });
    $('#bridge-token').value = '';
    $('#refresh').disabled = false;
    $('#share').disabled = false;
    $('#disconnect').disabled = false;
    await publishCurrent();
    heartbeat = setInterval(() => schedulePublish(20), 10000);
    controlTimer = setInterval(async () => {
      if (!client || disposed) return;
      try {
        const control = await client.control();
        if (control.refresh_sequence > lastRefreshSequence) {
          lastRefreshSequence = control.refresh_sequence;
          await publishCurrent();
        }
      } catch (error) {
        status(`Bridge heartbeat unavailable: ${error.message}`, true);
      }
    }, 2000);
  } catch (error) {
    client = null;
    stopTimers();
    $('#refresh').disabled = true;
    $('#share').disabled = true;
    $('#disconnect').disabled = true;
    $('#host-state').textContent = 'DISCONNECTED';
    $('#host-state').classList.remove('live');
    status(`Connect failed: ${error.message}`, true);
  }
}

function requestShare() {
  if (!client || !currentContext) return;
  $('#confirm-panel').hidden = false;
  $('#share').disabled = true;
  status('Awaiting explicit confirmation. Nothing has been shared yet.');
}

async function confirmShare() {
  $('#confirm-panel').hidden = true;
  $('#share').disabled = false;
  try {
    const context = await publishCurrent();
    const payload = contextProvider.buildTimelineSharePayload(context, { confirmed: true });
    const result = await client.shareTimeline(payload);
    status(`Timeline context shared explicitly (${result.share_id}). No media bytes were sent.`);
  } catch (error) {
    status(`Timeline context was not shared: ${error.message}`, true);
  }
}

async function disconnect() {
  const old = client;
  client = null;
  stopTimers();
  $('#refresh').disabled = true;
  $('#share').disabled = true;
  $('#disconnect').disabled = true;
  $('#confirm-panel').hidden = true;
  $('#host-state').textContent = 'DISCONNECTED';
  $('#host-state').classList.remove('live');
  $('#freshness').textContent = 'disconnected';
  try { if (old) await old.disconnect(); } catch { /* already disconnected */ }
  status('Disconnected. No further Premiere context is published.');
}

$('#connect-form').addEventListener('submit', connect);
$('#refresh').addEventListener('click', () => schedulePublish(20));
$('#share').addEventListener('click', requestShare);
$('#confirm-share').addEventListener('click', confirmShare);
$('#cancel-share').addEventListener('click', () => {
  $('#confirm-panel').hidden = true;
  $('#share').disabled = false;
  status('Timeline sharing cancelled. Nothing was transmitted.');
});
$('#disconnect').addEventListener('click', disconnect);

void disposed;
