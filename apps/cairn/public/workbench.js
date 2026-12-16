import { ApiClient } from '/data/api-client.js';
import { createRepositories } from '/data/create-repositories.js';
import { ModuleHost } from '/platform/module-host.js';
import { WorkspaceRouter } from '/platform/router.js';
import { WorkspaceContextStore } from '/platform/workspace-store.js';
import { WorkbenchShell } from '/shell/workbench-shell.js';
import { mount as mountWorkspaceHub } from '/modules/workspace-hub/index.js';
import { researchTaskAdapter } from '/modules/research-hub/research-task-adapter.js';
import { learningTaskAdapter } from '/modules/learning-hub/learning-task-adapter.js';

const root = document.getElementById('workbench-root');
const store = new WorkspaceContextStore();
const router = new WorkspaceRouter({ win: window, store });
const api = new ApiClient();
const repositories = createRepositories(api);
const shell = new WorkbenchShell({
  root,
  router,
  store,
  document,
});
const shellHandle = shell.mount();
const host = new ModuleHost({
  container: shellHandle.content,
  document,
  onError: (error) => report(error),
});
let disposed = false;

function report(error) {
  if (!shellHandle?.content) return;
  let notice = shellHandle.content.querySelector('.wb-fatal-notice');
  if (!notice) {
    notice = document.createElement('div');
    notice.className = 'wb-message wb-message--error wb-fatal-notice';
    notice.setAttribute('role', 'alert');
    shellHandle.content.prepend(notice);
  }
  notice.textContent = error?.message || String(error || 'Workbench module failed');
}

async function boot() {
  router.start();
  await host.mount('workspace-hub', { mount: mountWorkspaceHub }, {
    router,
    store,
    api,
    repositories,
    ModuleHost,
    taskAdapters: [researchTaskAdapter, learningTaskAdapter],
    reportError: report,
  });
}

const shutdown = async () => {
  if (disposed) return;
  disposed = true;
  window.removeEventListener('beforeunload', shutdown);
  await host.dispose();
  shellHandle.unmount();
  router.dispose();
};
window.addEventListener('beforeunload', shutdown, { once: true });

boot().catch(report);

globalThis.__personalOSWorkbench = Object.freeze({
  router,
  store,
  host,
  repositories,
  shutdown,
});
