// Cairn ↔ University OS Learning bridge.
//
// Cairn owns the UI and navigation; University OS remains the only writer for
// Learning Projects, Paths, Study Sessions and Evidence. The frontend never
// supplies executable paths or UOS commands: this route maps a closed endpoint
// set to one fixed `learning api --stdin` invocation.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { publishHandbookPdf } from '../learning-pdf.mjs';
import { ingestLearningMaterial } from '../learning-material-intake.mjs';
import { emitTriggerEvent } from '../collab-triggers.mjs';
import {
  learningExportFolderName,
  openLocalPath,
  resolveLearningExportDir,
} from '../learning-exports.mjs';

export const LEARNING_BRIDGE_SCHEMA = 'uos.learning.bridge.v1';
export const LEARNING_TIMEOUT_MS = 30000;
export const LEARNING_MAX_OUTPUT_BYTES = 2 * 1024 * 1024;

const ACTIONS = new Set([
  'home',
  'winter_snapshot',
  'winter_bootstrap',
  'winter_update_task',
  'winter_reorder_tasks',
  'winter_record_evidence',
  'get_project',
  'get_session',
  'create_project',
  'update_project',
  'add_unit',
  'update_unit',
  'reorder_units',
  'start_session',
  'end_session',
  'save_evidence',
  'compile_learning_request',
  'update_learning_task',
  'execute_learning_task',
  'get_learning_interaction',
  'list_learning_interactions',
  'start_learning_project_build',
  'run_learning_project_build_next',
  'revise_learning_project_build',
  'edit_learning_project_proposal',
  'approve_learning_project_build',
  'get_learning_project_proposal',
  'list_learning_project_proposals',
  'get_learning_handbook',
  'bootstrap_learning_portfolio',
  'learning_portfolio',
  'learning_planning_context',
  'add_course_offering',
  'batch_add_course_offerings',
  'sync_course_resources',
  'update_course_offering',
  'completion_review',
  'associate_learning_project',
  'enrich_learning_content',
  'preview_learning_activity',
  'save_learning_activity',
  'get_learning_activity',
  'list_learning_activities',
  'update_learning_activity',
  'undo_learning_activity_status',
  'mark_unit_workflow',
  'start_learning_assessment',
  'execute_learning_assessment',
  'get_learning_assessment',
  'get_toefl_pack',
  'bootstrap_toefl_pack',
  'update_toefl_profile',
  'set_toefl_skill_baseline',
  'toefl_dashboard',
  'record_external_material',
  'list_external_materials',
  'get_external_material',
  'classify_external_material',
  'reject_external_material',
  'append_tutor_to_handbook',
  'revise_handbook_section',
  'compare_handbooks',
  'list_handbook_versions',
  'recommend_learning_adaptation',
  'decide_learning_adaptation',
  'record_handbook_publication',
  'handbook_publication_status',
]);

export function resolveLearningRuntime({ env = process.env, config = null } = {}) {
  const cfg = config && typeof config === 'object' ? config : {};
  const python = env.UOS_PYTHON || cfg.python || '';
  const runPy = env.UOS_RUN_PY || cfg.run_py || '';
  const dataDir = env.UOS_DATA_DIR || cfg.data_dir || '';
  const missing = [];
  if (!python) missing.push('python');
  if (!runPy) missing.push('run.py');
  if (!dataDir) missing.push('data_dir');
  return {
    python,
    runPy,
    dataDir,
    flags: Array.isArray(cfg.flags) ? cfg.flags.map(String) : ['-X', 'utf8'],
    missing,
  };
}

export function buildLearningArgv(runtime = {}) {
  // UOS expects global options before the subcommand.
  return [
    ...(runtime.flags || ['-X', 'utf8']),
    runtime.runPy,
    '--data-dir', runtime.dataDir,
    'learning', 'api', '--stdin',
  ];
}

export function readLearningRuntime(dataDir) {
  let config = null;
  try {
    if (dataDir) {
      config = JSON.parse(readFileSync(join(dataDir, 'capabilities', '_uos.json'), 'utf8'));
    }
  } catch { /* env-only configuration is still valid */ }
  return resolveLearningRuntime({ env: process.env, config });
}

