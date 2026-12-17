import { $, api, button, element, field, human, message, modal, notice, select } from './ui.js';

function input(value, placeholder = '') {
  const el = element('input', '');
  el.value = value || '';
  el.placeholder = placeholder;
  return el;
}

function check(text, checked) {
  const el = input();
  el.type = 'checkbox';
  el.checked = checked;
  const label = element('label', 'inline', el, text);
  return {el, label};
}

function fileInput(files, value, raster) {
  const filtered = files.filter(file => raster ? /\.tiff?$/i.test(file) : /\.shp$/i.test(file));
  const external = value && !filtered.includes(value);
  const picker = select([['', 'None'], ...filtered.map(f => [f, f]), ['custom', 'Enter file path…']],
    external ? 'custom' : value || '');
  const path = input(external ? value : '', raster ? 'Absolute .tif path' : 'Absolute .shp path');
  const update = () => path.hidden = picker.value !== 'custom';
  update();
  picker.onchange = update;
  return {node: element('div', 'file', picker, path),
    read: () => picker.value === 'custom' ? path.value.trim() : picker.value};
}

function vectorInput(files, label, initial) {
  const file = fileInput(files, initial?.path, false);
  const projection = input(initial?.crs, 'From .prj or WGS 84');
  const encoding = input(initial?.encoding, 'From .cpg or UTF-8');
  const advanced = element('details', '', element('summary', '', 'Fields & coordinates'),
    element('div', 'pair', field('CRS override', projection), field('Encoding', encoding)));
  const info = message('');
  const mapping = element('div', 'mapping');
  const node = element('section', 'source', field(label, file.node), info, advanced);
  advanced.append(mapping);
  const source = () => ({path: file.read(), crs: projection.value.trim(), encoding: encoding.value.trim()});
  let fields = [];
  let pending;
  let version = 0;
  async function inspect() {
    const token = ++version;
    const request = source();
    fields = [];
    info.replaceChildren();
    mapping.replaceChildren();
    advanced.hidden = !request.path;
    if (!request.path) return;
    info.textContent = 'Reading…';
    try {
      const data = await api('/api/inspect', request);
      if (token !== version) return;
      info.textContent = [data.count + (data.polygon ? ' polygons' : ' point records'), ...data.warnings].join(' · ');
      if (!data.fields.length) return;
      const choices = data.fields.map(name => [name, human(name) + '  ·  ' + (data.sample[name] ?? '—')]);
      const same = initial?.path === request.path;
      const key = select([['', 'Spatial match'], ...choices], same ? initial.key : '');
      const values = same ? initial.values ?? data.values : data.values;
      const metric = i => select([['', 'None'], ...choices], values[i] || '');
      fields = [key, metric(0), metric(1)];
      mapping.append(field('Shared plot ID', key),
        element('div', 'pair', field('VARI 1', fields[1]), field('VARI 2', fields[2])));
    } catch (e) {
      if (token === version) info.textContent = e.message;
    }
  }
  for (const control of [file.node, projection, encoding]) {
    control.addEventListener('change', () => pending = inspect());
  }
  pending = inspect();
  return {node, read: async () => {
    await pending;
    if (!file.read()) return null;
    return {...source(), key: fields[0]?.value || '',
      values: fields.length ? fields.slice(1).map(f => f.value).filter(Boolean) : null};
  }};
}

export async function openDialog() {
  const {body, foot, dialog, error} = modal('Open survey');
  try {
    const {options, files, error: startup} = await api('/api/project');
    const title = input(options.title);
    const photo = fileInput(files, options.ortho, true);
    const mask = check('Hide white image margins', options.mask);
    const land = vectorInput(files, 'Farmer’s land', options.land);
    const trial = vectorInput(files, 'Trial or VARI', options.trial);
    const vari = vectorInput(files, 'VARI analysis', options.vari);
    const extra = element('details', 'source', element('summary', '', 'Separate VARI layer'), vari.node);
    extra.open = Boolean(options.vari);
    body.append(field('Survey name', title), element('section', 'source', field('Orthophoto', photo.node), mask.label),
      land.node, trial.node, extra);
    error.textContent = startup;
    const open = button('Open survey', async () => {
      open.disabled = true;
      error.textContent = '';
      try {
        const [a, b, c] = await Promise.all([land.read(), trial.read(), vari.read()]);
        await api('/api/project', {title: title.value, ortho: photo.read(), mask: mask.el.checked,
          land: a, trial: b, vari: c});
        location.reload();
      } catch (e) {
        error.textContent = e.message;
        open.disabled = false;
      }
    }, 'primary');
    foot.append(button('Cancel', () => dialog.close()), open);
  } catch (e) {
    error.textContent = e.message;
  }
}

