// One-sentence Quick Learning Capture with deterministic local extraction.

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function label(value) {
  return {
    READ: '阅读',
    PRACTICE: '练习',
    PROJECT: '项目实践',
    REVIEW: '复习',
    ASSESSMENT: '测试',
    OTHER: '学习',
    IN_PROGRESS: '进行中',
    COMPLETED: '已完成',
    NEEDS_REVIEW: '待复习',
    NOT_STARTED: '未开始',
  }[value] || value || '待识别';
}

export function mountLearningCapture(host, ctx = {}) {
  const newCaptureId = () => {
    const random = globalThis.crypto?.randomUUID?.()
      || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    return `cap_ui_${random}`;
  };
  const request = async (method, path, body) => {
    const response = await ctx.api(method, path, body);
    if (!response || response.ok === false) throw new Error(response?.error || '请求失败');
    return response.data;
  };
  const state = {
    open: false,
    surface: 'overview',
    projectId: '',
    unitId: '',
    text: '',
    preview: null,
    home: null,
    busy: false,
    error: '',
    timer: null,
    showAssociation: false,
    captureId: '',
  };

  host.innerHTML = '<section class="lq-modal" data-lq-modal hidden></section>';
  const modal = host.querySelector('[data-lq-modal]');

  const draw = () => {
    modal.hidden = !state.open;
    if (!state.open) {
      modal.innerHTML = '';
      return;
    }
    const projects = state.home?.projects || [];
    const selectedProject = projects.find((row) => row.id === state.projectId);
    const units = selectedProject?.units || selectedProject?.current_unit ? (selectedProject.units || [selectedProject.current_unit]).filter(Boolean) : [];
    const preview = state.preview;
    modal.innerHTML = `
      <div class="lq-backdrop" data-lq-action="close"></div>
      <section class="lq-dialog" role="dialog" aria-modal="true" aria-labelledby="lq-title">
        <header>
          <div><span class="lp-eyebrow">QUICK LEARNING CAPTURE</span><h2 id="lq-title">快速记录</h2><p>写一句你刚刚学了什么。系统只从明确语句中提取时长、理解和疑问。</p></div>
          <button class="lq-close" data-lq-action="close" aria-label="关闭">×</button>
        </header>
        <label class="lq-primary">今天学了什么？
          <textarea name="quick_text" maxlength="12000" autofocus placeholder="例：今天学习 Attention 40 分钟，理解了 QK 点积，但是 Softmax 数值稳定性还有问题。">${esc(state.text)}</textarea>
        </label>
        ${state.error ? `<div class="fn-warn">${esc(state.error)}</div>` : ''}
        ${preview ? `
          <section class="lq-preview">
            <div class="lq-preview-head"><div><span>${preview.project_id && preview.unit_id ? '自动关联' : '稍后归类'}</span><b>${esc(preview.project_title || '待归类学习记录')}</b><small>${esc(preview.unit_title || '原文会先安全保存，不强迫现在选择')}</small></div><span class="lp-status ${esc(preview.classification_state === 'INBOX' ? 'planned' : preview.workflow_state.toLowerCase())}">${esc(preview.classification_state === 'INBOX' ? '待归类' : label(preview.workflow_state))}</span></div>
            <div class="lq-inferred">
              <span>${esc(label(preview.activity_type))}</span>
              ${preview.duration_minutes == null ? '<span>未记录时长</span>' : `<span>${esc(preview.duration_minutes)} 分钟</span>`}
              ${(preview.understood_topics || []).map((item) => `<span class="ok">理解：${esc(item)}</span>`).join('')}
              ${(preview.unresolved_topics || []).map((item) => `<span class="warn">待复习：${esc(item)}</span>`).join('')}
              ${preview.completion_intent ? '<span class="warn">识别为“今天学完”，不会自动完成整个单元</span>' : ''}
            </div>
            <div class="lq-next"><b>下一步</b><span>${esc(preview.proposed_next_action)}</span></div>
            ${(preview.candidates || []).length > 1 && !preview.project_id ? `<div class="lq-candidates">${preview.candidates.map((row) => `<button data-lq-action="candidate" data-project="${esc(row.project_id)}" data-unit="${esc(row.unit_id)}">${esc(row.project_title)} · ${esc(row.unit_title)}</button>`).join('')}</div>` : ''}
          </section>` : `<div class="lq-hint">${state.busy ? '正在整理记录…' : '写完一两句后会自动生成预览。'}</div>`}
        <details class="lq-adjust" ${state.showAssociation ? 'open' : ''}>
          <summary>调整关联</summary>
          <div class="lq-context-row">
            <label>项目
              <select name="project_id">
                <option value="">待归类 / 自动匹配</option>
                ${projects.filter((row) => row.portfolio_visible !== false).map((row) => `<option value="${esc(row.id)}" ${row.id === state.projectId ? 'selected' : ''}>${esc(row.title)}</option>`).join('')}
              </select>
            </label>
            <label>单元
              <select name="unit_id">
                <option value="">不指定单元</option>
                ${units.map((row) => `<option value="${esc(row.id)}" ${row.id === state.unitId ? 'selected' : ''}>${esc(row.title)}</option>`).join('')}
              </select>
            </label>
          </div>
        </details>
        <footer>
          <span>${preview?.duration_minutes == null ? '时长不会自动编造' : '时长来自原句'} · 单元完成需另行确认</span>
          <div><button class="lp-btn quiet" data-lq-action="close">取消</button><button class="lp-btn primary" data-lq-action="save" ${!preview || state.busy ? 'disabled' : ''}>${state.busy ? '保存中…' : '保存记录'}</button></div>
        </footer>
      </section>`;
    requestAnimationFrame(() => modal.querySelector('textarea[name="quick_text"]')?.focus());
  };

  const loadHome = async () => {
    if (state.home) return state.home;
    state.home = await request('GET', '/api/learning/home');
    return state.home;
  };

  const preview = async () => {
    if (!state.text.trim()) {
      state.preview = null;
      draw();
      return;
    }
    state.busy = true;
    state.error = '';
    draw();
    try {
      state.preview = await request('POST', '/api/learning/activities/preview', {
        original_text: state.text,
        project_id: state.projectId,
        unit_id: state.unitId,
        surface: state.surface,
      });
      if (!state.projectId && state.preview.project_id) state.projectId = state.preview.project_id;
      if (!state.unitId && state.preview.unit_id) state.unitId = state.preview.unit_id;
    } catch (error) {
      state.error = error.message || '无法整理这段记录';
      state.preview = null;
    } finally {
      state.busy = false;
      draw();
    }
  };

  const schedulePreview = () => {
    clearTimeout(state.timer);
    state.timer = setTimeout(preview, 550);
  };

  const open = async (context = {}) => {
    state.open = true;
    state.surface = context.surface || 'overview';
    state.projectId = context.projectId || window.__cairnLearningCurrentContext?.projectId || '';
    state.unitId = context.unitId || window.__cairnLearningCurrentContext?.unitId || '';
    if (typeof context.initialText === 'string') state.text = context.initialText.slice(0, 12000);
    state.preview = null;
    state.captureId = newCaptureId();
    state.error = '';
    state.showAssociation = false;
    draw();
    try {
      await loadHome();
      draw();
      if (context.initialText) schedulePreview();
    } catch (error) {
      state.error = error.message || '无法读取学习项目';
      draw();
    }
  };

  modal.addEventListener('input', (event) => {
    const textarea = event.target.closest('textarea[name="quick_text"]');
    if (!textarea) return;
    state.text = textarea.value;
    state.preview = null;
    state.captureId = newCaptureId();
    schedulePreview();
  });
  modal.addEventListener('change', (event) => {
    if (event.target.matches('select[name="project_id"]')) {
      state.projectId = event.target.value;
      state.unitId = '';
      state.preview = null;
      state.captureId = newCaptureId();
      schedulePreview();
    }
    if (event.target.matches('select[name="unit_id"]')) {
      state.unitId = event.target.value;
      state.preview = null;
      state.captureId = newCaptureId();
      schedulePreview();
    }
  });
  modal.addEventListener('toggle', (event) => {
    if (event.target.matches('.lq-adjust')) {
      state.showAssociation = event.target.open;
    }
  }, true);
  modal.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      state.open = false;
      draw();
    }
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      preview();
    }
  });
  modal.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-lq-action]');
    if (!button) return;
    const action = button.dataset.lqAction;
    if (action === 'close') {
      state.open = false;
      draw();
      return;
    }
    if (action === 'candidate') {
      state.projectId = button.dataset.project;
      state.unitId = button.dataset.unit;
      state.preview = null;
      state.captureId = newCaptureId();
      await preview();
      return;
    }
    if (action === 'save') {
      if (state.busy || !state.preview) return;
      state.busy = true;
      state.error = '';
      draw();
      try {
        const saved = await request('POST', '/api/learning/activities', {
          ...state.preview,
          project_id: state.projectId,
          unit_id: state.unitId,
          capture_id: state.captureId,
          surface: state.surface,
        });
        state.open = false;
        state.text = '';
        state.preview = null;
        draw();
        ctx.toast?.('学习记录已保存', 'green');
        window.dispatchEvent(new CustomEvent('learning:capture-saved', { detail: saved }));
      } catch (error) {
        state.error = error.message || '保存失败';
      } finally {
        state.busy = false;
        draw();
      }
    }
  });

  document.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === 'l') {
      event.preventDefault();
      open({ surface: 'global' });
    }
  });

  return { open };
}
