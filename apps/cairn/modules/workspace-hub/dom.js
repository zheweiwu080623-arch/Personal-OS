export function element(doc, tag, {
  className = '',
  text = '',
  attrs = {},
  dataset = {},
  type,
} = {}) {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = String(text);
  if (type) node.type = type;
  for (const [name, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null && value !== false) {
      node.setAttribute(name, value === true ? '' : String(value));
    }
  }
  for (const [name, value] of Object.entries(dataset)) {
    if (value !== undefined && value !== null) node.dataset[name] = String(value);
  }
  return node;
}

export function appendText(doc, root, text, className = '') {
  const node = element(doc, 'span', { text, className });
  root.append(node);
  return node;
}

export function badge(doc, value, kind = 'status') {
  return element(doc, 'span', {
    className: `wb-badge wb-badge--${kind} wb-badge--${String(value || 'unknown').replace(/[^A-Za-z0-9_-]/g, '-')}`,
    text: String(value || 'unknown'),
    dataset: { status: String(value || 'unknown') },
  });
}

export function button(doc, label, onClick, {
  className = '',
  disabled = false,
  title = '',
  dataset = {},
  type = 'button',
} = {}) {
  const node = element(doc, 'button', {
    className: `wb-button ${className}`.trim(),
    text: label,
    type,
    attrs: { disabled, title },
    dataset,
  });
  if (typeof onClick === 'function') node.addEventListener('click', onClick);
  return node;
}

export function section(doc, title, className = '') {
  const node = element(doc, 'section', { className: `wb-section ${className}`.trim() });
  node.append(element(doc, 'h3', { text: title, className: 'wb-section__title' }));
  return node;
}

export function formatTime(value) {
  if (!value) return 'not recorded';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

export function replaceMessage(doc, root, message, tone = 'neutral') {
  root.replaceChildren(element(doc, 'p', {
    className: `wb-message wb-message--${tone}`,
    text: message,
  }));
}
