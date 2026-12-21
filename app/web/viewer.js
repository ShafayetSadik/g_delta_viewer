import { $, api, button, element, field, format, human, icon, message, mobile, notice, select } from './ui.js';
import { startScreen, exportDialog, resumeExport } from './workspace.js';

for (const el of document.querySelectorAll('[data-icon]')) el.replaceWith(icon(el.dataset.icon));

const themeButton = $('#theme');
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  themeButton.setAttribute('aria-pressed', dark);
  themeButton.title = dark ? 'Switch to light mode' : 'Switch to dark mode';
}
setTheme(document.documentElement.dataset.theme === 'dark');
themeButton.onclick = () => {
  setTheme(document.documentElement.dataset.theme !== 'dark');
  try {
    localStorage.setItem('vari-viewer-theme', document.documentElement.dataset.theme);
  } catch {
    // Keep switching available when storage is blocked.
  }
};

const layers = {};
const colors = {land: '#ffe178', trial: '#18c4ef', vari: '#9fe042'};
const names = {ortho: 'Orthophoto', land: 'Farmer’s land', trial: 'Farmer information', vari: 'VARI analysis', analysis: 'VARI analysis'};
let map, cfg, selected, home;
let currentHits = [];
const layerList = () => Object.values(layers);
const mapLayers = () => layerList().filter(layer => !layer.recordsOnly);
const feature = (role, id) => layers[role].index.get(id);
const title = f => f.label + ' ' + (f.attrs[layers[f.role].key] || '#' + (f.recordId ?? f.id))
  + (f.part ? ' · Point ' + f.part : '');
const fitPadding = () => mobile() ? {top: 85, right: 14, left: 14, bottom: 60}
  : {top: 30, right: 60, left: Math.min(270, innerWidth * 0.22), bottom: 54};

function fit(bounds, zoom = 21) {
  map.fitBounds(bounds, {padding: fitPadding(), maxZoom: zoom, duration: 450});
}

function prepare() {
  if (cfg.image) layers.ortho = {role: 'ortho', ...cfg.image};
  Object.assign(layers, cfg.layers);
  if (cfg.analysis) layers.analysis = {role: 'analysis', ...cfg.analysis};
  for (const layer of layerList()) {
    const key = layer.role;
    layer.name = key === 'trial' && layer.polygon ? 'Trial plots' : names[key];
    if (key === 'trial' && layer.values.length) layer.name += ' · VARI';
    layer.ids = [];
    layer.visible = true;
    layer.opacity = key === 'analysis' ? 0.75 : 1;
    Object.assign(layer, cfg.defaults?.[key]);
    layer.recordsOnly = key === 'trial' && !layer.polygon;
    if (layer.recordsOnly) layer.visible = false;
    if (!layer.features) continue;
    layer.metric ||= layer.values[0];
    layer.index = new Map();
    for (const f of layer.features) {
      f.role = key;
      f.links = {};
      f.label = {land: 'Plot', trial: 'Farmer', vari: 'VARI'}[key];
      layer.index.set(f.id, f);
    }
  }
  for (const [a, id, b, other, method] of cfg.links) {
    const left = feature(a, id), right = feature(b, other);
    (left.links[b] ||= []).push({record: right, method});
    (right.links[a] ||= []).push({record: left, method});
  }
  home = mapLayers()[0]?.bounds;
}

function setVisible(layer, visible) {
  layer.visible = visible;
  layer.toggle.setAttribute('aria-checked', visible);
  for (const id of layer.ids) {
    const active = visible && (layer.role !== 'analysis' || id === layer.mode);
    map.setLayoutProperty(id, 'visibility', active ? 'visible' : 'none');
  }
  if (!visible) updateSelection(layer);
}

function setOpacity(layer) {
  for (const id of layer.ids) {
    const type = map.getLayer(id).type;
    const opacity = type === 'fill' && id !== 'averages' ? (layer.metric ? 0.52 : 0.13) : 1;
    map.setPaintProperty(id, type + '-opacity', layer.opacity * opacity);
    if (type === 'circle') map.setPaintProperty(id, 'circle-stroke-opacity', layer.opacity);
  }
  if (!layer.opacity) updateSelection(layer);
}

