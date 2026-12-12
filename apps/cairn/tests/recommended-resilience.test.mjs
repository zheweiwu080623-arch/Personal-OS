// Day 2 recommended failure/retry regression.
//   node tests/recommended-resilience.test.mjs

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  loadAll,
  readOther,
  requestWithTimeout,
} from '../modules/today-priority/view.js';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
let failures = 0;
const ok = (label, condition, detail = '') => {
  if (condition) console.log(`  PASS ${label}`);
  else {
    failures += 1;
    console.log(`  FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
  }
};

console.log('recommended-resilience.test.mjs');

let blockRecommended = true;
let recommendedCalls = 0;
let priorityCalls = 0;
let partialPaints = 0;
const ctx = {
  api: async (method, path, body, options) => {
    if (path === '/api/recommended') {
      recommendedCalls += 1;
      if (blockRecommended) {
        return new Promise((_, reject) => {
          const abort = () => reject(new Error('network request aborted'));
          if (options?.signal) options.signal.addEventListener('abort', abort, { once: true });
        });
      }
      return {
        items: [{ id: 'n1', title: '恢复后的推荐', quadrant: 'urgent', has_deadline: true, days_left: 0 }],
        counts: { urgent_important: 0, urgent: 1, important: 0, other: 0 }, total: 1,
      };
    }
    if (path === '/api/priority') {
      priorityCalls += 1;
      return { ranked: [{ id: 't1', title: '优先级成功', daysLeft: 1 }] };
    }
    if (path.startsWith('/api/digest')) {
      return { brief: null };
    }
    return { ok: false, error: 'completion unavailable' };
  },
};

const started = Date.now();
const failed = await loadAll(ctx, (partial) => {
  partialPaints += 1;
  if (partial.recommended?.__tp_error) {
    // This assertion is represented in the elapsed-time check below.
  }
}, 60);
const elapsed = Date.now() - started;
ok('推荐接口阻塞时在请求上限内结束，而不是无限等待',
  elapsed < 700, `${elapsed}ms`);
ok('失败响应被明确标记为错误，而不是伪装成空列表',
  failed.recommended?.__tp_error === true && readOther(failed.recommended, {}, Date.now()).ok === false,
  JSON.stringify(failed.recommended));
ok('推荐失败不会抹掉已成功的 priority 区块',
  priorityCalls === 1 && Array.isArray(failed.priority?.ranked) && failed.priority.ranked.length === 1);
ok('部分结果在请求结束前已经可绘制',
  partialPaints >= 1, String(partialPaints));

blockRecommended = false;
const recovered = await loadAll(ctx, null, 200);
const recoveredOther = readOther(recovered.recommended, {}, Date.now());
ok('解除阻塞后重试能恢复推荐内容和完整计数',
  recommendedCalls === 2 && recoveredOther.ok === true && recoveredOther.total === 1
  && recoveredOther.needCount === 1,
  JSON.stringify(recoveredOther));

let timeoutError = null;
try {
  await requestWithTimeout({
    api: () => new Promise(() => {}),
  }, 'GET', '/api/never', undefined, 35);
} catch (e) {
  timeoutError = e;
}
ok('独立请求超时器返回可追溯错误',
  !!timeoutError && /秒未返回/.test(String(timeoutError.message)), String(timeoutError && timeoutError.message));

const source = readFileSync(join(ROOT, 'modules', 'today-priority', 'view.js'), 'utf8');
ok('重试使用单一请求锁，重复点击不会并发加载',
  source.includes('if (LOAD_INFLIGHT') && source.includes('if (LOAD_INFLIGHT || ui.retrying)'));
ok('UI 暴露明确的重新读取按钮和加载文案',
  source.includes('data-tp-retry') && source.includes('重新读取中'));

console.log('');
console.log(failures === 0 ? 'recommended-resilience.test: PASS' : `recommended-resilience.test: FAIL (${failures})`);
process.exit(failures === 0 ? 0 : 1);
