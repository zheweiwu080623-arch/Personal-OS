import {
  complexMultiply,
  courseById,
  evaluateOption,
  lessonById,
  markStepEvidence,
  recordAttempt,
  recordStepViewed,
  runControlledCode,
  vectorFieldAt,
} from './model.js';
import { escapeAttr, escapeHtml, icon } from './shell.js';

const fmt = (value, digits = 2) => Number(value).toFixed(digits).replace(/\.?0+$/, '');

function cellState(state, lessonId, cellId, fallback = {}) {
  const key = `${lessonId}:${cellId}`;
  const current = state.learning.cellState[key] || {};
  return { key, value: { ...fallback, ...current } };
}

function setCellState(state, key, patch) {
  state.learning.cellState[key] = { ...(state.learning.cellState[key] || {}), ...patch };
}

function arrowSvg(x1, y1, x2, y2, cls = 'lc-arrow') {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const bx = x2 - ux * 5.4;
  const by = y2 - uy * 5.4;
  const px = -uy * 2.5;
  const py = ux * 2.5;
  return `<g class="${cls}"><line x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}"/><polygon points="${x2.toFixed(2)},${y2.toFixed(2)} ${(bx + px).toFixed(2)},${(by + py).toFixed(2)} ${(bx - px).toFixed(2)},${(by - py).toFixed(2)}"/></g>`;
}

export function vectorFieldSvgMarkup(kind, params) {
  const width = 250;
  const height = 208;
  const cx = 125;
  const cy = 104;
  const scale = 38;
  const modeParams = kind === 'curl'
    ? { divergence: 0, curl: Number(params.curl ?? 0) }
    : { divergence: Number(params.divergence ?? 1), curl: 0 };
  const arrows = [];
  for (let gy = -1.6; gy <= 1.61; gy += 0.4) {
    for (let gx = -2.1; gx <= 2.11; gx += 0.42) {
      if (Math.hypot(gx, gy) < 0.18) continue;
      const vec = vectorFieldAt(gx, gy, modeParams);
      const rawLen = Math.hypot(vec.dx, vec.dy);
      const display = Math.min(25, rawLen * 11);
      const unitScale = rawLen ? display / rawLen : 0;
      const x1 = cx + gx * scale;
      const y1 = cy - gy * scale;
      const x2 = x1 + vec.dx * unitScale;
      const y2 = y1 - vec.dy * unitScale;
      arrows.push(arrowSvg(x1, y1, x2, y2, `lc-arrow lc-arrow--${kind}`));
    }
  }
  return `<rect x="1" y="1" width="${width - 2}" height="${height - 2}" rx="8" class="lc-plot-bg"/>
    <g class="lc-plot-grid"><path d="M${cx} 12V${height - 12}M12 ${cy}H${width - 12}"/></g>
    ${arrows.join('')}
    <g class="lc-plot-labels"><text x="${cx + 8}" y="20">y</text><text x="${width - 17}" y="${cy - 8}">x</text></g>`;
}

export function complexPlotSvgMarkup(params) {
  const model = complexMultiply(params.modulus, params.angle);
  const cx = 128;
  const cy = 136;
  const scale = 49;
  const point = (vec) => ({ x: cx + vec.x * scale, y: cy - vec.y * scale });
  const o = point(model.input);
  const m = point(model.multiplier);
  const r = point(model.result);
  return `<rect x="1" y="1" width="286" height="242" rx="10" class="lc-plot-bg"/>
    <g class="lc-complex-grid">${[-2, -1, 1, 2].map((n) => `<line x1="${cx + n * scale}" y1="16" x2="${cx + n * scale}" y2="226"/><line x1="18" y1="${cy - n * scale}" x2="270" y2="${cy - n * scale}"/>`).join('')}<line x1="18" y1="${cy}" x2="270" y2="${cy}"/><line x1="${cx}" y1="14" x2="${cx}" y2="228"/></g>
    <circle cx="${cx}" cy="${cy}" r="3" class="lc-origin"/>
    ${arrowSvg(cx, cy, o.x, o.y, 'lc-complex-arrow lc-complex-arrow--input')}
    ${arrowSvg(cx, cy, m.x, m.y, 'lc-complex-arrow lc-complex-arrow--multiplier')}
    ${arrowSvg(cx, cy, r.x, r.y, 'lc-complex-arrow lc-complex-arrow--result')}
    <circle cx="${o.x}" cy="${o.y}" r="4" class="lc-point lc-point--input"/>
    <circle cx="${r.x}" cy="${r.y}" r="5" class="lc-point lc-point--result"/>
    <g class="lc-plot-labels"><text x="${cx + 7}" y="18">Im</text><text x="264" y="${cy - 8}">Re</text></g>`;
}