function included(f) {
  return f.role !== 'vari' || !layers.vari.plotsOnly || f.inPlot;
}

function colorScale(layer) {
  const name = layer.metric;
  if (!name) return () => colors[layer.role];
  const values = [...new Set(layer.features.filter(f => !f.outside)
    .map(f => f.attrs[name]).filter(v => v != null && v !== ''))];
  const legend = layer.legend;
  legend.replaceChildren();
  const missing = '#a4aeb9';
  const palette = ['#df7d37', '#f3ce58', '#c9df56', '#63bf63', '#07834d'];
  if (!values.length) {
    legend.append('No values');
    return () => missing;
  }
  if (values.every(v => Number.isFinite(Number(v)))) {
    const numbers = values.map(Number);
    const min = Math.min(...numbers), max = Math.max(...numbers);
    const bar = element('div', 'gradient');
    bar.style.background = min === max ? palette[3] : 'linear-gradient(90deg,' + palette.join(',') + ')';
    legend.append(bar, element('div', 'spread', String(min), min === max ? '' : String(max)));
    if (layer.features.some(f => f.outside || !f.attrs[name])) legend.append('Gray · Unavailable');
    return v => {
      if (v == null || v === '') return missing;
      if (max === min) return palette[3];
      return palette[Math.round(4 * (Number(v) - min) / (max - min))];
    };
  }
  const entries = new Map(values.sort().map((v, i) => [v, 'hsl(' + ((i * 137) % 360) + ',65%,50%)']));
  for (const [value, color] of entries) {
    const mark = element('span', 'dot');
    mark.style.background = color;
    legend.append(element('div', 'inline', mark, value));
  }
  return value => entries.get(value) || missing;
}

function vectorData(layer) {
  const features = layer.features.filter(included);
  const getColor = colorScale({...layer, features});
  return {type: 'FeatureCollection', features: features.map(f => ({
    id: f.id, type: 'Feature', geometry: f.geometry, properties: {color: getColor(f.outside ? null : f.attrs[layer.metric])},
  }))};
}

function addVector(layer) {
  const role = layer.role;
  const add = (suffix, type, paint) => {
    const id = role + suffix;
    layer.ids.push(id);
    map.addLayer({id, type, source: role, paint});
  };
  map.addSource(role, {type: 'geojson', data: vectorData(layer), tolerance: 0.1, maxzoom: 19});
  if (layer.polygon) {
    add('-fill', 'fill', {'fill-color': ['get', 'color']});
    add('-edge', 'line', {'line-color': '#273329', 'line-width': ['interpolate', ['linear'], ['zoom'], 14, 1.9, 19, 4]});
    add('-line', 'line', {'line-color': ['get', 'color'], 'line-width': ['interpolate', ['linear'], ['zoom'], 14, 1, 19, 2.5]});
  } else {
    add('-point', 'circle', {'circle-color': ['get', 'color'], 'circle-stroke-color': '#fff',
      'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 14, 1, 18, 2],
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 12, 2, 15, 3.1, 18, 6]});
  }
}

function highlightSource(f) {
  return {type: 'FeatureCollection', features: f ? [{type: 'Feature', geometry: f.geometry, properties: {}}] : []};
}

function initSelection() {
  map.addSource('selected', {type: 'geojson', data: highlightSource()});
  for (const [index, color] of ['#182e31', '#fff'].entries()) {
    map.addLayer({id: 'outline' + index, type: 'line', source: 'selected',
      filter: ['==', '$type', 'Polygon'], paint: {'line-color': color, 'line-width': index ? 3 : 6}});
    map.addLayer({id: 'ring' + index, type: 'circle', source: 'selected',
      filter: ['==', '$type', 'Point'], paint: {'circle-radius': index ? 9 : 8, 'circle-opacity': 0,
        'circle-stroke-color': color, 'circle-stroke-width': index ? 2 : 4}});
  }
}

