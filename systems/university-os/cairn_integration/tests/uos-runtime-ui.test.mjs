// Pure UI checks for the Day 3 workflow-runtime projection.
import { renderHealth, RENDERERS } from '../modules/university-os/view.js';

let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log('  PASS ' + label);
  else { failures += 1; console.log('  FAIL ' + label + (detail ? ' -- ' + detail : '')); }
};

console.log('uos-runtime-ui.test.mjs');
ok('health renderer is registered', typeof RENDERERS.health === 'function');
const html = renderHealth({
  data: {
    sources: [], pending_permissions: [], recent_sessions: [],
    failed_sessions: [], open_sessions: [], unresolved_conflicts: [],
    workflow_runtime: {
      schema: 'uos.workflow_runtime.v1',
      workflow_ref: 'world_observation_loop',
      status: 'CIRCUIT_OPEN', circuit_state: 'OPEN', consecutive_failures: 3,
      last_failure_code: 'TRANSIENT', retryable: true,
      process_termination: 'exited_verified',
      failure_summary: '世界观察任务连续失败 3 次，自动重试已暂停。',
      manual_recovery_available: true,
      last_receipt: { receipt_ref: 'wfrcpt_test', status: 'FAILED',
        termination_state: 'exited_verified' },
    },
  },
});
ok('runtime card renders circuit open', html.includes('data-workflow-runtime="CIRCUIT_OPEN"'));
ok('runtime card explains the pause', html.includes('自动重试已暂停'));
ok('runtime card exposes receipt', html.includes('wfrcpt_test'));
ok('manual recovery button appears only when available',
  html.includes('data-uos-runtime-recover') && html.includes('手动恢复世界观察'));
const safe = renderHealth({
  data: {
    sources: [], pending_permissions: [], recent_sessions: [],
    failed_sessions: [], open_sessions: [], unresolved_conflicts: [],
    workflow_runtime: {
      status: 'RUNNING', circuit_state: 'CLOSED', consecutive_failures: 0,
      active: { session_ref: 'sess_1', attempt_ref: 'attempt_1', pid: 123 },
      failure_summary: 'C:\\Users\\person\\secret.txt',
      manual_recovery_available: false,
    },
  },
});
ok('active runtime does not expose manual recovery action',
  safe.includes('data-workflow-runtime="RUNNING"') && !safe.includes('data-uos-runtime-recover'));
ok('renderer cannot erase the runtime card when other health data is empty',
  safe.includes('世界观察运行控制'));
ok('runtime error display redacts an absolute personal path',
  !safe.includes('C:\\Users\\person\\secret.txt') && safe.includes('&lt;本机路径&gt;'));

console.log('');
if (failures) process.exit(1);
console.log('uos-runtime-ui.test: PASS');
