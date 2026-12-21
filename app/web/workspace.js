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

function fileInput(label, type) {
  const path = input('', 'Paste path or browse');
  path.setAttribute('aria-label', label);
  path.autocomplete = 'off';
  const error = message('');
  const browse = button('Browse', async () => {
    browse.disabled = true;
    error.textContent = '';
    try {
      const result = await api('/api/browse/' + type, {});
      if (result.path) {
        path.value = result.path;
        path.dispatchEvent(new Event('change', {bubbles: true}));
      }
    } catch (e) {
      error.textContent = e.message;
    } finally {
      browse.disabled = false;
    }
  });
  browse.setAttribute('aria-label', 'Browse for ' + label);
  path.oninput = () => error.textContent = '';
  const node = element('div', 'field', label, element('div', 'file-path', path, browse), error);
  return {node, read: () => path.value.trim(), set: value => path.value = value || ''};
}

function vectorInput(label, hint) {
  const file = fileInput('Geometry (.shp)', 'shp');
  const table = fileInput('Attributes (.dbf)', 'dbf');
  const prj = fileInput('Projection (.prj)', 'prj');
  const cpg = fileInput('Text encoding (.cpg)', 'cpg');
  const projection = input('', 'WGS 84 if omitted');
  const encoding = input('', 'UTF-8 if omitted');
  const advanced = element('details', '', element('summary', '', 'Fields & coordinates'),
    element('div', 'pair', field('CRS override', projection), field('Encoding override', encoding)));
  const info = message('');
  const mapping = element('div', 'mapping');
  const heading = element('div', 'input-heading', element('strong', '', label), message(hint));
  const node = element('section', 'source', heading,
    element('div', 'pair', file.node, table.node, prj.node, cpg.node), info, advanced);
  advanced.append(mapping);
  const source = () => ({path: file.read(), dbf: table.read(), prj: prj.read(), cpg: cpg.read(),
    crs: projection.value.trim(), encoding: encoding.value.trim()});
  let fields = [];
  let saved = null;
  let pending;
  let version = 0;
  async function inspect() {
    const token = ++version;
    const request = source();
    if (fields.length) {
      saved = {key: fields[0].value, values: fields.slice(1).map(field => field.value)};
    }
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
      if (data.companions?.length) info.textContent += ' · Using ' + data.companions.join(' and ');
      if (!data.fields.length) return;
      const choices = data.fields.map(name => [name, human(name) + '  ·  ' + (data.sample[name] ?? '—')]);
      const key = select([['', 'Spatial match'], ...choices]);
      const metric = i => select([['', 'None'], ...choices], data.values[i] || '');
      fields = [key, metric(0), metric(1)];
      if (saved) {
        if (fields[0].querySelector(`option[value="${CSS.escape(saved.key || '')}"]`)) key.value = saved.key || '';
        if (saved.values) [1, 2].forEach(i => fields[i].value = saved.values[i - 1] || '');
        saved = null;
      }
      mapping.append(field('Shared plot ID', key),
        element('div', 'pair', field('VARI 1', fields[1]), field('VARI 2', fields[2])));
    } catch (e) {
      if (token === version) info.textContent = e.message;
    }
  }
  for (const control of [file.node, table.node, prj.node, cpg.node, projection, encoding]) {
    control.addEventListener('change', () => pending = inspect());
  }
  advanced.hidden = true;
  function set(source) {
    if (!source) return;
    file.set(source.path); table.set(source.dbf); prj.set(source.prj); cpg.set(source.cpg);
    projection.value = source.crs || '';
    encoding.value = source.encoding || '';
    saved = source;
    pending = inspect();
  }
  return {node, set, read: async () => {
    await pending;
    if (!file.read() && (table.read() || prj.read() || cpg.read())) throw Error(label + ' · Choose a SHP file.');
    if (cpg.read() && !table.read()) throw Error(label + ' · Choose a DBF for the CPG file.');
    if (!file.read()) return null;
    return {...source(), key: fields[0]?.value || '',
      values: fields.length ? fields.slice(1).map(f => f.value).filter(Boolean) : null};
  }};
}