function clearSelection() {
  selected = null;
  currentHits = [];
  $('#inspection').hidden = true;
  map.getSource('selected')?.setData(highlightSource());
}

function updateSelection(layer) {
  if (!selected) return;
  if (layer.role === selected.role) clearSelection();
  else if (currentHits.some(hit => hit.role === layer.role)) {
    inspect(selected, currentHits.filter(hit => hit.role !== layer.role));
  }
}

function attributes(f) {
  const layer = layers[f.role];
  const rows = element('dl', '');
  const add = (label, value) => rows.append(element('dt', '', human(label)), element('dd', '', format(value)));
  if (f.area != null) add('Mapped area', (f.area / 10000).toFixed(3) + ' ha');
  if (f.geometry?.type === 'Point') {
    const [lon, lat] = f.geometry.coordinates;
    add('Latitude', lat.toFixed(6) + '°');
    add('Longitude', lon.toFixed(6) + '°');
  }
  for (const name of layer.fields) {
    if (!layer.values.includes(name)) add(name, f.attrs[name]);
  }
  const body = element('div', 'details', rows);
  if (!layer.fields.length) body.append(message(f.role === 'land' ? 'No attributes in plot file'
    : 'No attributes available'));
  return body;
}

function readings(f) {
  const values = layers[f.role].values;
  if (!values.length) return message('VARI fields unavailable');
  const metrics = element('div', 'metrics');
  for (const key of values) {
    metrics.append(element('div', '', human(key), element('strong', '', format(f.attrs[key]))));
  }
  return metrics;
}

function related(f, layer, variBody) {
  const analysis = layer.role === 'vari';
  const group = element('section', analysis ? 'details' : 'related');
  if (!analysis) group.append(element('h4', '', layer.name));
  let links = f.links[layer.role] || [];
  // A trial point can share a plot with an observation at a different location.
  if (!links.length && f.role === 'trial' && layer.role === 'vari' &&
      f.links.land?.length === 1 && !(layers.trial.key && layer.key)) {
    const plot = f.links.land[0].record;
    links = (plot.links.vari || []).map(link => ({...link, method: title(plot) + ' · ' + link.method}));
  }
  if (analysis) links = links.filter(link => included(link.record));
  if (!links.length) {
    group.append(message(layer.role === 'land' ? 'No linked plot' : 'No linked observation'));
    return group;
  }
  const content = element('div', '');
  // A farmer or boundary table can also carry its own mapped measurements.
  const embedded = !analysis && !f.outside && layer.values.length && links.some(link => !link.record.outside);
  const measurements = embedded ? element('div', 'details') : null;
  if (measurements) variBody.append(measurements);
  const render = index => {
    content.replaceChildren();
    measurements?.replaceChildren();
    if (index === '') {
      measurements?.append(message('Choose a record in ' + layer.name));
      return;
    }
    const {record, method} = links[index];
    const match = message(title(record) + ' · ' + method + ' match');
    if (analysis) {
      content.append(readings(record), element('details', '', element('summary', '', 'Observation details'),
        match, attributes(record)));
    } else {
      content.append(match, attributes(record));
      if (measurements && !record.outside) measurements.append(message(title(record)), readings(record));
    }
  };
  if (links.length > 1) {
    const options = links.map(({record}, i) => [String(i), title(record) + ' · Record ' + (record.recordId ?? record.id)]);
    const picker = select([['', links.length + ' matches · Choose a record'], ...options]);
    picker.setAttribute('aria-label', layer.name);
    picker.onchange = () => render(picker.value);
    group.append(picker);
    render('');
  } else render(0);
  group.append(content);
  return group;
}