export function updateInteractiveCell(container, key, state) {
  const cell = container.querySelector(`[data-interactive-cell="${cssEscape(key)}"]`);
  if (!cell) return;
  const model = cell.dataset.cellModel;
  const inputs = [...cell.querySelectorAll('[data-cell-param]')];
  const params = Object.fromEntries(inputs.map((input) => [input.dataset.cellParam, Number(input.value)]));
  if (model === 'vector_field') {
    const divSvg = cell.querySelector('[data-vector-svg="divergence"]');
    const curlSvg = cell.querySelector('[data-vector-svg="curl"]');
    if (divSvg) divSvg.innerHTML = vectorFieldSvgMarkup('divergence', params);
    if (curlSvg) curlSvg.innerHTML = vectorFieldSvgMarkup('curl', params);
    const dVal = cell.querySelector('[data-readout="divergence"]');
    const cVal = cell.querySelector('[data-readout="curl"]');
    if (dVal) dVal.textContent = fmt(2 * params.divergence, 1);
    if (cVal) cVal.textContent = fmt(2 * params.curl, 1);
    inputs.forEach((input) => {
      const output = cell.querySelector(`[data-param-output="${input.dataset.cellParam}"]`);
      if (output) output.textContent = input.dataset.cellParam === 'angle' ? `${fmt(Number(input.value), 0)}°` : fmt(Number(input.value), 1);
    });
  }
  if (model === 'complex_multiplication') {
    const computed = complexMultiply(params.modulus, params.angle);
    const svg = cell.querySelector('[data-complex-svg]');
    if (svg) svg.innerHTML = complexPlotSvgMarkup(params);
    const result = computed.result;
    const set = (name, value) => {
      const node = cell.querySelector(`[data-complex-result="${name}"]`);
      if (node) node.textContent = value;
    };
    set('x', fmt(result.x, 2));
    set('y', fmt(result.y, 2));
    set('modulus', fmt(result.modulus, 2));
    set('angle', `${fmt(result.angleDeg, 1)}°`);
    inputs.forEach((input) => {
      const output = cell.querySelector(`[data-param-output="${input.dataset.cellParam}"]`);
      if (output) output.textContent = input.dataset.cellParam === 'angle' ? `${fmt(Number(input.value), 0)}°` : fmt(Number(input.value), 2);
    });
  }
}

