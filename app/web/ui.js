export const $ = selector => document.querySelector(selector);
export const mobile = () => matchMedia('(max-width: 720px)').matches;

export function element(tag, cls, ...children) {
  const el = document.createElement(tag);
  el.className = cls;
  el.append(...children);
  return el;
}

export function icon(name) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  node.setAttribute('class', 'icon');
  node.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(node.namespaceURI, 'use');
  use.setAttribute('href', 'vendor/icons.svg#' + name);
  node.append(use);
  return node;
}

export function button(text, action, cls = '', glyph = '') {
  const el = element('button', cls);
  if (glyph) el.append(icon(glyph));
  if (cls.includes('square')) {
    el.title = text;
    el.setAttribute('aria-label', text);
  } else el.append(text);
  el.onclick = action;
  return el;
}

export function select(options, value) {
  const el = element('select', '');
  for (const [key, label] of options) el.add(new Option(label, key));
  if (value != null) el.value = value;
  return el;
}

export const field = (label, control) => element('label', 'field', label, control);
export const message = text => element('div', 'muted', text);
export const human = name => name === 'SAMPLE_1' ? 'Value' : name.replaceAll('_', ' ');
export const format = value => value == null || value === '' ? 'Unavailable' : value;

export function modal(title) {
  const dialog = $('dialog');
  dialog.classList.remove('survey', 'start');
  dialog.oncancel = null;
  const body = element('div', 'body');
  const foot = element('footer', '');
  const error = element('div', 'error');
  const close = button('Close', () => dialog.close(), 'square', 'x');
  dialog.replaceChildren(element('div', 'heading', element('h2', '', title), close), body, error, foot);
  if (!dialog.open) dialog.showModal();
  return {dialog, body, foot, error};
}

export async function api(url, payload) {
  const response = await fetch(url, payload === undefined ? {cache: 'no-cache'} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw Error(Array.isArray(error.detail) ? error.detail[0].msg : error.detail || response.statusText);
  }
  return response.json();
}

export function notice(text) {
  $('#notice').hidden = false;
  $('#notice').replaceChildren(text, button('Dismiss', () => $('#notice').hidden = true, 'square', 'x'));
}
