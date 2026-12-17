import { $, api, button, element, field, format, human, icon, message, mobile, notice, select } from './ui.js';
import { openDialog, exportDialog, resumeExport } from './workspace.js';

for (const el of document.querySelectorAll('[data-icon]')) el.replaceWith(icon(el.dataset.icon));

const layers = {};
const colors = {land: '#ffe178', trial: '#18c4ef', vari: '#9fe042'};
const names = {ortho: 'Orthophoto', land: 'Farmer’s land', trial: 'Trial points', vari: 'VARI analysis'};
let map, cfg, selected, home;
let currentHits = [];
const layerList = () => Object.values(layers);
const feature = (role, id) => layers[role].index.get(id);
const title = f => f.label + ' ' + (f.attrs[layers[f.role].key] || '#' + f.id);
const fitPadding = () => mobile() ? {top: 85, right: 14, left: 14, bottom: 60}
  : {top: 30, right: 60, left: Math.min(270, innerWidth * 0.22), bottom: 54};

function fit(bounds, zoom = 21) {
  map.fitBounds(bounds, {padding: fitPadding(), maxZoom: zoom, duration: 450});
}

function prepare() {
  if (cfg.image) layers.ortho = {role: 'ortho', ...cfg.image};
  Object.assign(layers, cfg.layers);
  for (const layer of layerList()) {
    const key = layer.role;
    layer.name = key === 'trial' && layer.polygon ? 'Trial plots' : names[key];
    if (key === 'trial' && layer.values.length) layer.name += ' · VARI';
    layer.ids = [];
    layer.visible = true;
    layer.opacity = 1;
    Object.assign(layer, cfg.defaults?.[key]);
    if (!layer.features) continue;
    layer.metric ||= layer.values[0];
    layer.index = new Map();
    for (const f of layer.features) {
      f.role = key;
      f.links = {};
      f.label = {land: 'Plot', trial: 'Trial', vari: 'VARI'}[key];
      layer.index.set(f.id, f);
    }
  }
  for (const [a, id, b, other, method] of cfg.links) {
    const left = feature(a, id), right = feature(b, other);
    (left.links[b] ||= []).push({record: right, method});
    (right.links[a] ||= []).push({record: left, method});
  }
  home = layerList()[0].bounds;
}

function setVisible(layer, visible) {
  layer.visible = visible;
  layer.toggle.setAttribute('aria-checked', visible);
  for (const id of layer.ids) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none');
  if (!visible) updateSelection(layer);
}

function setOpacity(layer) {
  for (const id of layer.ids) {
    const type = map.getLayer(id).type;
    const opacity = type === 'fill' ? (layer.metric ? 0.52 : 0.13) : 1;
    map.setPaintProperty(id, type + '-opacity', layer.opacity * opacity);
    if (type === 'circle') map.setPaintProperty(id, 'circle-stroke-opacity', layer.opacity);
  }
  if (!layer.opacity) updateSelection(layer);
}