function cssEscape(value) {
  return globalThis.CSS?.escape ? globalThis.CSS.escape(value) : String(value).replace(/["\\]/g, '\\$&');
}

function renderExplanation(block) {
  return `<section class="lc-block lc-block--explanation">
    ${block.title ? `<h3>${escapeHtml(block.title)}</h3>` : ''}
    ${(block.paragraphs || []).map((paragraph) => `<p>${escapeHtml(paragraph)}</p>`).join('')}
  </section>`;
}

function renderKeyIdea(block) {
  return `<aside class="lc-key-idea"><span>${icon('check', 17)}</span><div><b>${escapeHtml(block.title || 'Key idea')}</b><p>${escapeHtml(block.body || '')}</p></div></aside>`;
}

function renderSourceExcerpt(block) {
  return `<blockquote class="lc-source-excerpt">
    <header><span class="v13-badge badge-blue">${escapeHtml(block.label || 'Original source excerpt')}</span><cite>${escapeHtml(block.source || 'Source')} · ${escapeHtml(block.locator || '')}</cite></header>
    <p>${escapeHtml(block.excerpt || '')}</p>
  </blockquote>`;
}

function renderSummary(block) {
  return `<section class="lc-summary"><div class="lc-summary-head">${icon('check', 17)}<strong>Step summary</strong></div><ul>${(block.bullets || []).map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul></section>`;
}

function renderMathDerivation(block, state, lessonId) {
  const { key, value } = cellState(state, lessonId, block.id || `deriv_${block.title}`, { revealed: 1 });
  const revealed = Math.max(1, Math.min(block.lines.length, Number(value.revealed) || 1));
  return `<section class="lc-notebook-cell lc-notebook-cell--derivation" data-derivation-cell="${escapeAttr(key)}" data-lines="${block.lines.length}">
    <header class="lc-cell-head"><span class="lc-cell-tag">MATH / DERIVATION</span><span class="v13-badge badge-yellow">${escapeHtml(block.label || 'AI-assisted explanation')}</span><strong>${escapeHtml(block.title || 'Derivation')}</strong></header>
    <p class="lc-cell-prompt">${escapeHtml(block.prompt || 'Reveal the reasoning step by step.')}</p>
    <div class="lc-derivation-lines">${block.lines.map((line, index) => `<div class="lc-derivation-line${index < revealed ? '' : ' is-hidden'}" data-derivation-line="${index}"><span>${index + 1}</span><code>${escapeHtml(line)}</code></div>`).join('')}</div>
    <div class="lc-cell-actions"><button type="button" class="v13-btn v13-btn--soft" data-action="derivation-next" data-cell="${escapeAttr(key)}">Show next step</button><button type="button" class="v13-btn v13-btn--ghost" data-action="derivation-all" data-cell="${escapeAttr(key)}">Show all</button><button type="button" class="v13-btn v13-btn--ghost" data-action="derivation-hide" data-cell="${escapeAttr(key)}">Hide</button></div>
  </section>`;
}

function renderInteractiveVisual(block, state, lessonId) {
  const fallback = Object.fromEntries((block.params || []).map((param) => [param.id, param.value]));
  const { key, value } = cellState(state, lessonId, block.id, fallback);
  const params = { ...fallback, ...value };
  const model = block.model;
  if (model === 'complex_multiplication') {
    const computed = complexMultiply(params.modulus, params.angle);
    return `<section class="lc-notebook-cell lc-notebook-cell--visual" data-interactive-cell="${escapeAttr(key)}" data-cell-model="complex_multiplication">
      <header class="lc-cell-head"><span class="lc-cell-tag">INTERACTIVE VISUALIZATION · 2D</span><strong>${escapeHtml(block.title)}</strong><button type="button" class="v13-btn v13-btn--ghost v13-btn--small" data-action="cell-reset" data-cell="${escapeAttr(key)}">Reset</button></header>
      <div class="lc-visual-grid lc-visual-grid--complex">
        <div class="lc-visual-plot"><svg viewBox="0 0 288 244" data-complex-svg>${complexPlotSvgMarkup(params)}</svg><div class="lc-legend"><i class="legend-input"></i> z <i class="legend-multiplier"></i> multiplier <i class="legend-result"></i> product</div></div>
        <div class="lc-visual-controls">
          ${(block.params || []).map((param) => `<label class="lc-range-label"><span>${escapeHtml(param.label)}</span><output data-param-output="${param.id}">${param.id === 'angle' ? `${fmt(Number(params[param.id]), 0)}°` : fmt(Number(params[param.id]), 2)}</output><input type="range" min="${param.min}" max="${param.max}" step="${param.step}" value="${params[param.id]}" data-cell-param="${param.id}" aria-label="${escapeAttr(param.label)}"></label>`).join('')}
          <div class="lc-result-card"><div><span>product</span><b><i data-complex-result="x">${fmt(computed.result.x, 2)}</i> + <i data-complex-result="y">${fmt(computed.result.y, 2)}</i>i</b></div><div><span>modulus</span><b data-complex-result="modulus">${fmt(computed.result.modulus, 2)}</b></div><div><span>angle</span><b data-complex-result="angle">${fmt(computed.result.angleDeg, 1)}°</b></div></div>
        </div>
      </div>
      <p class="lc-cell-explanation">${escapeHtml(block.explanation || '')}</p>
      <details class="lc-implementation"><summary>View implementation details</summary><pre>// Frontend model: z_out = z_in × (r∠θ)\n// Drawing and simulation code stays collapsed for concept lessons.</pre></details>
    </section>`;
  }
  const divNorm = Number(params.divergence ?? 1);
  const curlNorm = Number(params.curl ?? 0);
  return `<section class="lc-notebook-cell lc-notebook-cell--visual" data-interactive-cell="${escapeAttr(key)}" data-cell-model="vector_field">
    <header class="lc-cell-head"><span class="lc-cell-tag">INTERACTIVE VISUALIZATION · 2D</span><strong>${escapeHtml(block.title || 'Vector field')}</strong><button type="button" class="v13-btn v13-btn--ghost v13-btn--small" data-action="cell-reset" data-cell="${escapeAttr(key)}">Reset</button></header>
    <div class="lc-vector-layout">
      <div class="lc-vector-plot"><h4>Divergence: Sources and Sinks</h4><svg viewBox="0 0 250 208" data-vector-svg="divergence">${vectorFieldSvgMarkup('divergence', { divergence: divNorm, curl: 0 })}</svg><span class="lc-plot-readout">div F ≈ <b data-readout="divergence">${fmt(divNorm * 2, 1)}</b></span></div>
      <div class="lc-vector-controls">
        <div class="lc-control-title">Interactive Exploration</div>
        ${(block.params || []).map((param) => `<label class="lc-range-label"><span>${escapeHtml(param.label)}</span><input type="range" min="${param.min}" max="${param.max}" step="${param.step}" value="${params[param.id]}" data-cell-param="${param.id}" aria-label="${escapeAttr(param.label)}"></label>`).join('')}
        <button type="button" class="lc-reset-tile" data-action="cell-reset" data-cell="${escapeAttr(key)}">↻ Reset</button>
      </div>
      <div class="lc-vector-plot"><h4>Curl: Rotation</h4><svg viewBox="0 0 250 208" data-vector-svg="curl">${vectorFieldSvgMarkup('curl', { divergence: 0, curl: curlNorm })}</svg><span class="lc-plot-readout">curl F ≈ <b data-readout="curl">${fmt(curlNorm * 2, 1)}</b></span></div>
    </div>
    <div class="lc-tip-box"><span>💡</span><p>${escapeHtml(block.explanation || 'Adjust the sliders to see how divergence and curl affect the vector field.')}</p><small>${escapeHtml(block.caveat || '2D model only.')} · Fields use F(x,y) = (d·x − c·y, d·y + c·x).</small></div>
    <details class="lc-implementation"><summary>View implementation details</summary><pre>// Rendering and vector-field implementation is intentionally collapsed.\n// Use the controls directly; no code is required to complete this concept step.</pre></details>
  </section>`;
}

function renderWorkedExample(block, state, lessonId) {
  const { key, value } = cellState(state, lessonId, block.id || `worked_${lessonId}`, { revealed: 1 });
  const max = (block.steps || []).length;
  const revealed = Math.max(1, Math.min(max, Number(value.revealed) || 1));
  return `<section class="lc-notebook-cell lc-worked-example" data-worked-cell="${escapeAttr(key)}">
    <header class="lc-cell-head"><span class="lc-cell-tag">WORKED EXAMPLE</span><strong>${escapeHtml(block.title || 'Worked example')}</strong></header>
    <p>${escapeHtml(block.prompt || '')}</p>
    <ol class="lc-worked-steps">${(block.steps || []).map((step, index) => `<li class="${index < revealed ? '' : 'is-hidden'}" data-worked-line="${index}">${escapeHtml(step)}</li>`).join('')}</ol>
    <div class="lc-cell-actions"><button type="button" class="v13-btn v13-btn--soft" data-action="worked-next" data-cell="${escapeAttr(key)}">Reveal next</button><button type="button" class="v13-btn v13-btn--ghost" data-action="worked-all" data-cell="${escapeAttr(key)}">Show full solution</button><button type="button" class="v13-btn v13-btn--ghost" data-action="worked-hide" data-cell="${escapeAttr(key)}">Hide</button></div>
  </section>`;
}

function renderCheckpoint(block, state, courseId, lessonId, stepIndex) {
  const { key, value } = cellState(state, lessonId, block.id, { selected: '', submitted: false, correct: false, attempts: 0, hint: false });
  const selected = value.selected || '';
  const submitted = Boolean(value.submitted);
  const feedback = submitted ? (value.feedback || '') : '';
  return `<section class="lc-checkpoint${submitted ? (value.correct ? ' is-correct' : ' is-wrong') : ''}" data-checkpoint-cell="${escapeAttr(key)}" data-correct-answer="${escapeAttr(block.answer)}">
    <header><span class="lc-check-icon">✓</span><div><span class="lc-cell-tag">CHECK YOUR UNDERSTANDING</span><h3>${escapeHtml(block.question)}</h3></div></header>
    <div class="lc-options" role="radiogroup" aria-label="${escapeAttr(block.question)}">
      ${block.options.map((option) => `<label class="lc-option${selected === option.id ? ' is-selected' : ''}${submitted && option.id === block.answer ? ' is-answer' : ''}${submitted && selected === option.id && !value.correct ? ' is-picked-wrong' : ''}"><input type="radio" name="check_${escapeAttr(key)}" value="${escapeAttr(option.id)}" ${selected === option.id ? 'checked' : ''} ${submitted ? 'disabled' : ''}><span>${escapeHtml(option.label)}</span></label>`).join('')}
    </div>
    ${value.hint && !submitted ? `<p class="lc-hint"><b>Hint:</b> Focus on what the arrows do around one point: spread outward, inward, or circulate.</p>` : ''}
    ${submitted ? `<div class="lc-feedback" role="status"><strong>${value.correct ? 'Correct' : 'Try again'}</strong><span>${escapeHtml(feedback)}</span></div>` : ''}
    <div class="lc-checkpoint-actions">
      ${!submitted ? `<button type="button" class="v13-btn v13-btn--primary" data-action="checkpoint-submit" data-cell="${escapeAttr(key)}" data-course="${escapeAttr(courseId)}" data-lesson="${escapeAttr(lessonId)}" data-step="${stepIndex}" data-concept="${escapeAttr(block.concept || 'Concept check')}">Submit Answer</button><button type="button" class="v13-btn v13-btn--ghost" data-action="checkpoint-hint" data-cell="${escapeAttr(key)}">Show hint</button>` : `<button type="button" class="v13-btn v13-btn--soft" data-action="checkpoint-retry" data-cell="${escapeAttr(key)}">Try again</button>`}
      <small>Attempts: ${value.attempts || 0} · self-report never replaces evidence</small>
    </div>
  </section>`;
}

function renderCodeCell(block, state, lessonId) {
  const { key, value } = cellState(state, lessonId, block.id, { code: block.code || '', output: null, status: 'idle', error: null });
  const lines = String(value.code || '').split('\n').length;
  const output = value.status === 'ok'
    ? `<pre class="lc-code-output is-ok" data-code-output><span>✓ Ran in ${value.durationMs || 1}ms · ${escapeHtml(block.safety || 'controlled demo')}</span>\n${escapeHtml(value.output || '')}</pre>`
    : value.status === 'error'
      ? `<pre class="lc-code-output is-error" data-code-output><span>✕ ${escapeHtml(value.error || 'Execution failed')}</span></pre>`
      : `<pre class="lc-code-output" data-code-output><span>Output appears here after Run.</span></pre>`;
  return `<section class="lc-notebook-cell lc-code-cell" data-code-cell="${escapeAttr(key)}">
    <header class="lc-cell-head"><span class="lc-cell-tag">CODE CELL · ${escapeHtml(block.language || 'code')}</span><strong>${escapeHtml(block.label || 'Teaching code')}</strong><span class="v13-badge badge-yellow">${escapeHtml(block.safety || 'Controlled demo')}</span></header>
    <div class="lc-code-editor"><pre class="lc-code-gutter" data-code-gutter>${Array.from({ length: lines }, (_, index) => index + 1).join('\n')}</pre><textarea spellcheck="false" data-code-input data-cell="${escapeAttr(key)}" data-default-code="${escapeAttr(block.code || '')}" aria-label="Editable teaching code">${escapeHtml(value.code || '')}</textarea></div>
    <div class="lc-cell-actions"><button type="button" class="v13-btn v13-btn--primary" data-action="code-run" data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">▶ Run</button><button type="button" class="v13-btn v13-btn--ghost" data-action="code-reset" data-cell="${escapeAttr(key)}">Reset</button><span class="lc-run-status">${value.status === 'running' ? 'Running…' : value.status === 'ok' ? 'Completed' : value.status === 'error' ? 'Error' : 'Ready'}</span></div>
    ${output}
  </section>`;
}

function renderPdfCell(block, state, lessonId) {
  const { key, value } = cellState(state, lessonId, block.id, { name: '', page: 1, zoom: 100, note: '', search: '' });
  const durable = value.storageState === 'durable-owner-stored';
  return `<section class="lc-notebook-cell lc-pdf-cell" data-pdf-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">
    <header class="lc-cell-head"><span class="lc-cell-tag">PDF SOURCE CELL</span><strong>${escapeHtml(block.label || 'PDF handout')}</strong><span class="v13-badge ${durable ? 'badge-green' : 'badge-blue'}">${durable ? 'Owner-stored · UOS inbox linked' : value.storageState === 'uploading-to-owner' ? 'Uploading to owner…' : value.storageState === 'owner-upload-failed' ? 'Upload failed · local preview only' : 'Session local · not uploaded'}</span></header>
    <div class="lc-pdf-toolbar">
      <label class="v13-btn v13-btn--soft v13-file-btn">Choose PDF<input type="file" accept="application/pdf" data-pdf-input data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}"></label>
      <span class="lc-pdf-name" data-pdf-name>${value.name ? escapeHtml(value.name) : 'No local PDF selected'}</span>
      <button type="button" class="v13-btn v13-btn--ghost" data-action="pdf-page" data-delta="-1" data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">‹ Prev</button>
      <span>Page <b data-pdf-page>${value.page || 1}</b></span>
      <button type="button" class="v13-btn v13-btn--ghost" data-action="pdf-page" data-delta="1" data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">Next ›</button>
      <button type="button" class="v13-btn v13-btn--ghost" data-action="pdf-zoom" data-delta="-25" data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">−</button>
      <span><b data-pdf-zoom>${value.zoom || 100}</b>%</span>
      <button type="button" class="v13-btn v13-btn--ghost" data-action="pdf-zoom" data-delta="25" data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">+</button>
    </div>
    <div class="lc-pdf-search"><input data-pdf-search data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}" value="${escapeAttr(value.search || '')}" placeholder="Find in source…"><button type="button" class="v13-btn v13-btn--ghost" data-action="pdf-search" data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}">Search</button><span>${escapeHtml(block.locator || 'Source locator unavailable until a PDF is loaded')}</span></div>
    <div class="lc-pdf-body">
      <div class="lc-pdf-frame-wrap"><iframe title="Local PDF source" data-pdf-frame data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}"></iframe><div class="lc-pdf-empty" data-pdf-empty>${value.name ? 'Preparing local PDF preview…' : 'Choose a local PDF to read it beside this lesson. File bytes never leave this browser.'}</div></div>
      <aside class="lc-pdf-notes"><h4>Annotation / locator note</h4><textarea data-pdf-note data-cell="${escapeAttr(key)}" data-lesson="${escapeAttr(lessonId)}" placeholder="Example: p. 2 · definition of local rotation — compare with Step 1.">${escapeHtml(value.note || '')}</textarea><small>Browser-local demo. Real PDF text extraction / durable annotations need a PDF owner adapter.</small></aside>
    </div>
  </section>`;
}

function renderBlock(block, state, courseId, lessonId, stepIndex) {
  switch (block.type) {
    case 'explanation': return renderExplanation(block);
    case 'key_idea': return renderKeyIdea(block);
    case 'source_excerpt': return renderSourceExcerpt(block);
    case 'summary': return renderSummary(block);
    case 'math_derivation': return renderMathDerivation(block, state, lessonId);
    case 'interactive_visual': return renderInteractiveVisual(block, state, lessonId);
    case 'worked_example': return renderWorkedExample(block, state, lessonId);
    case 'checkpoint': return renderCheckpoint(block, state, courseId, lessonId, stepIndex);
    case 'code_cell': return renderCodeCell(block, state, lessonId);
    case 'pdf_source': return renderPdfCell(block, state, lessonId);
    default: return renderExplanation({ paragraphs: [`Unsupported cell type: ${block.type}`] });
  }
}

function lessonCheckpointQuestions(lesson) {
  const found = [];
  for (const step of lesson.steps || []) {
    for (const block of step.blocks || []) {
      if (block.type === 'checkpoint' && !found.some((q) => q.id === block.id)) found.push(block);
    }
  }
  const fallback = [
    {
      id: 'q_goal_fallback', concept: 'Lesson objective',
      question: 'Which statement best reflects the lesson objective?',
      options: [{ id: 'explain', label: 'Explain and apply the concept using evidence' }, { id: 'skim', label: 'Only skim the page without checking understanding' }],
      answer: 'explain', feedback: { explain: 'Correct. The lesson targets usable understanding.', skim: 'Viewing alone is only Viewed progress, not demonstrated understanding.' },
    },
    {
      id: 'q_evidence_fallback', concept: 'Evidence distinction',
      question: 'Which item is objective learning evidence?',
      options: [{ id: 'attempt', label: 'A scored checkpoint attempt' }, { id: 'time', label: 'Time spent with the page open' }],
      answer: 'attempt', feedback: { attempt: 'Correct. Attempts and tests can demonstrate understanding.', time: 'Viewing time does not establish mastery.' },
    },
    {
      id: 'q_review_fallback', concept: 'Review behavior',
      question: 'What should happen after a wrong answer?',
      options: [{ id: 'review', label: 'Show feedback, keep the attempt and offer retry' }, { id: 'erase', label: 'Erase the attempt and mark mastered' }],
      answer: 'review', feedback: { review: 'Correct. Feedback and retry preserve evidence.', erase: 'Evidence must remain auditable; mastery cannot replace the attempt.' },
    },
  ];
  for (const q of fallback) if (found.length < 3 && !found.some((item) => item.id === q.id)) found.push(q);
  return found.slice(0, 3);
}

function renderLessonCheckpoint(course, lesson, state) {
  const key = `${course.id}:${lesson.id}`;
  const cp = state.learning.checkpoints[key] || { attempts: [], lastResult: null, weakConcepts: [] };
  const questions = lessonCheckpointQuestions(lesson);
  const last = cp.lastResult;
  return `<section class="lc-lesson-checkpoint" data-lesson-checkpoint>
    <header><span class="lc-cell-tag">LESSON CHECKPOINT</span><h3>Check your understanding</h3><p>${questions.length} questions tied to “${escapeHtml(lesson.title)}”. Feedback is option-specific and attempts stay visible.</p></header>
    ${questions.map((question, qi) => {
      const chosen = last?.answers?.[question.id]?.selected || '';
      const result = last?.answers?.[question.id];
      return `<fieldset class="lc-lesson-question" data-lesson-question="${escapeAttr(question.id)}">
        <legend><span>${qi + 1}.</span> ${escapeHtml(question.question)}</legend>
        <div class="lc-options">${question.options.map((option) => `<label class="lc-option${chosen === option.id ? ' is-selected' : ''}${last && option.id === question.answer ? ' is-answer' : ''}${last && chosen === option.id && !result?.correct ? ' is-picked-wrong' : ''}"><input type="radio" name="lesson_cp_${qi}" value="${escapeAttr(option.id)}" data-correct="${escapeAttr(question.answer)}" data-question="${escapeAttr(question.id)}" data-concept="${escapeAttr(question.concept || 'Concept')}" ${chosen === option.id ? 'checked' : ''} ${last ? 'disabled' : ''}><span>${escapeHtml(option.label)}</span></label>`).join('')}</div>
        ${last ? `<div class="lc-feedback" role="status"><strong>${result?.correct ? 'Correct' : 'Needs review'}</strong><span>${escapeHtml(question.feedback?.[chosen] || '')}</span></div>` : ''}
      </fieldset>`;
    }).join('')}
    <div class="lc-checkpoint-summary">${last ? `<div class="lc-score-card"><strong>${last.score} / ${questions.length}</strong><span>${last.score === questions.length ? 'Demonstrated' : 'Not fully demonstrated yet'}</span></div><div class="lc-diagnosis"><b>${last.weakConcepts.length ? 'Weak points to revisit' : 'All concepts demonstrated'}</b><p>${last.weakConcepts.length ? escapeHtml(last.weakConcepts.join(' · ')) : 'Keep the evidence and review later if needed.'}</p><small>Attempts: ${cp.attempts.length} · mastery is evidence-based, not inferred from viewing time.</small></div><button type="button" class="v13-btn v13-btn--soft" data-action="lesson-checkpoint-retry">Retry checkpoint</button>` : '<button type="button" class="v13-btn v13-btn--primary" data-action="lesson-checkpoint-submit">Submit 3-question check</button>'}</div>
  </section>`;
}

function progressCard(course, lesson, step, state, stepIndex) {
  const steps = lesson.steps || [];
  const progress = steps.map((item, index) => state.learning.stepProgress[`${course.id}:${lesson.id}:${index}`] || {});
  const practiced = progress.filter((p) => p.practiced).length;
  const demonstrated = progress.filter((p) => p.demonstrated).length;
  const cp = state.learning.checkpoints[`${course.id}:${lesson.id}`] || { best: null, weakConcepts: [] };
  return `<section class="lc-tutor-card lc-progress-card">
    <div class="lc-progress-ring" style="--p:${Math.round(progress.filter((p) => p.viewed).length / Math.max(1, steps.length) * 100)}"><b>${Math.round(progress.filter((p) => p.viewed).length / Math.max(1, steps.length) * 100)}%</b><span>viewed</span></div>
    <div class="lc-progress-list"><p><span class="green-dot"></span> Viewed ${progress.filter((p) => p.viewed).length}/${steps.length}</p><p><span class="blue-dot"></span> Practiced ${practiced}</p><p><span class="yellow-dot"></span> Demonstrated ${demonstrated}</p><p><span class="pending-dot"></span> Needs review ${cp.weakConcepts.length}</p></div>
  </section>`;
}

function tutorResponse(prompt, step, state) {
  const title = step?.title || 'this step';
  if (prompt === 'Explain this concept') return `In ${title}, focus on the geometric meaning first: divergence is outward/inward flow, curl is circulation. The formula only measures those two behaviors.`;
  if (prompt === 'Give more examples') return 'Imagine a sprinkler (outward flow, positive divergence), a drain (negative divergence), and water swirling around a drain (curl). A field can have both at once.';
  if (prompt === 'Help with this exercise') return 'For the selected question, test each option against what the arrows do around one point. Outward → source; inward → sink; rotation → curl.';
  return `Summary: ${title} connects the worked explanation, the visible example and the checkpoint. Use the controls to compare the two behaviors before continuing.`;
}

export function renderLearningCanvas(state, route) {
  const requestedCourse = route.query.course || state.learning.lastPosition?.courseId || 'course_calc';
  const course = courseById(state, requestedCourse) || Object.values(state.learning.courses)[0];
  const requestedLesson = route.query.lesson || state.learning.lastPosition?.lessonId || course.modules[0].units[0].lessons[0].id;
  const found = lessonById(course, requestedLesson) || lessonById(course, course.modules[0].units[0].lessons[0].id);
  const { lesson, module } = found;
  const stepIndex = Math.max(0, Math.min(lesson.steps.length - 1, Number(route.query.step ?? state.learning.lastPosition?.stepIndex ?? 0) || 0));
  const step = lesson.steps[stepIndex];
  const isLast = stepIndex === lesson.steps.length - 1;
  const tutorReply = state.runtime?.tutorReply?.lessonId === lesson.id ? state.runtime.tutorReply : null;
  const outline = course.modules.map((mod) => `
    <section class="lc-outline-module">
      <button type="button" class="lc-outline-module-head" data-action="toggle-outline-module" aria-expanded="true"><span>⌄</span><b>${escapeHtml(mod.title)}</b></button>
      ${mod.units.map((unit) => `<div class="lc-outline-unit"><div class="lc-outline-unit-title">${escapeHtml(unit.title)}</div>${unit.lessons.map((item) => {
        const done = item.seededProgress === 100 || state.learning.checkpoints[`${course.id}:${item.id}`]?.best === 3;
        const active = item.id === lesson.id;
        const firstStep = item.steps?.[0]?.id || '';
        return `<div class="lc-outline-lesson${active ? ' is-active' : ''}"><a href="#/learning/canvas?course=${encodeURIComponent(course.id)}&lesson=${encodeURIComponent(item.id)}&step=0"><span class="lc-outline-status ${done ? 'is-done' : active ? 'is-current' : ''}">${done ? '✓' : active ? '◉' : '○'}</span><span>${escapeHtml(item.title.replace(/^\d+(\.\d+)?\s*/, ''))}</span></a>${active ? `<div class="lc-outline-steps">${item.steps.map((sub, index) => {
          const sp = state.learning.stepProgress[`${course.id}:${item.id}:${index}`] || {};
          return `<button type="button" class="${index === stepIndex ? 'is-current' : ''}" data-action="go-step" data-course="${escapeAttr(course.id)}" data-lesson="${escapeAttr(item.id)}" data-index="${index}"><i class="${sp.demonstrated ? 'done' : sp.practiced ? 'practiced' : sp.viewed ? 'viewed' : ''}"></i><span>${escapeHtml(sub.title.replace(/^Step\s+\d+:\s*/i, ''))}</span></button>`;
        }).join('')}</div>` : ''}</div>`;
      }).join('')}</div>`).join('')}
    </section>`).join('');
  const prevDisabled = stepIndex === 0;
  const nextDisabled = stepIndex >= lesson.steps.length - 1;
  return `<div class="lc-shell" data-course="${escapeAttr(course.id)}" data-lesson="${escapeAttr(lesson.id)}" data-step="${stepIndex}">
    <div class="lc-mobile-toolbar"><button type="button" class="v13-btn v13-btn--soft" data-action="toggle-drawer" data-drawer="outline">${icon('menu', 16)} Outline</button><span>${escapeHtml(step.title)}</span><button type="button" class="v13-btn v13-btn--soft" data-action="toggle-drawer" data-drawer="tutor">Tutor</button></div>
    <aside class="lc-outline" data-drawer-panel="outline" aria-label="Course outline">
      <a href="#/learning/courses/${escapeAttr(course.id)}" class="lc-back-link">← Back to Learning Center</a>
      <div class="lc-course-mini"><div class="lc-course-orb" aria-hidden="true"><span></span></div><div><b>${escapeHtml(course.title)}</b><small>${escapeHtml(course.subtitle)}</small></div></div>
      <div class="lc-outline-tabs"><button class="is-active">Course Outline</button><a href="#/learning/progress">My Progress</a></div>
      <div class="lc-outline-scroll">${outline}</div>
    </aside>
    <section class="lc-center" data-scroll-center>
      <header class="lc-lesson-toolbar">
        <div class="lc-crumb"><span class="lc-book-icon">▣</span><b>${escapeHtml(course.title.split(' ')[0])}</b><span>/</span><strong>${escapeHtml(lesson.title)}</strong></div>
        <div class="lc-toolbar-actions"><span class="lc-save-state"><i></i> Auto Saved · just now</span><button type="button" class="v13-btn v13-btn--soft" data-action="step-prev" ${prevDisabled ? 'disabled' : ''}>Previous</button><button type="button" class="v13-btn v13-btn--primary" data-action="step-next" ${nextDisabled ? 'disabled' : ''}>Next →</button></div>
      </header>
      <article class="lc-document">
        <div class="lc-document-context"><span>${escapeHtml(module.title)}</span><span class="v13-badge badge-blue">${escapeHtml(course.sourceMode === 'sample' ? 'Frontend demo · sample content' : course.sourceLabel)}</span></div>
        <header class="lc-document-title"><span class="lc-title-mark"></span><div><small>${escapeHtml(lesson.title)}</small><h1>${escapeHtml(step.title.replace(/^Step\s+\d+:\s*/i, ''))}</h1></div></header>
        <div class="lc-objectives">${(lesson.objectives || []).map((item) => `<span>${icon('check', 13)} ${escapeHtml(item)}</span>`).join('')}</div>
        ${step.blocks.map((block) => renderBlock(block, state, course.id, lesson.id, stepIndex)).join('')}
        ${isLast ? renderLessonCheckpoint(course, lesson, state) : `<div class="lc-next-step-card"><div><b>Continue when this idea feels clear</b><span>Step ${stepIndex + 1} of ${lesson.steps.length}: ${escapeHtml((lesson.steps[stepIndex + 1]?.title || '').replace(/^Step\s+\d+:\s*/i, ''))}</span></div><button type="button" class="v13-btn v13-btn--primary" data-action="step-next">Continue →</button></div>`}
        <footer class="lc-document-footer"><span>Source-aware learning canvas · local demo state persists in this browser</span><span>${stepIndex + 1} / ${lesson.steps.length}</span></footer>
      </article>
    </section>
    <aside class="lc-tutor" data-drawer-panel="tutor" aria-label="AI Tutor">
      <header class="lc-tutor-head"><div><span class="lc-ai-mark">✦</span><strong>AI Tutor</strong></div><span class="lc-online"><i></i>Online · demo</span></header>
      <div class="lc-tutor-message">${escapeHtml(tutorReply?.text || 'This lesson explores how arrows behave locally. Ask for a deeper explanation, another example, or help with this exercise.')}</div>
      <div class="lc-tutor-prompts">${['Explain this concept', 'Give more examples', 'Help with this exercise', 'Summarize this section'].map((prompt) => `<button type="button" data-action="tutor-prompt" data-prompt="${escapeAttr(prompt)}"><span>${prompt === 'Explain this concept' ? '◫' : prompt === 'Give more examples' ? '◇' : prompt === 'Help with this exercise' ? '✎' : '▤'}</span>${prompt}<i>›</i></button>`).join('')}</div>
      ${progressCard(course, lesson, step, state, stepIndex)}
      <div class="lc-tutor-input"><textarea data-tutor-input placeholder="Ask anything about this step…" aria-label="Ask tutor"></textarea><div><button type="button" aria-label="Attach context" data-action="tutor-attach">◎</button><button type="button" aria-label="Edit source" data-action="tutor-edit-source">✎</button><button type="button" class="lc-send" data-action="tutor-send">↑</button></div></div>
      <p class="lc-tutor-scope">Scope: current lesson + Step ${stepIndex + 1} · responses are deterministic frontend demo text</p>
    </aside>
  </div>`;
}

export function hydrateLearningCanvas(state, route) {
  const shell = document.querySelector('.lc-shell');
  if (!shell) return;
  const courseId = shell.dataset.course;
  const lessonId = shell.dataset.lesson;
  const stepIndex = Number(shell.dataset.step) || 0;
  recordStepViewed(state, courseId, lessonId, stepIndex);
  shell.querySelectorAll('[data-interactive-cell]').forEach((cell) => {
    updateInteractiveCell(shell, cell.dataset.interactiveCell, state);
  });
  // Restore runtime-only PDF object URLs and iframe page/zoom fragments.
  shell.querySelectorAll('[data-pdf-cell]').forEach((cell) => {
    const key = cell.dataset.pdfCell;
    const stored = state.learning.cellState[key] || {};
    const runtime = state.runtime?.pdfUrls?.[key]
      || (stored.materialId ? `/api/learning/materials/${encodeURIComponent(stored.materialId)}/file` : '');
    const frame = cell.querySelector('[data-pdf-frame]');
    const empty = cell.querySelector('[data-pdf-empty]');
    if (runtime && frame) {
      const page = Number(stored.page) || 1;
      const zoom = Number(stored.zoom) || 100;
      frame.src = `${runtime}#page=${page}&zoom=${zoom}`;
      frame.hidden = false;
      if (empty) empty.hidden = true;
    }
  });
  const center = shell.querySelector('[data-scroll-center]');
  const scrollKey = `${courseId}:${lessonId}:${stepIndex}`;
  if (center) {
    const saved = Number(state.learning.lastScroll?.[scrollKey] || 0);
    requestAnimationFrame(() => { center.scrollTop = saved; });
    center.addEventListener('scroll', () => {
      state.learning.lastScroll[scrollKey] = center.scrollTop;
    }, { passive: true });
  }
}

export function currentLessonContext(state, route) {
  const courseId = route.query.course || state.learning.lastPosition?.courseId || 'course_calc';
  const course = courseById(state, courseId) || Object.values(state.learning.courses)[0];
  const lessonId = route.query.lesson || state.learning.lastPosition?.lessonId || course.modules[0].units[0].lessons[0].id;
  const found = lessonById(course, lessonId) || lessonById(course, course.modules[0].units[0].lessons[0].id);
  const stepIndex = Math.max(0, Math.min(found.lesson.steps.length - 1, Number(route.query.step ?? state.learning.lastPosition?.stepIndex ?? 0) || 0));
  return { course, lesson: found.lesson, module: found.module, unit: found.unit, step: found.lesson.steps[stepIndex], stepIndex };
}

export function submitCheckpoint(state, context, cellKey) {
  const { course, lesson, stepIndex } = context;
  const cell = document.querySelector(`[data-checkpoint-cell="${cssEscape(cellKey)}"]`);
  const selected = cell?.querySelector('input[type="radio"]:checked')?.value || '';
  if (!selected) return { ok: false, error: 'Choose an answer first.' };
  const block = lesson.steps[stepIndex].blocks.find((item) => cellKey === `${lesson.id}:${item.id}`);
  const evaluation = evaluateOption(block, selected);
  const existing = state.learning.cellState[cellKey] || {};
  setCellState(state, cellKey, { selected, submitted: true, correct: evaluation.correct, feedback: evaluation.feedback, attempts: (existing.attempts || 0) + 1, hint: existing.hint || false });
  recordAttempt(state, { kind: 'checkpoint', courseId: course.id, lessonId: lesson.id, stepIndex, blockId: block.id, selected, correct: evaluation.correct, concept: block.concept || 'Concept check', hint: Boolean(existing.hint) });
  markStepEvidence(state, course.id, lesson.id, stepIndex, { practiced: true, demonstrated: evaluation.correct, needsReview: !evaluation.correct });
  return { ok: true, ...evaluation };
}

export function submitLessonCheckpoint(state, context) {
  const { course, lesson, stepIndex } = context;
  const questions = lessonCheckpointQuestions(lesson);
  const answers = {};
  let score = 0;
  const weakConcepts = [];
  for (const question of questions) {
    const input = document.querySelector(`input[data-question="${cssEscape(question.id)}"]:checked`);
    const selected = input?.value || '';
    const evaluation = evaluateOption(question, selected);
    answers[question.id] = { selected, correct: evaluation.correct, feedback: evaluation.feedback };
    if (evaluation.correct) score += 1; else weakConcepts.push(question.concept || 'Concept');
  }
  if (Object.values(answers).some((answer) => !answer.selected)) return { ok: false, error: 'Answer all three checkpoint questions first.' };
  const key = `${course.id}:${lesson.id}`;
  const cp = state.learning.checkpoints[key] || { attempts: [], best: null, weakConcepts: [] };
  cp.lastResult = { score, answers, weakConcepts, submittedAt: new Date().toISOString() };
  cp.best = Math.max(cp.best ?? 0, score);
  cp.weakConcepts = weakConcepts;
  state.learning.checkpoints[key] = cp;
  recordAttempt(state, { kind: 'lesson_checkpoint', courseId: course.id, lessonId: lesson.id, stepIndex, selected: answers, correct: score, score, total: questions.length, weakConcepts });
  markStepEvidence(state, course.id, lesson.id, stepIndex, { practiced: true, demonstrated: score === questions.length, needsReview: score < questions.length });
  return { ok: true, score, total: questions.length };
}

export function runCellCode(state, cellKey) {
  const cell = [...document.querySelectorAll('[data-code-cell]')].find((node) => node.dataset.codeCell === cellKey);
  const textarea = cell?.querySelector('[data-code-input]');
  const code = textarea?.value || state.learning.cellState[cellKey]?.code || '';
  setCellState(state, cellKey, { code, status: 'running', output: null, error: null });
  return runControlledCode(code);
}

export function getTutorReply(prompt, context, state) {
  const reply = { text: tutorResponse(prompt, context.step, state), prompt, lessonId: context.lesson.id, stepIndex: context.stepIndex, at: new Date().toISOString() };
  state.runtime.tutorReply = reply;
  return reply;
}

export function updateDerivationDom(key, revealed) {
  const root = document.querySelector(`[data-derivation-cell="${cssEscape(key)}"]`);
  if (!root) return;
  root.querySelectorAll('[data-derivation-line]').forEach((line, index) => line.classList.toggle('is-hidden', index >= revealed));
}

export function updateWorkedDom(key, revealed) {
  const root = document.querySelector(`[data-worked-cell="${cssEscape(key)}"]`);
  if (!root) return;
  root.querySelectorAll('[data-worked-line]').forEach((line, index) => line.classList.toggle('is-hidden', index >= revealed));
}

export function updateCodeGutter(textarea) {
  const cell = textarea.closest('[data-code-cell]');
  const gutter = cell?.querySelector('[data-code-gutter]');
  if (gutter) gutter.textContent = Array.from({ length: String(textarea.value || '').split('\n').length }, (_, i) => i + 1).join('\n');
}