export async function runLearningAction(action, payload = {}, opts = {}) {
  const name = String(action || '').trim();
  if (!ACTIONS.has(name)) {
    return { ok: false, code: 'VALIDATION_ERROR', error: '不支持的 Learning 操作' };
  }
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return { ok: false, code: 'VALIDATION_ERROR', error: 'Learning 参数必须是对象' };
  }
  const runtime = opts.runtime || readLearningRuntime(opts.dataDir);
  if (runtime.missing && runtime.missing.length) {
    return {
      ok: false,
      code: 'UNAVAILABLE',
      error: 'University OS Learning 还没有接好；请先完成 Cairn 集成安装。',
    };
  }
  const spawnImpl = opts.spawnImpl || spawn;
  const timeoutMs = Number(opts.timeoutMs || LEARNING_TIMEOUT_MS);
  const request = JSON.stringify({ action: name, payload });

  const result = await new Promise((resolve) => {
    let child;
    try {
      child = spawnImpl(runtime.python, buildLearningArgv(runtime), {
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
      try { child.kill(); } catch { /* already exited */ }
      finish({ timeout: true });
    }, timeoutMs);
    child.stdout?.on('data', (chunk) => {
      stdout += String(chunk);
      if (stdout.length > LEARNING_MAX_OUTPUT_BYTES) {
        try { child.kill(); } catch { /* already exited */ }
        finish({ tooBig: true });
      }
    });
    child.stderr?.on('data', () => {
      // stderr is diagnostic only; never return local paths or raw stacks to UI.
    });
    child.stdin?.on('error', (error) => {
      clearTimeout(timer);
      finish({ spawnError: String((error && error.message) || error) });
    });
    child.on('error', (error) => {
      clearTimeout(timer);
      finish({ spawnError: String((error && error.message) || error) });
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      finish({ code, stdout });
    });
    try {
      child.stdin.write(request);
      child.stdin.end();
    } catch (error) {
      clearTimeout(timer);
      finish({ spawnError: String((error && error.message) || error) });
    }
  });

  if (result.timeout) {
    return { ok: false, code: 'TIMEOUT', error: 'University OS Learning 响应超时，已停止等待。' };
  }
  if (result.tooBig) {
    return { ok: false, code: 'TOO_LARGE', error: 'University OS Learning 返回值过大，已拒绝。' };
  }
  if (result.spawnError) {
    return { ok: false, code: 'UNAVAILABLE', error: 'University OS Learning 暂时无法启动。' };
  }
  let envelope;
  try {
    envelope = JSON.parse(String(result.stdout || '').trim());
  } catch {
    return { ok: false, code: 'INVALID_RESPONSE', error: 'University OS Learning 返回了无法解析的结果。' };
  }
  if (
    !envelope
    || envelope.schema !== LEARNING_BRIDGE_SCHEMA
    || envelope.action !== name
  ) {
    return { ok: false, code: 'INVALID_RESPONSE', error: 'University OS Learning 返回结构不符合契约。' };
  }
  if (envelope.ok !== true) {
    return {
      ok: false,
      code: String(envelope.code || 'LEARNING_ERROR'),
      error: String(envelope.error || 'University OS Learning 拒绝了这次操作。'),
    };
  }
  if (result.code !== 0) {
    return { ok: false, code: 'UNAVAILABLE', error: 'University OS Learning 执行失败。' };
  }
  return { ok: true, data: envelope.data };
}

function statusFor(code) {
  if (code === 'VALIDATION_ERROR') return 400;
  if (code === 'NOT_FOUND') return 404;
  if (code === 'CONFLICT') return 409;
  if (code === 'PERSISTENCE_ERROR') return 500;
  if (code === 'INTERNAL_ERROR') return 500;
  if (code === 'INVALID_RESPONSE' || code === 'TOO_LARGE') return 502;
  if (code === 'UNAVAILABLE') return 503;
  if (code === 'TIMEOUT') return 504;
  return 400;
}

function idBefore(pathname, prefix, suffix = '') {
  if (!pathname.startsWith(prefix)) return '';
  let rest = pathname.slice(prefix.length);
  if (suffix) {
    if (!rest.endsWith(suffix)) return '';
    rest = rest.slice(0, -suffix.length);
  }
  if (!rest || rest.includes('/')) return '';
  try {
    return decodeURIComponent(rest);
  } catch {
    return '';
  }
}