function fileGuide() {
  const guide = element('details', 'file-guide', element('summary', '', 'Which files do I need?'));
  const row = (title, description) => element('div', '', element('strong', '', title), ' ', description);
  guide.append(
    element('div', '', 'Start with one map layer, such as plot boundaries or an orthophoto. Add only the files you need below.'),
    element('div', '', 'Browse for each file on this computer or paste its path. Relative paths start in data/.'),
    row('Clickable plots', 'Choose a polygon .shp under Farmer boundaries. Its .dbf is optional for outlines.'),
    row('Farmer details', 'Use the boundary .dbf if it contains the details. Otherwise add a farmer point .shp and its .dbf.'),
    row('Aerial background', 'Choose a georeferenced 8-bit RGB orthophoto (.tif or .tiff).'),
    row('Whole-plot VARI', 'Combine plot boundaries with a single-band numeric VARI GeoTIFF, or calculate VARI from the RGB orthophoto.'),
    row('Point readings', 'For individual samples, choose a point .shp and .dbf, then select the reading under Fields & coordinates.'),
    row('Optional files', 'Select a .prj for coordinates and a .cpg for DBF encoding. Defaults are WGS 84 and UTF-8. The DBF must follow the SHP record order.'),
  );
  return guide;
}

function when(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}) : '';
}

async function showSurvey(id) {
  const result = await api('/api/surveys/' + id);
  return openDialog(result.options, id);
}

export async function startScreen(canClose = false) {
  const {surveys, active} = await api('/api/surveys');
  const {body, foot, dialog, error} = modal(surveys.length ? 'Open a survey' : 'Welcome to Vari Analysis');
  dialog.classList.add('start');
  if (!canClose) {
    dialog.querySelector('.heading button').hidden = true;
    dialog.oncancel = event => event.preventDefault();
  }
  const list = element('div', 'survey-list');
  if (!surveys.length) list.append(message('No saved surveys yet. Start a new survey and it will be saved here automatically.'));
  for (const entry of surveys) {
    const open = button('Open', async () => {
      error.textContent = '';
      open.disabled = true;
      try {
        await api('/api/surveys/' + entry.id + '/open', {});
        location.replace(location.pathname);
      } catch (e) {
        // A moved or changed file: show the saved form so the user can fix the path.
        await openDialog((await api('/api/surveys/' + entry.id)).options, entry.id, e.message);
      }
    }, 'primary');
    const edit = button('Edit files', () => showSurvey(entry.id).catch(e => error.textContent = e.message));
    const remove = button('Remove', async () => {
      if (remove.dataset.confirm !== 'yes') {
        remove.dataset.confirm = 'yes';
        remove.textContent = 'Confirm remove';
        return;
      }
      await api('/api/surveys/' + entry.id + '/remove', {});
      startScreen(canClose);
    }, 'text');
    remove.title = 'Forget this saved survey. Its files are not deleted.';
    const details = element('div', 'survey-entry-text',
      element('strong', '', entry.title || 'Survey', entry.id === active ? element('span', 'badge', 'Open now') : ''),
      message(entry.files.join(' · ')), message('Last opened ' + when(entry.opened)));
    list.append(element('div', 'survey-entry', details, element('div', 'survey-entry-actions', remove, edit, open)));
  }
  body.append(list);
  if (canClose) foot.append(button('Cancel', () => dialog.close()));
  foot.append(button('New survey', () => openDialog(), surveys.length ? '' : 'primary'));
}

export async function openDialog(options = null, id = '', problem = '') {
  const {body, foot, dialog, error} = modal(id ? 'Edit survey' : 'New survey');
  const title = input('', 'Survey name');
  dialog.classList.add('survey');
  const photo = fileInput('Orthophoto (.tif)', 'tif');
  const mask = check('Hide white image margins', false);
  const land = vectorInput('Farmer boundaries', 'Polygon SHP for clickable plots. DBF optional.');
  const farmers = vectorInput('Farmer information', 'Point SHP and DBF with farmer details. Needs Farmer boundaries to show on plots.');
  const vari = vectorInput('VARI observations', 'Map layer with readings in a separate popup.');
  const mode = select([['vector', 'Point or polygon data (.shp + .dbf)'],
    ['raster', 'VARI GeoTIFF'], ['rgb', 'Calculate from orthophoto'], ['none', 'None']],
    'none');
  const raster = fileInput('Single-band VARI (.tif)', 'tif');
  const hint = message('Add farmer boundaries for plot statistics. Analysis runs in the background.');
  mode.onchange = () => {
    vari.node.hidden = mode.value !== 'vector';
    raster.node.hidden = mode.value !== 'raster';
    hint.hidden = !['rgb', 'raster'].includes(mode.value);
  };
  if (options) {
    title.value = options.title || '';
    photo.set(options.ortho);
    mask.el.checked = !!options.mask;
    land.set(options.land);
    farmers.set(options.trial);
    vari.set(options.vari);
    mode.value = options.vari ? 'vector' : options.vari_raster ? 'raster' : options.vari_rgb ? 'rgb' : 'none';
    raster.set(options.vari_raster);
  }
  if (problem) error.textContent = problem;
  mode.onchange();
  body.append(fileGuide(), element('div', 'pair', field('Survey name', title),
    element('div', 'file', photo.node, mask.label)),
    message('Choose each file separately. Leave unused inputs blank. The survey is saved automatically when opened.'),
    land.node, farmers.node, element('section', 'source', field('VARI analysis', mode),
      raster.node, hint, vari.node));
  const open = button('Open survey', async () => {
    open.disabled = true;
    error.textContent = '';
    try {
      if (mode.value === 'raster' && !raster.read()) throw Error('Choose a VARI GeoTIFF.');
      const [boundaries, records, analysis] = await Promise.all([land.read(), farmers.read(),
        mode.value === 'vector' ? vari.read() : null]);
      await api('/api/project' + (id ? '?id=' + id : ''), {title: title.value, ortho: photo.read(), mask: mask.el.checked,
        land: boundaries, trial: records, vari: analysis,
        vari_rgb: mode.value === 'rgb', vari_raster: mode.value === 'raster' ? raster.read() : ''});
      location.replace(location.pathname);
    } catch (e) {
      error.textContent = e.message;
      open.disabled = false;
    }
  }, 'primary');
  foot.append(button('Back', () => startScreen(!!document.querySelector('#title')?.textContent)), open);
}