function inspect(f, hits = [f]) {
  if (mobile()) collapse(true);
  selected = f;
  currentHits = hits;
  map.getSource('selected').setData(highlightSource(f));
  const card = $('#card');
  const heading = element('div', '');
  if (f.role !== 'land') heading.append(element('h4', '', layers[f.role].name));
  heading.append(element('h2', '', title(f)));
  const header = element('div', 'heading', heading, button('Close details', clearSelection, 'square', 'x'));
  const content = element('div', 'body');
  if (hits.length > 1) {
    const picker = select(hits.map((item, i) => [String(i), title(item) + ' · Record ' + (item.recordId ?? item.id)]), String(hits.indexOf(f)));
    picker.onchange = () => inspect(hits[picker.value], hits);
    content.append(field(hits.length + ' features here', picker));
  }
  const variCard = $('#vari-card');
  const variBody = $('#vari-card .body');
  variBody.replaceChildren();
  if (f.role === 'land' && layers.analysis && layers.land.polygon) {
    const panel = element('div', '', plotSummary(layers.analysis, f.id));
    panel.id = 'plot-statistics';
    variBody.append(panel);
  }
  if (!f.outside && (f.role === 'vari' || layers[f.role].values.length)) variBody.append(readings(f));
  content.append(attributes(f));
  for (const layer of layerList()) {
    if (!layer.features || layer.role === f.role) continue;
    if (layer.role === 'vari' && (f.outside || !layer.features.length)) continue;
    const target = layer.role === 'vari' ? variBody : content;
    target.append(related(f, layer, variBody));
  }
  const showVari = button('Show VARI', () => {
    variCard.hidden = false;
    showVari.hidden = true;
  }, 'zoom-link', 'leaf');
  showVari.hidden = true;
  $('#vari-card button').onclick = () => {
    variCard.hidden = true;
    showVari.hidden = false;
  };
  variCard.hidden = !variBody.childElementCount;
  variBody.scrollTop = 0;
  card.replaceChildren(header, content, showVari, button('Zoom to feature', () => {
    fit(f.bounds, 19);
  }, 'zoom-link', 'locate-fixed'));
  $('#inspection').hidden = false;
  const [w, s, e, n] = f.bounds;
  const pixel = map.project([(w + e) / 2, (s + n) / 2]);
  const rect = $('#inspection').getBoundingClientRect();
  const y = pixel.y + $('#map').getBoundingClientRect().top;
  if (pixel.x >= rect.left - 12 && y >= rect.top - 12 && y <= rect.bottom + 12) {
    map.panBy(mobile() ? [0, y - rect.top + 45] : [pixel.x - rect.left + 45, 0]);
  }
}

function hitsAt(point, touch) {
  const radius = touch ? 12 : 4;
  const box = [[point.x - radius, point.y - radius], [point.x + radius, point.y + radius]];
  const found = new Map();
  for (const layer of mapLayers().reverse()) {
    if (!layer.visible || !layer.features || !layer.opacity) continue;
    const query = layer.polygon ? point : box;
    const hits = map.queryRenderedFeatures(query, {layers: [layer.ids[0]]});
    for (const hit of hits) found.set(layer.role + hit.id, feature(layer.role, hit.id));
  }
  return [...found.values()].filter(included).sort((a, b) =>
    Number(layers[a.role].polygon) - Number(layers[b.role].polygon) || a.id - b.id);
}

function collapse(value) {
  $('#rows').hidden = value;
  $('#toggle').setAttribute('aria-expanded', !value);
}

// Provisional rice stages by plot mean VARI, greenest first. Each applies above its lower limit.
// Means below the last limit use the last stage. Harvest advice starts at ripening.
const STAGES = [
  [0.3, 'Vegetative / Tillering', 'Not ripening yet. Continue crop monitoring.'],
  [0.15, 'Tillering / Flowering', 'Not ripening yet. Continue crop monitoring.'],
  [0.05, 'Reproductive', 'Not ripening yet. Continue crop monitoring.'],
  [-0.01, 'Early / ongoing ripening', 'Continue crop monitoring. Inspect panicles and grain development. ' +
    'Start planning harvesting equipment and labour. Do not cut yet based on VARI alone.'],
  [-0.03, 'Active ripening', 'Inspect grain maturity in different parts of the field. Gradually reduce irrigation ' +
    'according to field conditions. Prepare drainage channels and harvesting arrangements.'],
  [-0.05, 'Late ripening', 'Check whether 80–85% of grains have turned straw-coloured. Measure grain moisture. ' +
    'If grain moisture is around 20–25% and grains are firm, begin harvesting.'],
  [-Infinity, 'Advanced maturity / potential harvest stage', 'Conduct immediate harvest-readiness assessment. ' +
    'If maturity criteria are met, harvest without unnecessary delay. Arrange threshing, cleaning and drying ' +
    'to minimize shattering and post-harvest losses.'],
];