function colorScale(layer) {
  const name = layer.metric;
  if (!name) return () => colors[layer.role];
  const values = [...new Set(layer.features.map(f => f.attrs[name]).filter(v => v != null && v !== ''))];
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
    if (layer.features.some(f => !f.attrs[name])) legend.append('Gray · Unavailable');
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
  const getColor = colorScale(layer);
  return {type: 'FeatureCollection', features: layer.features.map(f => ({
    id: f.id, type: 'Feature', geometry: f.geometry, properties: {color: getColor(f.attrs[layer.metric])},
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
  $('#card').hidden = true;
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
  if (f.geometry.type === 'Point') {
    const [lon, lat] = f.geometry.coordinates;
    add('Latitude', lat.toFixed(6) + '°');
    add('Longitude', lon.toFixed(6) + '°');
  }
  for (const name of layer.fields) {
    if (!layer.values.includes(name)) add(name, f.attrs[name]);
  }
  const body = element('div', 'details');
  if (layer.values.length) {
    const metrics = element('div', 'metrics');
    for (const key of layer.values) {
      metrics.append(element('div', '', human(key), element('strong', '', format(f.attrs[key]))));
    }
    body.append(element('h4', '', 'VARI'), metrics);
  } else if (layer.role === 'vari') body.append(message('VARI fields unavailable'));
  body.append(rows);
  if (!layer.fields.length) body.append(message(f.role === 'land' ? 'Farmer details unavailable · missing attributes'
    : 'No attributes available'));
  return body;
}

function related(f, layer) {
  const group = element('section', 'related', element('h4', '', layer.name));
  let links = f.links[layer.role] || [];
  // A trial point can share a plot with an observation at a different location.
  if (!links.length && f.role === 'trial' && layer.role === 'vari' &&
      f.links.land?.length === 1 && !(layers.trial.key && layer.key)) {
    const plot = f.links.land[0].record;
    links = (plot.links.vari || []).map(link => ({...link, method: title(plot) + ' · ' + link.method}));
  }
  if (!links.length) {
    group.append(message(layer.role === 'land' ? 'No linked plot' : 'No linked observation'));
    return group;
  }
  const content = element('div', '');
  const render = index => {
    content.replaceChildren();
    if (index === '') return;
    const {record, method} = links[index];
    content.append(message(title(record) + ' · ' + method + ' match'), attributes(record));
  };
  if (links.length > 1) {
    const options = links.map(({record}, i) => [String(i), title(record) + ' · Record ' + record.id]);
    const picker = select([['', links.length + ' matches · Choose a record'], ...options]);
    picker.setAttribute('aria-label', layer.name);
    picker.onchange = () => render(picker.value);
    group.append(picker);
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
  const header = element('div', 'heading', element('div', '', element('h4', '', layers[f.role].name),
    element('h2', '', title(f))), button('Close details', clearSelection, 'square', 'x'));
  const content = element('div', 'body');
  if (hits.length > 1) {
    const picker = select(hits.map((item, i) => [String(i), title(item) + ' · Record ' + item.id]), String(hits.indexOf(f)));
    picker.onchange = () => inspect(hits[picker.value], hits);
    content.append(field(hits.length + ' features here', picker));
  }
  content.append(attributes(f));
  for (const layer of layerList()) {
    if (layer.features && layer.role !== f.role) content.append(related(f, layer));
  }
  card.replaceChildren(header, content, button('Zoom to feature', () => {
    fit(f.bounds, 19);
  }, 'zoom-link', 'locate-fixed'));
  card.hidden = false;
  const [w, s, e, n] = f.bounds;
  const pixel = map.project([(w + e) / 2, (s + n) / 2]);
  const rect = card.getBoundingClientRect();
  const y = pixel.y + $('#map').getBoundingClientRect().top;
  if (pixel.x >= rect.left - 12 && y >= rect.top - 12 && y <= rect.bottom + 12) {
    map.panBy(mobile() ? [0, y - rect.top + 45] : [pixel.x - rect.left + 45, 0]);
  }
}

function hitsAt(point, touch) {
  const radius = touch ? 12 : 4;
  const box = [[point.x - radius, point.y - radius], [point.x + radius, point.y + radius]];
  const found = new Map();
  for (const layer of layerList().reverse()) {
    if (!layer.visible || !layer.features || !layer.opacity) continue;
    const query = layer.polygon ? point : box;
    const hits = map.queryRenderedFeatures(query, {layers: [layer.ids[0]]});
    for (const hit of hits) found.set(layer.role + hit.id, feature(layer.role, hit.id));
  }
  return [...found.values()].sort((a, b) =>
    Number(layers[a.role].polygon) - Number(layers[b.role].polygon) || a.id - b.id);
}

function collapse(value) {
  $('#rows').hidden = value;
  $('#toggle').setAttribute('aria-expanded', !value);
}

function layerControl(layer) {
  const control = element('div', 'options');
  control.hidden = true;
  const swatch = element('span', 'swatch ' + layer.role);
  if (layer.features) swatch.append(icon(layer.polygon ? 'pentagon' : 'map-pin'));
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
    const records = select([['', layer.features.length + ' records'], ...layer.features.map(f => [String(f.id), title(f)])]);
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
    if (layer.outside && cfg.image) control.append(message(layer.outside + ' outside orthophoto'));
    for (const warning of layer.warnings) control.append(message(warning));
  }
  control.append(button('Fit layer', () => fit(layer.bounds), 'text', 'maximize'));
  $('#rows').append(element('div', 'row', expand, layer.toggle), control);
}

function addPhoto(layer) {
  const source = {type: 'raster', tileSize: 256, bounds: layer.bounds};
  if (cfg.local) {
    source.tiles = [location.origin + '/tiles/' + cfg.revision + '/{z}/{x}/{y}.webp'];
    source.minzoom = layer.minzoom;
    source.maxzoom = layer.maxzoom;
  } else {
    const protocol = new pmtiles.Protocol();
    maplibregl.addProtocol('pmtiles', protocol.tile);
    source.url = 'pmtiles://' + new URL('ortho.pmtiles', location.href).href;
  }
  map.addSource('ortho', source);
  map.addLayer({id: 'ortho', source: 'ortho', type: 'raster', paint: {'raster-fade-duration': 120}});
  layer.ids.push('ortho');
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
      'Map data unavailable. Check the exported files and HTTP byte-range support.');
  });
  map.on('load', () => {
    for (const layer of layerList()) layerControl(layer);
    if (layers.ortho) addPhoto(layers.ortho);
    const vectors = layerList().filter(l => l.features);
    vectors.sort((a, b) => Number(b.polygon) - Number(a.polygon)).forEach(addVector);
    initSelection();
    for (const layer of layerList()) {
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
      $('#coordinates').hidden = false;
      $('#coordinates span').textContent = e.lngLat.lat.toFixed(6) + '°,  ' + e.lngLat.lng.toFixed(6) + '°';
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
  if (cfg.local) {
    $('nav').hidden = false;
    $('#open').onclick = openDialog;
    $('#export').disabled = !cfg.layers;
    $('#export').onclick = () => exportDialog(cfg, layerList());
  }
  if (!cfg.layers) return openDialog();
  if (cfg.version !== 1) throw Error('Unsupported survey version');
  $('#title').textContent = cfg.title;
  document.title = cfg.title + ' · G Delta';
  prepare();
  initializeMap();
  if (cfg.local) resumeExport();
}
start().catch(error => notice(error.message));
