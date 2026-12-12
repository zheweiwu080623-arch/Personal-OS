// Shared, sanitized Markdown + KaTeX renderer for every Learning surface.

const TOKEN_PREFIX = 'CAIRNRENDER';

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function dependencies() {
  return {
    marked: globalThis.marked,
    purify: globalThis.DOMPurify,
    katex: globalThis.katex,
  };
}

function normalizeEquationEnvironment(tex) {
  return tex
    .replace(/^\s*\\begin\{equation\*?\}\s*/, '')
    .replace(/\s*\\end\{equation\*?\}\s*$/, '');
}

function protectCode(source) {
  const values = new Map();
  let counter = 0;
  const token = (value, kind) => {
    const key = `${TOKEN_PREFIX}${kind}${counter++}X`;
    values.set(key, value);
    return key;
  };
  let text = source
    .replace(/```[\s\S]*?```|~~~[\s\S]*?~~~/g, (value) => token(value, 'FENCE'))
    .replace(/`[^`\n]+`/g, (value) => token(value.slice(1, -1), 'CODE'));
  return {
    text,
    restore(html) {
      let output = html;
      for (const [key, value] of values) {
        if (key.includes('FENCE')) {
          const language = value.match(/^[`~]{3,}\s*([A-Za-z0-9_+-]+)?/)?.[1] || '';
          const body = value.replace(/^[`~]{3,}[^\n]*\n?/, '').replace(/\n?[`~]{3,}$/, '');
          const block = `<pre><code${language ? ` class="language-${escapeHtml(language)}"` : ''}>${escapeHtml(body)}</code></pre>`;
          output = output.replace(`<p>${key}</p>`, block).replaceAll(key, block);
        } else {
          output = output.replaceAll(key, `<code>${escapeHtml(value)}</code>`);
        }
      }
      return output;
    },
  };
}

function renderMathSource(tex, displayMode, errors) {
  const katex = globalThis.katex;
  const normalized = normalizeEquationEnvironment(tex.trim());
  if (!normalized) return '';
  if (!katex?.renderToString) {
    errors.push('KaTeX runtime unavailable');
    return `<span class="lr-math-fallback">${escapeHtml(displayMode ? `$$${normalized}$$` : `$${normalized}$`)}</span>`;
  }
  try {
    return katex.renderToString(normalized, {
      displayMode,
      throwOnError: true,
      strict: 'ignore',
      trust: false,
      output: 'htmlAndMathml',
    });
  } catch (error) {
    errors.push(String(error?.message || error));
    return `<span class="lr-math-error" title="${escapeHtml(String(error?.message || error))}">${escapeHtml(displayMode ? `$$${normalized}$$` : `$${normalized}$`)}</span>`;
  }
}

function extractMath(source, errors) {
  const values = new Map();
  let counter = 0;
  const token = (tex, displayMode) => {
    const key = `${TOKEN_PREFIX}MATH${counter++}X`;
    values.set(key, renderMathSource(tex, displayMode, errors));
    return key;
  };
  let text = source;
  text = text.replace(/(?<!\\)\$\$([\s\S]+?)(?<!\\)\$\$/g, (_all, tex) => token(tex, true));
  text = text.replace(/(?<!\\)\\\[([\s\S]+?)(?<!\\)\\\]/g, (_all, tex) => token(tex, true));
  text = text.replace(/(?<!\\)\\\(([\s\S]+?)(?<!\\)\\\)/g, (_all, tex) => token(tex, false));
  text = text.replace(/(?<!\\)\$(?!\$)([^$\n]+?)(?<!\\)\$(?!\$)/g, (_all, tex) => token(tex, false));
  return {
    text,
    restore(html) {
      let output = html;
      for (const [key, value] of values) output = output.replaceAll(key, value);
      return output;
    },
  };
}

function fallbackMarkdown(source) {
  return String(source || '')
    .split(/\n{2,}/)
    .map((block) => `<p>${escapeHtml(block).replace(/\n/g, '<br>')}</p>`)
    .join('');
}

export function renderLearningMarkdown(source) {
  const deps = dependencies();
  if (!deps.marked || !deps.purify || !deps.katex) {
    return fallbackMarkdown(source);
  }
  const errors = [];
  const code = protectCode(String(source || ''));
  const math = extractMath(code.text, errors);
  const parse = typeof deps.marked.parse === 'function'
    ? deps.marked.parse.bind(deps.marked)
    : deps.marked;
  const raw = parse(math.text, {
    gfm: true,
    breaks: false,
    html: false,
    headerIds: false,
    mangle: false,
  });
  const clean = deps.purify.sanitize(raw, {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ['script', 'style', 'iframe', 'object', 'embed', 'form', 'input', 'button'],
    FORBID_ATTR: ['style'],
  });
  const restoredCode = code.restore(clean);
  const restoredMath = math.restore(restoredCode);
  return restoredMath.replace(
    /<a\s+([^>]*href=["']https?:\/\/[^>]+)>/gi,
    '<a $1 target="_blank" rel="noopener noreferrer">',
  );
}

export function renderLearningInline(source) {
  return renderLearningMarkdown(source).replace(/^<p>|<\/p>$/g, '');
}