// Lower limit, range as shown, greenness and possible rice condition.
const GUIDE = [
  [0.3, '+0.30 to +1.00', 'Strong', 'Vegetative / Tillering'],
  [0.15, '+0.15 to +0.30', 'Moderate–strong', 'Tillering / Flowering'],
  [0.05, '+0.05 to +0.15', 'Moderate', 'Reproductive'],
  [-0.01, '0.00 to +0.05', 'Weak', 'Early ripening'],
  [-0.05, '−0.01 to −0.05', 'Reduced', 'Ripening'],
  [-Infinity, '−0.05 to −0.10', 'Very low', 'Late ripening / Maturity'],
];

function variGuide(mean) {
  const current = GUIDE.find(([limit]) => mean > limit);
  const row = (tag, cells) => element('tr', '', ...cells.map(cell => element(tag, '', cell)));
  const rows = GUIDE.map(entry => {
    const line = row('td', entry.slice(1));
    if (entry === current) line.setAttribute('aria-current', 'true');
    return line;
  });
  return element('table', 'vari-guide', element('caption', '', 'What VARI values mean'),
    element('thead', '', row('th', ['VARI', 'Greenness', 'Rice condition'])), element('tbody', '', ...rows));
}

function plotSummary(layer, id) {
  const stats = layer.stats[id];
  if (!stats) return message(layer.error || 'Calculating plot statistics…');
  if (!stats.count) return message('No valid VARI pixels in this plot.');
  const [, stage, advice] = STAGES.find(([limit]) => stats.mean > limit);
  return element('div', 'plot-summary',
    element('div', 'spread', 'Mean VARI', element('strong', '', stats.mean.toFixed(4))),
    element('section', 'advice', element('h4', '', 'Crop stage (provisional)'),
      element('strong', '', stage), element('p', '', advice)),
    variGuide(stats.mean));
}

function heatTiles(layer) {
  const [low, high] = layer.limits;
  return [location.origin + '/tiles/vari/' + cfg.revision +
    '/{z}/{x}/{y}.webp?low=' + low + '&high=' + high + '&clip=' + !!layer.plotsOnly];
}

function averageData(layer) {
  return {type: 'FeatureCollection', features: layers.land.features
    .filter(f => layer.stats[f.id]?.count)
    .map(f => ({type: 'Feature', geometry: f.geometry, properties: {mean: layer.stats[f.id].mean}}))};
}

function meanColors(layer) {
  const [low, high] = layer.limits;
  return ['interpolate', ['linear'], ['get', 'mean'], ...layer.colors.flatMap((color, i) =>
    [low + i * (high - low) / (layer.colors.length - 1), color])];
}

async function updateStats(layer) {
  try {
    const result = cfg.local ? await api('/api/analysis/' + cfg.revision) : layer;
    layer.stats = result.stats;
    layer.error = result.error;
    const count = Object.keys(layer.stats).length;
    layer.progress.textContent = result.error || count + ' / ' + result.total + ' plots analyzed';
    map.getSource('averages').setData(averageData(layer));
    const pending = $('#plot-statistics');
    if (pending && selected?.role === 'land') pending.replaceChildren(plotSummary(layer, selected.id));
    if (result.error) notice('VARI analysis failed. ' + result.error);
    else if (cfg.local && count < result.total) setTimeout(() => updateStats(layer), 1000);
  } catch (error) {
    notice('VARI statistics unavailable. ' + error.message);
  }
}