export function redactLearningResponse(value) {
  if (Array.isArray(value)) return value.map((item) => redactLearningResponse(item));
  if (!value || typeof value !== 'object') return value;
  const clean = {};
  for (const [key, item] of Object.entries(value)) {
    if (key === 'compiled_prompt') continue;
    clean[key] = redactLearningResponse(item);
  }
  return clean;
}

export function createLearningRoutes({
  dataDir = '',
  sendJson,
  readBody = async () => ({}),
  runAction = runLearningAction,
} = {}) {
  async function execute(res, action, payload = {}, options = {}) {
    const result = await runAction(action, payload, { dataDir, ...options });
    if (!result || result.ok !== true) {
      const body = {
        ok: false,
        code: result?.code || 'LEARNING_ERROR',
        error: result?.error || 'Learning 操作失败',
      };
      return sendJson(res, statusFor(body.code), body);
    }
    return sendJson(res, 200, {
      ok: true,
      data: redactLearningResponse(result.data),
    });
  }

  async function handleLearning(req, res, url) {
    const pathname = url.pathname;
    const method = req.method;
    if (pathname === '/api/learning/health' && method === 'GET') {
      const runtime = readLearningRuntime(dataDir);
      return sendJson(res, 200, {
        ok: true,
        configured: runtime.missing.length === 0,
        missing: runtime.missing,
      });
    }
    if (pathname === '/api/learning/home' && method === 'GET') {
      return execute(res, 'home');
    }
    if (pathname === '/api/learning/winter' && method === 'GET') {
      return execute(res, 'winter_snapshot');
    }
    if (pathname === '/api/learning/winter/bootstrap' && method === 'POST') {
      return execute(res, 'winter_bootstrap');
    }
    if (pathname === '/api/learning/winter/evidence' && method === 'POST') {
      return execute(res, 'winter_record_evidence', await readBody(req));
    }
    const winterTaskId = idBefore(
      pathname, '/api/learning/winter/tasks/', '/workflow',
    );
    if (winterTaskId && method === 'POST') {
      const body = await readBody(req);
      return execute(res, 'winter_update_task', {
        task_id: winterTaskId,
        workflow_state: body.workflow_state,
      });
    }
    const winterTrackId = idBefore(
      pathname, '/api/learning/winter/tracks/', '/reorder',
    );
    if (winterTrackId && method === 'POST') {
      const body = await readBody(req);
      return execute(res, 'winter_reorder_tasks', {
        track_id: winterTrackId,
        ordered_task_ids: body.ordered_task_ids || body.task_ids || [],
      });
    }
    if (pathname === '/api/learning/compiler/compile' && method === 'POST') {
      return execute(res, 'compile_learning_request', await readBody(req));
    }
    if (pathname === '/api/learning/portfolio' && method === 'GET') {
      return execute(res, 'learning_portfolio');
    }
    if (pathname === '/api/learning/toefl' && method === 'GET') {
      return execute(res, 'get_toefl_pack');
    }
    if (pathname === '/api/learning/toefl/dashboard' && method === 'GET') {
      return execute(res, 'toefl_dashboard');
    }
    if (pathname === '/api/learning/materials' && method === 'GET') {
      const state = String(url.searchParams.get('state') || '');
      const limit = Math.max(1, Math.min(200, Number(url.searchParams.get('limit') || 50)));
      return execute(res, 'list_external_materials', { state, limit });
    }
    if (pathname === '/api/learning/materials/intake' && method === 'POST') {
      const body = await readBody(req);
      const ingested = ingestLearningMaterial({
        root: join(dataDir, 'learning-materials'),
        source: body.source || 'external',
        sender_ref: body.sender_ref || '',
        event_id: body.event_id || '',
        message_id: body.message_id || '',
        attachment_id: body.attachment_id || '',
        original_filename: body.original_filename || '',
        accompanying_text: body.accompanying_text || '',
        source_conversation: body.source_conversation || '',
        transport_receipt_ref: body.transport_receipt_ref || '',
        content_base64: body.content_base64 || '',
      });
      if (!ingested.ok) {
        return sendJson(res, ingested.code === 'FILE_TOO_LARGE' ? 413 : 400, ingested);
      }
      const material = ingested.material;
      const linked = await runAction('record_external_material', {
        cairn_ref: material.cairn_ref,
        source_ref: material.cairn_ref,
        source: material.source,
        original_filename: material.original_filename,
        media_type: material.media_type,
        size_bytes: material.size_bytes,
        content_sha256: material.content_sha256,
        received_at: material.received_at,
        source_conversation: material.source_conversation,
        accompanying_text: material.accompanying_text,
        transport_receipt_ref: material.transport_receipt_ref,
        inspection_state: material.inspection_state,
        classification_reason: body.classification_reason || '',
        suggested_classification: body.suggested_classification || {},
      }, { dataDir });
      if (!linked?.ok) {
        return sendJson(res, 502, {
          ok: false,
          code: 'UOS_LINK_FAILED',
          error: '资料已由 Cairn durable 保存，但 University OS 收件箱记录失败；可安全重试。',
          retryable: true,
          cairn_ref: material.cairn_ref,
        });
      }
      if (!ingested.deduplicated) {
        emitTriggerEvent({
          dataDir,
          event: {
            name: 'learning_material_changed',
            task_type: 'learning',
            objective: `新课程资料待规划：${material.original_filename || material.cairn_ref}`,
            payload: {
              material_id: linked.data?.id || material.id || null,
              cairn_ref: material.cairn_ref,
              title: material.original_filename || '新课程资料',
              media_type: material.media_type || '',
              source: material.source || 'cairn-material',
            },
            anchor: material.cairn_ref,
            source: 'trigger:learning-material',
          },
        });
      }
      return sendJson(res, ingested.deduplicated ? 200 : 201, {
        ok: true,
        deduplicated: Boolean(ingested.deduplicated),
        cairn_ref: material.cairn_ref,
        intake: {
          id: material.id,
          original_filename: material.original_filename,
          content_sha256: material.content_sha256,
          size_bytes: material.size_bytes,
          inspection_state: material.inspection_state,
        },
        pending_material: redactLearningResponse(linked.data),
      });
    }
    if (pathname === '/api/learning/portfolio/bootstrap' && method === 'POST') {
      return execute(res, 'bootstrap_learning_portfolio');
    }
    if (pathname === '/api/learning/portfolio/content/enrich' && method === 'POST') {
      return execute(res, 'enrich_learning_content', await readBody(req));
    }
    if (pathname === '/api/learning/courses' && method === 'POST') {
      return execute(res, 'add_course_offering', await readBody(req));
    }
    if (pathname === '/api/learning/courses/batch' && method === 'POST') {
      return execute(res, 'batch_add_course_offerings', await readBody(req));
    }
    if (pathname === '/api/learning/courses/resources/sync' && method === 'POST') {
      return execute(res, 'sync_course_resources', await readBody(req));
    }
    if (pathname === '/api/learning/activities/preview' && method === 'POST') {
      return execute(res, 'preview_learning_activity', await readBody(req));
    }
    if (pathname === '/api/learning/activities' && method === 'POST') {
      return execute(res, 'save_learning_activity', await readBody(req));
    }
    if (pathname === '/api/learning/assessments' && method === 'POST') {
      return execute(res, 'start_learning_assessment', await readBody(req));
    }
    if (pathname === '/api/learning/toefl/bootstrap' && method === 'POST') {
      return execute(res, 'bootstrap_toefl_pack', await readBody(req));
    }
    if (pathname === '/api/learning/toefl/profile' && method === 'PATCH') {
      return execute(res, 'update_toefl_profile', {
        patch: await readBody(req),
      });
    }
    const toeflSkillId = idBefore(
      pathname, '/api/learning/toefl/skills/',
    );
    if (toeflSkillId && method === 'POST') {
      return execute(res, 'set_toefl_skill_baseline', {
        skill: toeflSkillId,
        patch: await readBody(req),
      });
    }
    if (pathname === '/api/learning/exports/open' && method === 'POST') {
      const body = await readBody(req);
      const target = body.folder ? resolveLearningExportDir(dataDir) : body.path;
      const opened = openLocalPath(target);
      return sendJson(res, opened.ok ? 200 : 404, opened);
    }
    if (pathname === '/api/learning/activities' && method === 'GET') {
      const limit = Math.max(1, Math.min(100, Number(url.searchParams.get('limit') || 30)));
      return execute(res, 'list_learning_activities', { limit });
    }
    if (pathname === '/api/learning/compiler/interactions' && method === 'GET') {
      const limit = Math.max(1, Math.min(100, Number(url.searchParams.get('limit') || 30)));
      return execute(res, 'list_learning_interactions', { limit });
    }
    if (pathname === '/api/learning/auto-builder/start' && method === 'POST') {
      return execute(res, 'start_learning_project_build', await readBody(req));
    }
    if (pathname === '/api/learning/auto-builder/proposals' && method === 'GET') {
      const limit = Math.max(1, Math.min(100, Number(url.searchParams.get('limit') || 30)));
      return execute(res, 'list_learning_project_proposals', { limit });
    }
    const proposalId = idBefore(
      pathname, '/api/learning/auto-builder/proposals/',
    );
    if (proposalId && method === 'GET') {
      return execute(res, 'get_learning_project_proposal', { proposal_id: proposalId });
    }
    const proposalNextId = idBefore(
      pathname, '/api/learning/auto-builder/proposals/', '/next',
    );
    if (proposalNextId && method === 'POST') {
      return execute(
        res,
        'run_learning_project_build_next',
        { proposal_id: proposalNextId },
        { timeoutMs: 300000 },
      );
    }
    const proposalEditId = idBefore(
      pathname, '/api/learning/auto-builder/proposals/', '/edit',
    );
    if (proposalEditId && method === 'POST') {
      return execute(res, 'edit_learning_project_proposal', {
        ...(await readBody(req)),
        proposal_id: proposalEditId,
      });
    }
    const proposalReviseId = idBefore(
      pathname, '/api/learning/auto-builder/proposals/', '/revise',
    );
    if (proposalReviseId && method === 'POST') {
      return execute(
        res,
        'revise_learning_project_build',
        { ...(await readBody(req)), proposal_id: proposalReviseId },
        { timeoutMs: 300000 },
      );
    }
    const proposalApproveId = idBefore(
      pathname, '/api/learning/auto-builder/proposals/', '/approve',
    );
    if (proposalApproveId && method === 'POST') {
      return execute(res, 'approve_learning_project_build', {
        proposal_id: proposalApproveId,
      });
    }
    const handbookId = idBefore(pathname, '/api/learning/handbooks/');
    if (handbookId && method === 'GET') {
      return execute(res, 'get_learning_handbook', { handbook_id: handbookId });
    }
    const handbookVersionsId = idBefore(
      pathname, '/api/learning/handbooks/', '/versions',
    );
    if (handbookVersionsId && method === 'GET') {
      return execute(res, 'list_handbook_versions', {
        handbook_id: handbookVersionsId,
      });
    }
    const handbookCompareId = idBefore(
      pathname, '/api/learning/handbooks/', '/compare',
    );
    if (handbookCompareId && method === 'GET') {
      return execute(res, 'compare_handbooks', {
        left_handbook_id: handbookCompareId,
        right_handbook_id: String(url.searchParams.get('other') || ''),
      });
    }
    const publicationId = idBefore(
      pathname, '/api/learning/handbooks/', '/publication',
    );
    if (publicationId && method === 'GET') {
      return execute(res, 'handbook_publication_status', {
        handbook_id: publicationId,
      });
    }
    const completionId = idBefore(
      pathname, '/api/learning/courses/', '/completion-review',
    );
    if (completionId && method === 'GET') {
      return execute(res, 'completion_review', { offering_id: completionId });
    }
    const classifyMaterialId = idBefore(
      pathname, '/api/learning/materials/', '/classify',
    );
    if (classifyMaterialId && method === 'POST') {
      return execute(res, 'classify_external_material', {
        material_id: classifyMaterialId,
        patch: await readBody(req),
      });
    }
    const rejectMaterialId = idBefore(
      pathname, '/api/learning/materials/', '/reject',
    );
    if (rejectMaterialId && method === 'POST') {
      const body = await readBody(req);
      return execute(res, 'reject_external_material', {
        material_id: rejectMaterialId,
        reason: body.reason || '',
      });
    }
    const addTutorHandbookId = idBefore(
      pathname, '/api/learning/handbooks/', '/add-tutor',
    );
    if (addTutorHandbookId && method === 'POST') {
      return execute(res, 'append_tutor_to_handbook', {
        handbook_id: addTutorHandbookId,
        ...(await readBody(req)),
      });
    }
    const reviseHandbookId = idBefore(
      pathname, '/api/learning/handbooks/', '/revise-section',
    );
    if (reviseHandbookId && method === 'POST') {
      return execute(res, 'revise_handbook_section', {
        handbook_id: reviseHandbookId,
        ...(await readBody(req)),
      });
    }
    const publishHandbookId = idBefore(
      pathname, '/api/learning/handbooks/', '/publish',
    );
    if (publishHandbookId && method === 'POST') {
      const handbookResult = await runAction('get_learning_handbook', {
        handbook_id: publishHandbookId,
      }, { dataDir });
      if (!handbookResult?.ok) {
        return sendJson(res, statusFor(handbookResult?.code), {
          ok: false,
          code: handbookResult?.code || 'LEARNING_ERROR',
          error: handbookResult?.error || 'Handbook could not be loaded',
        });
      }
      const handbook = handbookResult.data;
      const projectResult = await runAction('get_project', {
        project_id: handbook.project_id,
      }, { dataDir });
      if (!projectResult?.ok) {
        return sendJson(res, statusFor(projectResult?.code), {
          ok: false,
          code: projectResult?.code || 'LEARNING_ERROR',
          error: projectResult?.error || 'Learning project could not be loaded',
        });
      }
      try {
        const exportRoot = resolveLearningExportDir(dataDir);
        const pdf = await publishHandbookPdf({
          handbook,
          project: projectResult.data,
          exportRoot,
          projectKey: learningExportFolderName(projectResult.data),
        });
        const recorded = await runAction('record_handbook_publication', {
          handbook_id: handbook.id,
          handbook_version: handbook.version,
          folder: pdf.folder,
          path: pdf.path,
          file_sha256: pdf.sha256,
          size_bytes: pdf.size_bytes,
          status: 'PUBLISHED',
        }, { dataDir });
        if (!recorded?.ok) {
          return sendJson(res, statusFor(recorded?.code), {
            ok: false,
            code: recorded?.code || 'LEARNING_ERROR',
            error: recorded?.error || 'PDF was generated but publication metadata failed',
          });
        }
        return sendJson(res, 200, {
          ok: true,
          data: {
            publication: redactLearningResponse(recorded.data),
            pdf: {
              folder: pdf.folder,
              path: pdf.path,
              latest_path: pdf.latest_path,
              size_bytes: pdf.size_bytes,
              sha256: pdf.sha256,
            },
          },
        });
      } catch (error) {
        await runAction('record_handbook_publication', {
          handbook_id: handbook.id,
          handbook_version: handbook.version,
          status: 'FAILED',
          error: String(error?.message || error).slice(0, 800),
        }, { dataDir }).catch(() => null);
        return sendJson(res, 500, {
          ok: false,
          code: 'PDF_PUBLISH_FAILED',
          error: 'PDF 发布失败；上一版 latest.pdf 已保留。',
        });
      }
    }
    const courseId = idBefore(pathname, '/api/learning/courses/');
    if (courseId && method === 'PATCH') {
      return execute(res, 'update_course_offering', {
        offering_id: courseId,
        patch: await readBody(req),
      });
    }
    const associateProjectId = idBefore(
      pathname, '/api/learning/portfolio/projects/', '/associate',
    );
    if (associateProjectId && method === 'POST') {
      return execute(res, 'associate_learning_project', {
        ...(await readBody(req)),
        project_id: associateProjectId,
      });
    }
    const interactionId = idBefore(
      pathname, '/api/learning/compiler/interactions/',
    );
    if (interactionId && method === 'GET') {
      return execute(res, 'get_learning_interaction', { interaction_id: interactionId });
    }
    const assessmentId = idBefore(
      pathname, '/api/learning/assessments/',
    );
    if (assessmentId && method === 'GET') {
      return execute(res, 'get_learning_assessment', {
        activity_id: assessmentId,
      });
    }
    const adaptationUnitId = idBefore(
      pathname, '/api/learning/units/', '/adaptation',
    );
    if (adaptationUnitId && method === 'GET') {
      return execute(res, 'recommend_learning_adaptation', {
        unit_id: adaptationUnitId,
      });
    }
    const assessmentExecuteId = idBefore(
      pathname, '/api/learning/assessments/', '/execute',
    );
    if (assessmentExecuteId && method === 'POST') {
      const body = await readBody(req);
      return execute(
        res,
        'execute_learning_assessment',
        {
          activity_id: assessmentExecuteId,
          force: Boolean(body.force),
          timeout: 180,
        },
        { timeoutMs: 240000 },
      );
    }
    const adaptationDecideId = idBefore(
      pathname, '/api/learning/units/', '/adaptation/decide',
    );
    if (adaptationDecideId && method === 'POST') {
      const body = await readBody(req);
      return execute(res, 'decide_learning_adaptation', {
        unit_id: adaptationDecideId,
        proposal: body.proposal || {},
        decision: body.decision || '',
      });
    }
    const undoActivityId = idBefore(
      pathname, '/api/learning/activities/', '/undo-status',
    );
    if (undoActivityId && method === 'POST') {
      return execute(res, 'undo_learning_activity_status', {
        activity_id: undoActivityId,
      });
    }
    const activityId = idBefore(pathname, '/api/learning/activities/');
    if (activityId && method === 'GET') {
      return execute(res, 'get_learning_activity', {
        activity_id: activityId,
      });
    }
    if (activityId && method === 'PATCH') {
      return execute(res, 'update_learning_activity', {
        activity_id: activityId,
        patch: await readBody(req),
      });
    }
    const workflowUnitId = idBefore(
      pathname, '/api/learning/units/', '/workflow',
    );
    if (workflowUnitId && method === 'POST') {
      const body = await readBody(req);
      return execute(res, 'mark_unit_workflow', {
        unit_id: workflowUnitId,
        workflow_state: body.workflow_state,
      });
    }
    const updateId = idBefore(
      pathname, '/api/learning/compiler/interactions/', '/update',
    );
    if (updateId && method === 'POST') {
      return execute(res, 'update_learning_task', {
        ...(await readBody(req)),
        interaction_id: updateId,
      });
    }
    const executeId = idBefore(
      pathname, '/api/learning/compiler/interactions/', '/execute',
    );
    if (executeId && method === 'POST') {
      return execute(
        res,
        'execute_learning_task',
        { interaction_id: executeId, timeout: 180 },
        { timeoutMs: 240000 },
      );
    }

    const projectId = idBefore(pathname, '/api/learning/projects/');
    if (projectId && method === 'GET') return execute(res, 'get_project', { project_id: projectId });
    if (projectId && method === 'PATCH') {
      const body = await readBody(req);
      return execute(res, 'update_project', { project_id: projectId, patch: body || {} });
    }
    if (pathname === '/api/learning/projects' && method === 'POST') {
      return execute(res, 'create_project', await readBody(req));
    }
    if (pathname.endsWith('/units') && method === 'POST') {
      const id = idBefore(pathname, '/api/learning/projects/', '/units');
      if (id) return execute(res, 'add_unit', { ...(await readBody(req)), project_id: id });
    }
    if (pathname.endsWith('/reorder') && method === 'POST') {
      const id = idBefore(pathname, '/api/learning/projects/', '/reorder');
      if (id) return execute(res, 'reorder_units', { ...(await readBody(req)), project_id: id });
    }

    const unitId = idBefore(pathname, '/api/learning/units/');
    if (unitId && method === 'PATCH') {
      return execute(res, 'update_unit', { unit_id: unitId, patch: await readBody(req) });
    }
    if (pathname.endsWith('/start') && method === 'POST') {
      const id = idBefore(pathname, '/api/learning/units/', '/start');
      if (id) return execute(res, 'start_session', { unit_id: id });
    }

    const sessionId = idBefore(pathname, '/api/learning/sessions/');
    if (sessionId && method === 'GET') return execute(res, 'get_session', { session_id: sessionId });
    if (pathname.endsWith('/end') && method === 'POST') {
      const id = idBefore(pathname, '/api/learning/sessions/', '/end');
      if (id) {
        return execute(res, 'end_session', {
          session_id: id,
          ...(await readBody(req)),
        });
      }
    }
    if (pathname.endsWith('/evidence') && method === 'POST') {
      const id = idBefore(pathname, '/api/learning/sessions/', '/evidence');
      if (id) return execute(res, 'save_evidence', { ...(await readBody(req)), session_id: id });
    }
    return sendJson(res, 404, { ok: false, code: 'NOT_FOUND', error: 'Learning 接口不存在' });
  }

  return { handleLearning };
}
