// Cairn ↔ University OS Research bridge.
//
// Cairn owns source discovery and the UI. University OS remains the only
// writer for Research Projects, Literature Notes, Questions, Protocols,
// Datasets, Runs and Memo records.

import { readFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { spawn } from 'node:child_process';
import { fetchAll as discoverArxiv, searchMetadata } from '../connectors/arxiv.mjs';
import { publishHandbookPdf } from '../learning-pdf.mjs';
import { resolveLearningExportDir } from '../learning-exports.mjs';
import {
  createExperimentJobs, listExperimentJobs, requestCancelExperimentJob, resolveResearchWritebackDir, retryExperimentJob,
} from '../research-experiments.mjs';
import { emitTriggerEvent, triggerFingerprint } from '../collab-triggers.mjs';

export const RESEARCH_BRIDGE_SCHEMA = 'uos.research.bridge.v1';
export const RESEARCH_TIMEOUT_MS = 30000;
const RESEARCH_MAX_OUTPUT_BYTES = 4 * 1024 * 1024;

export const RESEARCH_ACTIONS = new Set([
  'research_home',
  'get_research_project',
  'create_research_project',
  'create_research_topic',
  'research_literature_inbox',
  'update_research_project',
  'record_research_literature_candidates',
  'add_research_literature',
  'record_research_notes',
  'update_research_literature_reading',
  'create_research_claim',
  'create_research_question',
  'update_research_question',
  'create_research_gap',
  'update_research_gap',
  'create_research_hypothesis',
  'update_research_hypothesis',
  'create_research_idea',
  'update_research_idea',
  'record_research_decision',
  'create_research_dataset',
  'update_research_dataset',
  'create_research_protocol',
  'update_research_protocol',
  'record_research_run',
  'prepare_research_run_plan',
  'generate_research_memo',
  'get_research_memo',
  'record_research_publication',
  'list_research_events',
]);

function runtimeConfig(dataDir) {
  let config = {};
  try {
    config = JSON.parse(readFileSync(join(dataDir, 'capabilities', '_uos.json'), 'utf8'));
  } catch { /* env-only configuration is valid */ }
  const python = process.env.UOS_PYTHON || config.python || '';
  const runPy = process.env.UOS_RUN_PY || config.run_py || '';
  const resolvedData = process.env.UOS_DATA_DIR || config.data_dir || '';
  const missing = [];
  if (!python) missing.push('python');
  if (!runPy) missing.push('run.py');
  if (!resolvedData) missing.push('data_dir');
  return {
    python,
    runPy,
    dataDir: resolvedData,
    flags: Array.isArray(config.flags) ? config.flags.map(String) : ['-X', 'utf8'],
    missing,
  };
}

export async function runResearchAction(action, payload = {}, opts = {}) {
  const name = String(action || '').trim();
  if (!RESEARCH_ACTIONS.has(name)) {
    return { ok: false, code: 'VALIDATION_ERROR', error: '不支持的 Research 操作' };
  }
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return { ok: false, code: 'VALIDATION_ERROR', error: 'Research 参数必须是对象' };
  }
  const runtime = opts.runtime || runtimeConfig(opts.dataDir);
  if (runtime.missing.length) {
    return {
      ok: false,
      code: 'UNAVAILABLE',
      error: 'University OS Research 还没有接好；请先完成 Cairn 集成配置。',
    };
  }
  const spawnImpl = opts.spawnImpl || spawn;
  const timeoutMs = Number(opts.timeoutMs || RESEARCH_TIMEOUT_MS);
  const argv = [
    ...runtime.flags,
    runtime.runPy,
    '--data-dir', runtime.dataDir,
    'research', 'api', '--stdin',
  ];
  const result = await new Promise((resolve) => {
    let child;
    try {
      child = spawnImpl(runtime.python, argv, {
        shell: false,
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'pipe'],
      });
    } catch (error) {
      resolve({ spawnError: String((error && error.message) || error) });
      return;
    }
    let stdout = '';
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    const timer = setTimeout(() => {
      try { child.kill(); } catch { /* exited */ }
      finish({ timeout: true });
    }, timeoutMs);
    child.stdout?.on('data', (chunk) => {
      stdout += String(chunk);
      if (stdout.length > RESEARCH_MAX_OUTPUT_BYTES) {
        try { child.kill(); } catch { /* exited */ }
        finish({ tooBig: true });
      }
    });
    child.stderr?.on('data', () => {
      // Diagnostics stay local; the bridge never returns raw stderr.
    });
    child.on('error', (error) => {
      clearTimeout(timer);
      finish({ spawnError: String((error && error.message) || error) });
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      finish({ code, stdout });
    });
    child.stdin?.on('error', (error) => {
      clearTimeout(timer);
      finish({ spawnError: String((error && error.message) || error) });
    });
    try {
      child.stdin.write(JSON.stringify({ action: name, payload }));
      child.stdin.end();
    } catch (error) {
      clearTimeout(timer);
      finish({ spawnError: String((error && error.message) || error) });
    }
  });
  if (result.timeout) {
    return { ok: false, code: 'TIMEOUT', error: 'University OS Research 响应超时。' };
  }
  if (result.tooBig) {
    return { ok: false, code: 'TOO_LARGE', error: 'University OS Research 返回值过大，已拒绝。' };
  }
  if (result.spawnError) {
    return { ok: false, code: 'UNAVAILABLE', error: 'University OS Research 暂时无法启动。' };
  }
  let envelope;
  try {
    envelope = JSON.parse(String(result.stdout || '').trim());
  } catch {
    return { ok: false, code: 'INVALID_RESPONSE', error: 'University OS Research 返回了无法解析的结果。' };
  }
  if (envelope?.schema !== RESEARCH_BRIDGE_SCHEMA || envelope?.action !== name) {
    return { ok: false, code: 'INVALID_RESPONSE', error: 'University OS Research 返回结构不符合契约。' };
  }
  if (envelope.ok !== true) {
    return {
      ok: false,
      code: String(envelope.code || 'RESEARCH_ERROR'),
      error: String(envelope.error || 'University OS Research 拒绝了这次操作。'),
    };
  }
  if (result.code !== 0) {
    return { ok: false, code: 'UNAVAILABLE', error: 'University OS Research 执行失败。' };
  }
  return { ok: true, data: envelope.data };
}