function addAnalysis(layer) {
  const source = {type: 'raster', tileSize: 256, bounds: layer.bounds};
  if (cfg.local) Object.assign(source, {tiles: heatTiles(layer), minzoom: layer.minzoom, maxzoom: layer.maxzoom});
  else if (cfg.staticTiles) Object.assign(source, {tiles: [new URL('vari/', location.href).href +
    '{z}/{x}/{y}.webp'], minzoom: layer.minzoom, maxzoom: layer.maxzoom});
  else source.url = 'pmtiles://' + new URL('vari.pmtiles', location.href).href;
  map.addSource('heatmap', source);
  map.addLayer({id: 'heatmap', source: 'heatmap', type: 'raster', paint: {'raster-fade-duration': 0}});
  layer.ids.push('heatmap');
  if (layers.land?.polygon) {
    map.addSource('averages', {type: 'geojson', data: averageData(layer), tolerance: 0.1, maxzoom: 19});
    map.addLayer({id: 'averages', source: 'averages', type: 'fill', paint: {'fill-color': meanColors(layer)}});
    layer.ids.push('averages');
    updateStats(layer);
  }
}

function analysisControls(layer, control) {
  layer.stats ||= {};
  layer.colors = layer.palette.map(rgb => 'rgb(' + rgb.join(',') + ')');
  const hasPlots = layers.land?.polygon;
  layer.mode = hasPlots && layer.mode !== 'heatmap' ? 'averages' : 'heatmap';
  const mode = select([['averages', 'Plot average'], ['heatmap', 'Pixel heatmap']], layer.mode);
  const clip = element('input', '');
  clip.type = 'checkbox';
  const clipLabel = element('label', 'inline', clip, 'Only inside farmer plots');
  const showClip = () => clipLabel.hidden = !cfg.local || !hasPlots || layer.mode !== 'heatmap';
  mode.onchange = () => {
    layer.mode = mode.value;
    showClip();
    setVisible(layer, true);
  };
  clip.onchange = () => {
    layer.plotsOnly = clip.checked;
    map.getSource('heatmap').setTiles(heatTiles(layer));
  };
  showClip();
  control.append(message(layer.rgb ? 'Calculated from RGB' : 'VARI GeoTIFF'));
  if (hasPlots) {
    layer.progress = message('Calculating plot statistics…');
    control.append(field('Display mode', mode), layer.progress);
  } else control.append(message('Add farmer boundaries for plot statistics.'));
  const show = element('input', '');
  show.type = 'checkbox';
  show.checked = true;
  const gradient = element('div', 'gradient');
  gradient.style.background = 'linear-gradient(90deg,' + layer.colors.join(',') + ')';
  const labels = element('div', 'spread');
  const legend = element('div', 'legend', gradient, labels);
  const refresh = () => {
    const [low, high] = layer.limits;
    labels.replaceChildren(element('span', '', String(low)), element('span', '', String(high)));
  };
  refresh();
  show.onchange = () => legend.hidden = !show.checked;
  control.append(clipLabel, element('label', 'inline', show, 'Show legend'), legend);
  if (!cfg.local) return;
  const inputs = layer.limits.map(value => {
    const el = element('input', '');
    el.type = 'number';
    el.step = 'any';
    el.value = value;
    return el;
  });
  const apply = button('Apply range', () => {
    const [low, high] = inputs.map(input => input.valueAsNumber);
    if (!(low >= -1e10 && high <= 1e10 && high - low >= 0.000001)) {
      return notice('Choose a lower minimum and a higher maximum.');
    }
    layer.limits = [low, high];
    refresh();
    map.getSource('heatmap').setTiles(heatTiles(layer));
    if (hasPlots) map.setPaintProperty('averages', 'fill-color', meanColors(layer));
  }, 'text');
  control.append(element('details', '', element('summary', '', 'Colour range'),
    element('div', 'pair', field('Minimum', inputs[0]), field('Maximum', inputs[1])), apply));
}

