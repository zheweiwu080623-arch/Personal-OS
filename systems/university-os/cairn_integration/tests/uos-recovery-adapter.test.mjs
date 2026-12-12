// Security/contract checks for the single UOS recovery capability.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  buildRecoveryArgv,
  meta,
} from '../uos.workflow.recover.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
let failures = 0;
const ok = (label, cond, detail = '') => {
  if (cond) console.log('  PASS ' + label);
  else { failures += 1; console.log('  FAIL ' + label + (detail ? ' -- ' + detail : '')); }
};

console.log('uos-recovery-adapter.test.mjs');
const argv = buildRecoveryArgv(
  { workflow_ref: 'world_observation_loop', reason: 'reviewed circuit open' },
  { python: 'python.exe', run_py: 'run.py', data_dir: 'data', flags: ['-X', 'utf8'] },
);
ok('capability is a write action requiring the fixed shell permission',
  meta.id === 'uos.workflow.recover' && meta.kind === 'write'
  && meta.permissions.includes('exec:shell'));
ok('argv uses the fixed world-observation workflow only',
  argv.join('|').includes('workflow|recover|world_observation_loop'));
ok('argv keeps interpreter, run.py and filters as separate elements',
  argv[0] === 'python.exe' && argv.includes('run.py')
  && argv[argv.indexOf('--reason') + 1] === 'reviewed circuit open');
let rejected = false;
try {
  buildRecoveryArgv({ workflow_ref: 'delete-everything' },
    { python: 'python.exe', run_py: 'run.py' });
} catch { rejected = true; }
ok('arbitrary workflow names are rejected before spawn', rejected);
const src = readFileSync(join(ROOT, 'uos.workflow.recover.mjs'), 'utf8');
ok('adapter never enables a shell', !/shell\s*:\s*true/.test(src));
ok('adapter accepts no path, command or tool input', !/input\.(path|command|tool)/.test(src));
ok('adapter requests detached execution so the UI can poll runtime status',
  src.includes('detached: true') && src.includes('child.unref()'));

console.log('');
if (failures) process.exit(1);
console.log('uos-recovery-adapter.test: PASS');