function statusFor(code) {
  if (code === 'VALIDATION_ERROR') return 400;
  if (code === 'NOT_FOUND') return 404;
  if (code === 'CONFLICT') return 409;
  if (code === 'PERSISTENCE_ERROR' || code === 'INTERNAL_ERROR') return 500;
  if (code === 'INVALID_RESPONSE' || code === 'TOO_LARGE') return 502;
  if (code === 'UNAVAILABLE') return 503;
  if (code === 'TIMEOUT') return 504;
  return 400;
}

function pathId(pathname, prefix, suffix = '') {
  if (!pathname.startsWith(prefix)) return '';
  let value = pathname.slice(prefix.length);
  if (suffix) {
    if (!value.endsWith(suffix)) return '';
    value = value.slice(0, -suffix.length);
  }
  if (!value || value.includes('/')) return '';
  try { return decodeURIComponent(value); } catch { return ''; }
}

function normalizeDiscovery(result) {
  return (result.items || []).map((item) => {
    const url = item.url || '';
    const arxiv = String(item.external_id || url).match(/(\d{4}\.\d{4,5})(v\d+)?/);
    const title = String(item.title || '').replace(/^📄\s*/, '');
    return {
      title,
      url,
      arxiv_id: arxiv ? arxiv[1] : '',
      arxiv_version: arxiv?.[2] || '',
      source: item.from || result.raw?.path || 'arXiv',
      notes: item.notes || '',
      abstract: String(item.notes || '').match(/(?:摘要：)(.*?)(?:\n来源：|$)/s)?.[1]?.trim() || '',
    };
  });
}