function layerControl(layer) {
  const control = element('div', 'options');
  control.hidden = true;
  const swatch = element('span', 'swatch ' + layer.role);
  if (layer.role === 'analysis') swatch.append(icon('leaf'));
  else if (layer.features) swatch.append(icon(layer.polygon ? 'pentagon' : 'map-pin'));
  else swatch.append(icon('image'));
  const expand = button('', () => {
    control.hidden = !control.hidden;
    expand.setAttribute('aria-expanded', !control.hidden);
  }, 'expand');
  expand.setAttribute('aria-expanded', 'false');
  expand.append(swatch, layer.name, icon('chevron-down'));
  layer.toggle = button('', () => setVisible(layer, !layer.visible), 'switch');
  layer.toggle.setAttribute('role', 'switch');
  layer.toggle.setAttribute('aria-label', layer.name);
  const range = element('input', '');
  range.type = 'range';
  range.value = layer.opacity * 100;
  const label = field('Opacity', range);
  range.oninput = () => {
    layer.opacity = range.value / 100;
    setOpacity(layer);
  };
  control.append(label);
  if (layer.role === 'analysis') analysisControls(layer, control);
  if (layer.features) {
    if (layer.values.length) {
      const metric = select(layer.values.map(v => [v, human(v)]), layer.metric);
      metric.onchange = () => {
        layer.metric = metric.value;
        map.getSource(layer.role).setData(vectorData(layer));
      };
      layer.legend = element('div', 'legend');
      control.append(field('VARI', metric), layer.legend);
    }
    const records = select([]);
    function refreshRecords() {
      const features = layer.features.filter(included);
      records.replaceChildren(new Option(features.length + ' records', ''),
        ...features.map(f => new Option(title(f), String(f.id))));
    }
    refreshRecords();
    if (layer.role === 'vari' && !layer.polygon && layers.land?.polygon) {
      const plotsOnly = element('input', '');
      plotsOnly.type = 'checkbox';
      plotsOnly.onchange = () => {
        layer.plotsOnly = plotsOnly.checked;
        refreshRecords();
        map.getSource(layer.role).setData(vectorData(layer));
        if (selected && !included(selected)) clearSelection();
        else if (selected) inspect(selected, currentHits.filter(included));
      };
      control.append(element('label', 'inline', plotsOnly, 'Only inside farmer plots'));
    }
    records.setAttribute('aria-label', layer.name + ' records');
    records.onchange = () => {
      if (!records.value) return;
      const f = feature(layer.role, Number(records.value));
      setVisible(layer, true);
      map.stop();
      map.fitBounds(f.bounds, {duration: 0, maxZoom: 19, padding: fitPadding()});
      inspect(f);
      records.value = '';
    };
    control.append(records);
    if (layer.outside && cfg.image) {
      const label = layer.role === 'vari' ? ' excluded outside orthophoto' : ' outside orthophoto';
      control.append(message(layer.outside + label));
    }
    for (const warning of layer.warnings) control.append(message(warning));
  }
  control.append(button('Fit layer', () => fit(layer.bounds), 'text', 'maximize'));
  $('#rows').append(element('div', 'row', expand, layer.toggle), control);
}