function size(bytes) {
  return (bytes / 1e6).toFixed(1) + ' MB';
}

function exportRow(layer) {
  const include = check(layer.name, true);
  const row = element('section', 'source', include.label);
  if (layer.role === 'analysis') row.append(message('Exports the current heatmap range and clipping. Include farmer boundaries for plot statistics.'));
  const checks = new Map();
  if (layer.features) {
    const outside = layer.role === 'vari' ? ' excluded outside orthophoto' : ' outside orthophoto';
    const summary = layer.features.length + ' records' + (layer.outside ? ' · ' + layer.outside + outside : '');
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
  return {row, restrictFields: () => {
    if (layer.recordsOnly) include.el.checked = false;
    for (const [name, checkbox] of checks) checkbox.checked = layer.values.includes(name);
    include.el.onchange?.();
  }, save: () => {
    if (!include.el.checked) return null;
    return {visible: layer.visible, opacity: layer.opacity, metric: layer.metric || '',
      limits: layer.limits, clip: layer.plotsOnly, mode: layer.mode,
      fields: [...checks.keys()].filter(k => checks.get(k).checked)};
  }};
}

export async function exportDialog(cfg, layers) {
  const {dialog, body, foot, error} = modal('Export viewer');
  const title = input(cfg.title);
  const levels = ['Standard', 'High', 'Full', 'Vercel'];
  const quality = select(levels.map(x => [x, x]));
  const choices = layers.map(exportRow);
  const qualityField = field('Export preset', quality);
  const warning = message('Vercel · Static tiles up to zoom 18. Farmer records and extra fields start unchecked. If included, only farmers linked to a plot are exported, without their GPS points. Review all data before publishing.');
  warning.hidden = true;
  quality.onchange = () => {
    warning.hidden = quality.value !== 'Vercel';
    if (!warning.hidden) choices.forEach(choice => choice.restrictFields());
  };
  body.append(field('Viewer name', title), qualityField, warning, element('h4', '', 'Included layers and records'),
    ...choices.map(c => c.row), message('Included records are available in the shared viewer, even when hidden.'));
  const start = button('Export', async () => {
    const included = {};
    choices.forEach((choice, i) => {
      const settings = choice.save();
      if (settings) included[layers[i].role] = settings;
    });
    if (!layers.some(layer => !layer.recordsOnly && included[layer.role])) {
      error.textContent = 'Include at least one map layer.';
      return;
    }
    start.disabled = true;
    try {
      const job = await api('/api/export', {title: title.value, revision: cfg.revision, preset: quality.value, layers: included});
      progress(job, quality.value);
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
    if (cfg.image || cfg.analysis) {
      const sizes = await api('/api/export/estimate');
      levels.forEach((level, i) => quality.options[i].text = level + ' · about ' + size(sizes[level]));
    }
  } catch (e) {
    error.textContent = e.message;
  }
}

async function progress(job, preset) {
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
    if (preset === 'Vercel' || job.path.includes('-vercel-')) body.append(message('Deploy this folder as a static Vercel site. Review config.json before sharing.'));
    else if (job.total) body.append(message('Use an HTTP host with byte-range support.'));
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