export function createResearchRoutes({ dataDir = '', sendJson, readBody = async () => ({}) } = {}) {
  async function execute(res, action, payload = {}, options = {}) {
    const result = await runResearchAction(action, payload, { dataDir, ...options });
    if (!result.ok) {
      return sendJson(res, statusFor(result.code), {
        ok: false,
        code: result.code || 'RESEARCH_ERROR',
        error: result.error || 'Research 操作失败',
      });
    }
    return sendJson(res, 200, { ok: true, data: result.data });
  }

  async function handleResearch(req, res, url) {
    const pathname = url.pathname;
    const method = req.method;
    if (pathname === '/api/research/health' && method === 'GET') {
      const runtime = runtimeConfig(dataDir);
      return sendJson(res, 200, {
        ok: true,
        configured: runtime.missing.length === 0,
        missing: runtime.missing,
      });
    }
    if (pathname === '/api/research/home' && method === 'GET') {
      return execute(res, 'research_home');
    }
    if (pathname === '/api/research/topics' && method === 'GET') {
      const result = await runResearchAction('research_home', {}, { dataDir });
      if (!result.ok) {
        return sendJson(res, statusFor(result.code), {
          ok: false,
          code: result.code || 'RESEARCH_ERROR',
          error: result.error || 'Research 操作失败',
        });
      }
      return sendJson(res, 200, {
        ok: true,
        data: {
          topics: (result.data && result.data.projects) || [],
          counts: (result.data && result.data.counts) || {},
          active_project_id: (result.data && result.data.active_project_id) || null,
        },
      });
    }
    if (pathname === '/api/research/topics' && method === 'POST') {
      const body = await readBody(req);
      const result = await runResearchAction('create_research_topic', body, { dataDir });
      if (!result.ok) {
        return sendJson(res, statusFor(result.code), {
          ok: false,
          code: result.code || 'RESEARCH_ERROR',
          error: result.error || 'Research 操作失败',
        });
      }
      try {
        const project = (result.data && result.data.project) || {};
        emitTriggerEvent({
          dataDir,
          event: {
            name: 'research_topic_created',
            task_type: 'research',
            source: 'trigger:research-topic',
            objective: `新建研究课题《${project.title || ''}》：${String(body.research_question || '请生成文献调研与分阶段计划建议').slice(0, 300)}`,
            payload: { project_id: project.id, tags: project.tags || [] },
            anchor: project.id || '',
          },
        });
      } catch { /* trigger emission must never fail the research write */ }
      return sendJson(res, 200, { ok: true, data: result.data });
    }
    if (pathname === '/api/research/projects' && method === 'POST') {
      return execute(res, 'create_research_project', await readBody(req));
    }
    if (pathname === '/api/research/literature/discover' && method === 'POST') {
      const body = await readBody(req);
      const attempts = [];
      const modes = body.source ? [body.source] : ['arxiv', 'openalex'];
      for (const mode of modes) {
        try {
          const result = mode === 'arxiv'
            ? await searchMetadata({
                query: body.query || 'agent memory',
                categories: body.categories || 'cs.CL cs.AI',
                max_results: Math.max(1, Math.min(20, Number(body.max_results || 8))),
                sort: body.sort || 'relevance',
              })
            : await discoverArxiv({
                keywords: body.query || 'agent memory',
                categories: body.categories || 'cs.CL cs.AI',
                lookback_days: body.lookback_days || 365,
                max_results: Math.max(1, Math.min(20, Number(body.max_results || 8))),
                source: mode,
              });
          const candidates = normalizeDiscovery(result);
          if (!candidates.length) {
            attempts.push({ source: mode, error: 'no matching records' });
            continue;
          }
          const projectId = String(body.project_id || '');
          let recordedCandidates = [];
          if (projectId) {
            const saved = await runResearchAction('record_research_literature_candidates', {
              project_id: projectId,
              candidates,
              source_trace: { ...(result.raw || {}), attempts },
            }, { dataDir });
            if (!saved.ok) return sendJson(res, statusFor(saved.code), saved);
            recordedCandidates = saved.data || [];
          }
          return sendJson(res, 200, {
            ok: true,
            data: {
              candidates: recordedCandidates.length ? recordedCandidates : candidates,
              recorded: Boolean(recordedCandidates.length),
              source_trace: { ...(result.raw || {}), attempts },
            },
          });
        } catch (error) {
          attempts.push({ source: mode, error: String(error?.message || error) });
        }
      }
      return sendJson(res, 502, {
        ok: false,
        code: 'SOURCE_UNAVAILABLE',
        error: '公开学术来源暂时不可用，未生成或导入任何论文记录。',
        attempts,
      });
    }
    if (pathname === '/api/research/literature' && method === 'POST') {
      const body = await readBody(req);
      const result = await runResearchAction('add_research_literature', body, { dataDir });
      if (!result.ok) {
        return sendJson(res, statusFor(result.code), {
          ok: false,
          code: result.code || 'RESEARCH_ERROR',
          error: result.error || 'Research 操作失败',
        });
      }
      try {
        const row = result.data || {};
        emitTriggerEvent({
          dataDir,
          event: {
            name: 'literature_imported',
            task_type: 'research',
            source: 'trigger:literature',
            objective: `导入新文献《${row.title || ''}》，请在所属课题中整理阅读要点并给出下一步建议。`,
            payload: {
              project_id: row.project_id, literature_id: row.id, title: row.title || '',
              trigger_fingerprint: triggerFingerprint({
                title: row.title || '', authors: row.authors || [],
                publication_date: row.publication_date || '', year: row.year || 0,
                venue: row.venue || '', publication_status: row.publication_status || '',
                status_evidence_url: row.status_evidence_url || '',
                doi: row.doi || '', arxiv_id: row.arxiv_id || '',
                arxiv_version: row.arxiv_version || '', url: row.url || '',
                cairn_ref: row.cairn_ref || '', pdf_ref: row.pdf_ref || '',
                source_state: row.source_state || '', abstract: row.abstract || '',
                license_or_access: row.license_or_access || '',
                extraction_limitations: row.extraction_limitations || [],
              }),
            },
            anchor: `${row.project_id || ''}:${row.id || ''}`,
            fingerprint: triggerFingerprint({
              title: row.title || '', authors: row.authors || [],
              publication_date: row.publication_date || '', year: row.year || 0,
              venue: row.venue || '', publication_status: row.publication_status || '',
              status_evidence_url: row.status_evidence_url || '',
              doi: row.doi || '', arxiv_id: row.arxiv_id || '',
              arxiv_version: row.arxiv_version || '', url: row.url || '',
              cairn_ref: row.cairn_ref || '', pdf_ref: row.pdf_ref || '',
              source_state: row.source_state || '', abstract: row.abstract || '',
              license_or_access: row.license_or_access || '',
              extraction_limitations: row.extraction_limitations || [],
            }),
          },
        });
      } catch { /* trigger emission must never fail the research write */ }
      return sendJson(res, 200, { ok: true, data: result.data });
    }
    const notesId = pathId(pathname, '/api/research/literature/', '/notes');
    if (notesId && method === 'POST') {
      return execute(res, 'record_research_notes', {
        ...(await readBody(req)),
        literature_id: notesId,
      });
    }
    const readingId = pathId(pathname, '/api/research/literature/', '/reading');
    if (readingId && method === 'PATCH') {
      return execute(res, 'update_research_literature_reading', {
        literature_id: readingId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/claims' && method === 'POST') {
      return execute(res, 'create_research_claim', await readBody(req));
    }
    if (pathname === '/api/research/questions' && method === 'POST') {
      return execute(res, 'create_research_question', await readBody(req));
    }
    const questionId = pathId(pathname, '/api/research/questions/');
    if (questionId && method === 'PATCH') {
      return execute(res, 'update_research_question', {
        question_id: questionId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/gaps' && method === 'POST') {
      return execute(res, 'create_research_gap', await readBody(req));
    }
    const gapId = pathId(pathname, '/api/research/gaps/');
    if (gapId && method === 'PATCH') {
      return execute(res, 'update_research_gap', {
        gap_id: gapId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/hypotheses' && method === 'POST') {
      return execute(res, 'create_research_hypothesis', await readBody(req));
    }
    const hypothesisId = pathId(pathname, '/api/research/hypotheses/');
    if (hypothesisId && method === 'PATCH') {
      return execute(res, 'update_research_hypothesis', {
        hypothesis_id: hypothesisId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/ideas' && method === 'POST') {
      return execute(res, 'create_research_idea', await readBody(req));
    }
    const ideaId = pathId(pathname, '/api/research/ideas/');
    if (ideaId && method === 'PATCH') {
      return execute(res, 'update_research_idea', {
        idea_id: ideaId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/decisions' && method === 'POST') {
      return execute(res, 'record_research_decision', await readBody(req));
    }
    if (pathname === '/api/research/datasets' && method === 'POST') {
      return execute(res, 'create_research_dataset', await readBody(req));
    }
    const datasetId = pathId(pathname, '/api/research/datasets/');
    if (datasetId && method === 'PATCH') {
      return execute(res, 'update_research_dataset', {
        dataset_id: datasetId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/protocols' && method === 'POST') {
      return execute(res, 'create_research_protocol', await readBody(req));
    }
    const protocolId = pathId(pathname, '/api/research/protocols/');
    if (protocolId && method === 'PATCH') {
      return execute(res, 'update_research_protocol', {
        protocol_id: protocolId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/research/runs/prepare' && method === 'POST') {
      return execute(res, 'prepare_research_run_plan', await readBody(req));
    }
    if (pathname === '/api/research/runs' && method === 'POST') {
      return execute(res, 'record_research_run', await readBody(req));
    }
    if (pathname === '/api/research/experiments' && method === 'GET') {
      const projectId = String(url.searchParams.get('project_id') || '');
      return sendJson(res, 200, {
        ok: true,
        data: { jobs: listExperimentJobs(resolveResearchWritebackDir(dataDir), projectId) },
      });
    }
    if (pathname === '/api/research/experiments/parallel' && method === 'POST') {
      const body = await readBody(req);
      try {
        const jobs = createExperimentJobs(resolveResearchWritebackDir(dataDir), body);
        return sendJson(res, 200, { ok: true, data: { jobs } });
      } catch (error) {
        return sendJson(res, 400, { ok: false, error: String((error && error.message) || error) });
      }
    }
    const cancelJobId = pathId(pathname, '/api/research/experiments/', '/cancel');
    if (cancelJobId && method === 'POST') {
      const job = requestCancelExperimentJob(resolveResearchWritebackDir(dataDir), cancelJobId);
      if (!job) return sendJson(res, 404, { ok: false, error: 'experiment job not found' });
      return sendJson(res, 200, { ok: true, data: { job } });
    }
    const retryJobId = pathId(pathname, '/api/research/experiments/', '/retry');
    if (retryJobId && method === 'POST') {
      try {
        const job = retryExperimentJob(resolveResearchWritebackDir(dataDir), retryJobId);
        if (!job) return sendJson(res, 404, { ok: false, error: 'experiment job not found' });
        return sendJson(res, 200, { ok: true, data: { job } });
      } catch (error) {
        return sendJson(res, 409, { ok: false, error: String((error && error.message) || error) });
      }
    }
    if (pathname === '/api/research/memos' && method === 'POST') {
      return execute(res, 'generate_research_memo', await readBody(req));
    }
    const publishMemoId = pathId(pathname, '/api/research/memos/', '/publish');
    if (publishMemoId && method === 'POST') {
      const loaded = await runResearchAction('get_research_memo', {
        memo_id: publishMemoId,
      }, { dataDir });
      if (!loaded.ok) return execute(res, 'get_research_memo', { memo_id: publishMemoId });
      const memo = loaded.data;
      const exportRoot = resolveLearningExportDir(dataDir);
      const published = await publishHandbookPdf({
        handbook: {
          id: memo.id,
          title: memo.title,
          version: memo.version,
          markdown: memo.markdown,
          metadata: { memo_type: memo.memo_type },
        },
        project: { title: 'Research Workspace' },
        projectKey: 'Research',
        exportRoot,
        documentLabel: 'Research Memo',
        publisherLabel: '由 Personal OS Research Workspace · Markdown / KaTeX 管线发布',
      });
      const recorded = await execute(res, 'record_research_publication', {
        memo_id: memo.id,
        file_name: basename(published.path),
        file_sha256: published.sha256,
        size_bytes: published.size_bytes,
        published_at: new Date().toISOString(),
      });
      return recorded;
    }
    if (pathname === '/api/research/events' && method === 'GET') {
      return execute(res, 'list_research_events', {
        project_id: String(url.searchParams.get('project_id') || ''),
        limit: Number(url.searchParams.get('limit') || 50),
      });
    }
    const projectId = pathId(pathname, '/api/research/projects/');
    if (projectId && method === 'GET') {
      return execute(res, 'get_research_project', { project_id: projectId });
    }
    if (projectId && method === 'PATCH') {
      return execute(res, 'update_research_project', {
        project_id: projectId,
        patch: await readBody(req),
      });
    }
    return sendJson(res, 404, { ok: false, code: 'NOT_FOUND', error: 'Research route not found' });
  }

  return { handleResearch };
}
