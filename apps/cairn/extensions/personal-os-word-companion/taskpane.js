/* global Office, PersonalOSWordContext, PersonalOSWordBridge */
(function runWordBridge() {
  'use strict';

  const $ = (selector) => document.querySelector(selector);
  let client = null;
  let currentContext = null;
  let heartbeat = null;
  let controlTimer = null;
  let publishTimer = null;
  let lastRefreshSequence = 0;
  let disposed = false;
  let eventAttached = false;

  function status(message, error = false) {
    $('#status').textContent = message;
    $('#status').dataset.error = error ? 'true' : 'false';
  }

  async function publishCurrent() {
    if (!client || disposed) return null;
    const context = await PersonalOSWordContext.buildContext(Office.context.document ? Word : window.Word, {
      contextId: currentContext && currentContext.context_id,
      instanceId: currentContext && currentContext.application_instance_id,
    });
    await client.publishContext(context);
    currentContext = context;
    $('#document').textContent = context.typed_context.document_name;
    $('#selection').textContent = `${context.selection_metadata.length} characters · sha256 ${context.selection_metadata.content_sha256 ? context.selection_metadata.content_sha256.slice(0, 10) + '…' : 'not available'}`;
    $('#freshness').textContent = `live · ${context.observed_at}`;
    $('#host-state').textContent = 'WORD METADATA CONNECTED';
    $('#host-state').classList.add('live');
    status('Connected. Selection text was hashed locally and discarded; it was not transmitted.');
    return context;
  }

  function schedulePublish(delay = 650) {
    if (!client || disposed) return;
    clearTimeout(publishTimer);
    publishTimer = setTimeout(() => {
      publishCurrent().catch((error) => status(`Word context publish failed: ${error.message}`, true));
    }, delay);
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
      client = new PersonalOSWordBridge.BridgeClient({ bridge_url: bridgeUrl, token });
      $('#bridge-token').value = '';
      currentContext = null;
      lastRefreshSequence = 0;
      $('#refresh').disabled = false;
      $('#share').disabled = false;
      $('#disconnect').disabled = false;
      if (!eventAttached && Office.EventType && Office.EventType.DocumentSelectionChanged) {
        try {
          Office.context.document.addHandlerAsync(Office.EventType.DocumentSelectionChanged, () => schedulePublish());
          eventAttached = true;
        } catch { /* manual refresh remains available */ }
      }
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

  async function shareSelection() {
    if (!client) return;
    try {
      const text = await Word.run(async (context) => {
        const selection = context.document.getSelection();
        selection.load('text');
        await context.sync();
        return String(selection.text || '');
      });
      if (!text.length) {
        status('Select text in the Word document first.', true);
        return;
      }
      const confirmed = window.confirm(`Share ${text.length} selected characters with the local Personal OS Companion?\n\nOnly this selection is transmitted. The full document and files are never uploaded.`);
      if (!confirmed) {
        status('Selection sharing cancelled. No text was transmitted.');
        return;
      }
      const context = await publishCurrent();
      const result = await client.shareSelection(PersonalOSWordContext.selectionSharePayload(context, text, { confirmed: true }));
      status(`Selection shared explicitly (${result.share_id}).`);
    } catch (error) {
      status(`Selection was not shared: ${error.message}`, true);
    }
  }

  async function disconnect() {
    const old = client;
    client = null;
    stopTimers();
    $('#refresh').disabled = true;
    $('#share').disabled = true;
    $('#disconnect').disabled = true;
    $('#host-state').textContent = 'DISCONNECTED';
    $('#host-state').classList.remove('live');
    $('#freshness').textContent = 'disconnected';
    try { if (old) await old.disconnect(); } catch { /* already disconnected */ }
    status('Disconnected. No further Word context is published.');
  }

  Office.onReady((info) => {
    if (!info || info.host !== Office.HostType.Word) {
      $('#host-state').textContent = 'WORD HOST REQUIRED';
      status('This bridge package only runs inside Microsoft Word.', true);
      return;
    }
    $('#host-state').textContent = 'WORD HOST READY · DISCONNECTED';
    $('#connect-form').addEventListener('submit', connect);
    $('#refresh').addEventListener('click', () => schedulePublish(20));
    $('#share').addEventListener('click', shareSelection);
    $('#disconnect').addEventListener('click', disconnect);
  });
}());