function trackPhotoCoordinates(layer) {
  const display = $('#coordinates');
  const label = display.querySelector('span');
  const pixel = new Uint8Array(4);
  let point;
  function clear() {
    point = null;
    display.hidden = true;
  }
  map.getCanvas().addEventListener('mouseleave', clear);
  map.on('mousemove', event => {
    point = event.point;
    map.triggerRepaint();
  });
  // Sample the photo's alpha before any plot or analysis layers draw over it.
  map.addLayer({
    id: 'photo-coordinates',
    type: 'custom',
    render(gl) {
      if (!point || !layer.visible || !layer.opacity) {
        display.hidden = true;
        return;
      }
      const canvas = map.getCanvas();
      const x = Math.floor(point.x * gl.drawingBufferWidth / canvas.clientWidth);
      const y = gl.drawingBufferHeight - 1 - Math.floor(point.y * gl.drawingBufferHeight / canvas.clientHeight);
      gl.readPixels(x, y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
      display.hidden = pixel[3] === 0;
      if (!display.hidden) {
        const {lat, lng} = map.unproject(point);
        label.textContent = lat.toFixed(6) + '°,  ' + lng.toFixed(6) + '°';
      }
    },
  });
}

function addPhoto(layer) {
  const source = {type: 'raster', tileSize: 256, bounds: layer.bounds};
  if (cfg.local) {
    source.tiles = [location.origin + '/tiles/' + cfg.revision + '/{z}/{x}/{y}.webp'];
    source.minzoom = layer.minzoom;
    source.maxzoom = layer.maxzoom;
  } else if (cfg.staticTiles) {
    source.tiles = [new URL('ortho/', location.href).href + '{z}/{x}/{y}.webp'];
    source.minzoom = layer.minzoom;
    source.maxzoom = layer.maxzoom;
  } else {
    source.url = 'pmtiles://' + new URL('ortho.pmtiles', location.href).href;
  }
  map.addSource('ortho', source);
  map.addLayer({id: 'ortho', source: 'ortho', type: 'raster', paint: {'raster-fade-duration': 120}});
  layer.ids.push('ortho');
  trackPhotoCoordinates(layer);
}

function initializeMap() {
  const style = {version: 8, sources: {}, layers: []};
  map = new maplibregl.Map({container: 'map', style, bounds: home, maxPitch: 0, maxZoom: 23,
    fitBoundsOptions: {padding: fitPadding(), maxZoom: 19}, attributionControl: false,
    dragRotate: false, pitchWithRotate: false, renderWorldCopies: false});
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  map.addControl(new maplibregl.ScaleControl({unit: 'metric'}), 'bottom-left');
  map.on('error', e => {
    console.error(e.error);
    notice(cfg.local ? 'Map data could not load. Check the survey and refresh.' :
      cfg.staticTiles ? 'Check that all exported tile folders are available.' :
      'Map data unavailable. Check the exported files and HTTP byte-range support.');
  });
  map.on('load', () => {
    const displayed = mapLayers();
    for (const layer of displayed) layerControl(layer);
    if (!cfg.local) maplibregl.addProtocol('pmtiles', new pmtiles.Protocol().tile);
    if (layers.ortho) addPhoto(layers.ortho);
    if (layers.analysis) addAnalysis(layers.analysis);
    const vectors = displayed.filter(l => l.features);
    vectors.sort((a, b) => Number(b.polygon) - Number(a.polygon)).forEach(addVector);
    initSelection();
    for (const layer of displayed) {
      setVisible(layer, layer.visible);
      setOpacity(layer);
    }
    $('#layers').hidden = $('#controls').hidden = false;
    collapse(mobile());
    $('#toggle').onclick = () => {
      if (mobile()) clearSelection();
      collapse(!$('#rows').hidden);
    };
    $('#fit').onclick = () => { clearSelection(); fit(home); };
    $('#in').onclick = () => map.zoomIn();
    $('#out').onclick = () => map.zoomOut();
    map.on('mousemove', e => {
      map.getCanvas().style.cursor = hitsAt(e.point, false).length ? 'pointer' : '';
    });
    map.on('click', e => {
      const hits = hitsAt(e.point, matchMedia('(pointer: coarse)').matches);
      if (hits.length) inspect(hits[0], hits);
      else clearSelection();
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !$('dialog').open) clearSelection();
    });
  });
}

async function start() {
  cfg = await api('config.json');
  if (cfg.local && location.search) history.replaceState(null, '', location.pathname);
  if (cfg.local) {
    $('nav').hidden = false;
    $('#open').onclick = () => startScreen(!!cfg.layers);
    $('#export').disabled = !cfg.layers;
    $('#export').onclick = () => exportDialog(cfg, layerList());
  }
  if (!cfg.layers) return startScreen();
  if (cfg.version !== 1) throw Error('Unsupported survey version');
  $('#title').textContent = cfg.title;
  document.title = cfg.title + ' · Vari Analysis';
  prepare();
  if (!home) return notice('Trial points are records only. Open a survey with a map layer.');
  initializeMap();
  if (cfg.local) resumeExport();
}
start().catch(error => notice(error.message));