function size(bytes) {
  return (bytes / 1e6).toFixed(1) + ' MB';
}

function exportRow(layer) {
  const include = check(layer.name, true);
  const row = element('section', 'source', include.label);
  const checks = new Map();
  if (layer.features) {
    const summary = layer.features.length + ' records' + (layer.outside ? ' · ' + layer.outside + ' outside orthophoto' : '');
    row.append(message(summary));
    if (layer.fields.length) {
      const details = element('details', '', element('summary', '', 'Included attributes'));
      for (const name of layer.fields) {
        const control = check(human(name), true);
        details.append(control.label);
        checks.set(name, control.el);
      }
      row.append(details);
      include.el.onchange = () => details.hidden = !include.el.checked;
    }
  }
  return {row, save: () => {
    if (!include.el.checked) return null;
    return {visible: layer.visible, opacity: layer.opacity, metric: layer.metric || '',
      fields: [...checks.keys()].filter(k => checks.get(k).checked)};
  }};
}

export async function exportDialog(cfg, layers) {
  const {dialog, body, foot, error} = modal('Export viewer');
  const title = input(cfg.title);
  const levels = ['Standard', 'High', 'Full'];
  const quality = select(levels.map(x => [x, x]));
  const choices = layers.map(exportRow);
  const qualityField = field('Image quality', quality);
  const update = () => qualityField.hidden = !cfg.image || !choices[0].save();
  choices[0].row.addEventListener('change', update);
  update();
  body.append(field('Viewer name', title), qualityField, element('h4', '', 'Included layers'),
    ...choices.map(c => c.row), message('Included records are available in the shared viewer, even when hidden.'));
  const start = button('Export', async () => {
    const included = {};
    choices.forEach((choice, i) => {
      const settings = choice.save();
      if (settings) included[layers[i].role] = settings;
    });
    start.disabled = true;
    try {
      const job = await api('/api/export', {title: title.value, revision: cfg.revision, preset: quality.value, layers: included});
      progress(job);
    } catch (e) {
      error.textContent = e.message;
      start.disabled = false;
    }
  }, 'primary', 'download');
  foot.append(button('Cancel', () => dialog.close()), start);
  try {
    const job = await api('/api/export/status');
    if (!body.isConnected || !dialog.open) return;
    if (job.state === 'running') return progress(job);
    if (job.state === 'interrupted') body.append(message(job.error));
    if (cfg.image) {
      const sizes = await api('/api/export/estimate');
      levels.forEach((level, i) => quality.options[i].text = level + ' · about ' + size(sizes[level]));
    }
  } catch (e) {
    error.textContent = e.message;
  }
}

async function progress(job) {
  const {dialog, body, foot, error} = modal('Export viewer');
  const bar = element('progress', '');
  const status = element('strong', '');
  const cancel = button('Cancel export', async () => {
    try {
      await api('/api/export/' + job.id + '/cancel', {});
      cancel.disabled = true;
    } catch (e) {
      error.textContent = e.message;
    }
  });
  body.append(status, bar);
  foot.append(cancel);
  while (job.state === 'running') {
    status.textContent = job.phase;
    if (job.total) {
      bar.max = job.total;
      bar.value = job.done;
      status.textContent += ' · ' + Math.round(job.done / job.total * 100) + '%';
    }
    await new Promise(resolve => setTimeout(resolve, 750));
    if (!dialog.open || !body.isConnected) return;
    try {
      job = await api('/api/export/status');
    } catch (e) {
      error.textContent = e.message;
      return;
    }
  }
  if (job.state === 'done') {
    body.replaceChildren(element('h2', '', 'Export complete · ' + size(job.size)), element('code', '', job.path));
    if (job.total) body.append(message('Use an HTTP host with byte-range support.'));
  } else body.replaceChildren(message(job.error || 'Export cancelled'));
  foot.replaceChildren(button('Done', () => dialog.close(), 'primary'));
}

export async function resumeExport() {
  try {
    const job = await api('/api/export/status');
    if (job.state === 'running' && !$('dialog').open) progress(job);
  } catch (e) {
    notice(e.message);
  }
}
