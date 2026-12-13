import { $, api, handName, scoreText } from "./session.js?v=20261213-workbench";

const colors = ["#2864c7", "#ad4b0e", "#20845e", "#823caf", "#c03467", "#087489", "#806117", "#4936a7", "#317037", "#ab3531"];
const plot = $("pca-plot"), grid = $("pca-grid"), points = $("pca-points"), legend = $("pca-legend");
const view = {zoom: 1, x: 0, y: 0};
let requestNumber = 0, selectedPerson = null, radius = 1, galleryKey, queryKey, queryMark;
const markerPositions = new Map();
let viewportFrame, drag, suppressClick = false, pendingFocus;

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
const scale = () => Math.min(plot.clientWidth, plot.clientHeight) * view.zoom / (2 * radius);

function layoutViewport() {
  viewportFrame = undefined;
  const width = plot.clientWidth, height = plot.clientHeight;
  if (!width || !height) return;
  if (pendingFocus) centerPerson(width, height);
  const unit = scale();
  const originX = width / 2 + view.x * unit, originY = height / 2 + view.y * unit;
  const step = [.025, .05, .1, .25, .5, 1, 2, 4].find(value => value * unit >= 45) || 8;
  const lines = document.createDocumentFragment();
  for (const axis of ["x", "y"]) {
    const start = (axis === "x" ? -originX : originY - height) / unit;
    const end = (axis === "x" ? width - originX : originY) / unit;
    for (let i = Math.ceil(start / step); i <= Math.floor(end / step); i++) {
      const value = i * step;
      const pixel = axis === "x" ? originX + value * unit : originY - value * unit;
      const limit = axis === "x" ? width : height;
      if (pixel < 13 || pixel > limit - 13) continue;
      const line = document.createElement("span"), label = document.createElement("span");
      line.className = "pca-grid pca-grid-" + axis + (i === 0 ? " pca-zero" : "");
      line.style[axis === "x" ? "left" : "top"] = pixel + "px";
      label.textContent = String(Number(value.toFixed(3))).replace("-", "−");
      line.append(label); lines.append(line);
    }
  }
  grid.replaceChildren(lines);
  for (const [element, [x, y]] of markerPositions) {
    const left = originX + x * unit, top = originY - y * unit;
    element.style.left = left + "px";
    element.style.top = top + "px";
    element.hidden = left < 0 || left > width || top < 0 || top > height;
  }
}

function queueLayout() {
  viewportFrame ??= requestAnimationFrame(layoutViewport);
}

function setZoom(next, x = plot.clientWidth / 2, y = plot.clientHeight / 2) {
  const oldUnit = scale();
  view.zoom = clamp(next, 1, 8);
  if (oldUnit) {
    const delta = 1 / scale() - 1 / oldUnit;
    view.x = clamp(view.x + (x - plot.clientWidth / 2) * delta, -radius, radius);
    view.y = clamp(view.y + (y - plot.clientHeight / 2) * delta, -radius, radius);
  }
  updateView();
}

function resetView() {
  pendingFocus = undefined;
  Object.assign(view, {zoom: 1, x: 0, y: 0});
  updateView();
}

function updateControls() {
  $("pca-zoom-out").disabled = view.zoom <= 1;
  $("pca-zoom-in").disabled = view.zoom >= 8;
  $("pca-reset").title = "当前缩放 " + Math.round(view.zoom * 100) + "%";
}

function updateView() {
  updateControls();
  queueLayout();
}

function pan(dx, dy) {
  const unit = scale();
  if (!unit) return;
  view.x = clamp(view.x + dx / unit, -radius, radius);
  view.y = clamp(view.y + dy / unit, -radius, radius);
  queueLayout();
}

plot.addEventListener("wheel", event => {
  event.preventDefault();
  const bounds = plot.getBoundingClientRect();
  const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? plot.clientHeight : 1);
  setZoom(view.zoom * Math.exp(-pixels / 425), event.clientX - bounds.left, event.clientY - bounds.top);
}, {passive: false});
plot.addEventListener("pointerdown", event => {
  if (!event.isPrimary || event.button !== 0) return;
  suppressClick = false;
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
});
plot.addEventListener("pointermove", event => {
  if (!drag || event.pointerId !== drag.id) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!drag.moved) {
    if (Math.hypot(dx, dy) < 5) return;
    drag.moved = suppressClick = true;
    plot.setPointerCapture(drag.id);
    plot.dataset.dragging = "true";
  }
  pan(dx, dy);
  drag.x = event.clientX; drag.y = event.clientY;
});
function endDrag(event) {
  if (drag?.id !== event.pointerId) return;
  drag = null;
  delete plot.dataset.dragging;
}
for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) plot.addEventListener(type, endDrag);
plot.addEventListener("pointerleave", event => { if (!drag?.moved) endDrag(event); });
plot.addEventListener("click", event => {
  if (suppressClick && event.detail > 0) { event.stopPropagation(); suppressClick = false; }
}, true);
plot.addEventListener("keydown", event => {
  if (event.target !== plot) return;
  const move = {ArrowLeft: [-28, 0], ArrowRight: [28, 0], ArrowUp: [0, -28], ArrowDown: [0, 28]};
  if (move[event.key]) pan(...move[event.key]);
  else if (["+", "="].includes(event.key)) setZoom(view.zoom * 1.3);
  else if (event.key === "-") setZoom(view.zoom / 1.3);
  else if (event.key === "0") resetView();
  else return;
  event.preventDefault();
});
$("pca-zoom-in").addEventListener("click", () => setZoom(view.zoom * 1.3));
$("pca-zoom-out").addEventListener("click", () => setZoom(view.zoom / 1.3));
$("pca-reset").addEventListener("click", resetView);
new ResizeObserver(queueLayout).observe(plot);

function choosePerson(personId, locate = false) {
  plot.dispatchEvent(new CustomEvent("pca-select", {bubbles: true, detail: {personId, locate}}));
}

export function focusFeaturePerson(personId) {
  pendingFocus = personId;
  queueLayout();
}

function centerPerson(width, height) {
  const templates = [...markerPositions].filter(([element]) =>
    element.classList.contains("pca-template") && element.dataset.person === pendingFocus);
  pendingFocus = undefined;
  if (!templates.length) return;
  const xs = templates.map(([, xy]) => xy[0]), ys = templates.map(([, xy]) => xy[1]);
  const left = Math.min(...xs), right = Math.max(...xs);
  const bottom = Math.min(...ys), top = Math.max(...ys);
  const base = Math.min(width, height) / (2 * radius);
  const fit = Math.min(width / (right - left + .3), height / (top - bottom + .3)) / base;
  view.zoom = clamp(Math.min(Math.max(view.zoom, 1.7), fit), 1, 8);
  view.x = -(left + right) / 2; view.y = (bottom + top) / 2;
  updateControls();
}

export function selectFeaturePerson(personId) {
  selectedPerson = personId;
  const buttons = [...legend.querySelectorAll("button")];
  const present = buttons.some(button => button.dataset.person === personId);
  for (const marker of points.children) {
    const current = Boolean(personId && marker.dataset.person === personId);
    marker.classList.toggle("pca-selected", current);
    marker.classList.toggle("pca-muted", present && marker !== queryMark && !current);
    if (marker.tagName === "BUTTON") marker.setAttribute("aria-pressed", String(current));
  }
  for (const button of buttons) {
    const selected = button.dataset.person === personId;
    button.setAttribute("aria-pressed", String(selected));
    if (selected) {
      const key = legend.closest(".pca-key");
      const target = button.getBoundingClientRect(), visible = key.getBoundingClientRect();
      if (target.bottom > visible.bottom) key.scrollTop += target.bottom - visible.bottom;
      else if (target.top < visible.top) key.scrollTop += target.top - visible.top;
    }
  }
}

function marker(kind, xy, label, color, personId) {
  const element = document.createElement(personId ? "button" : "span");
  element.className = "pca-point pca-" + kind;
  if (kind !== "photo") element.textContent = kind === "template" ? "★" : "◆";
  if (color) element.style.setProperty("--point-color", color);
  if (personId) {
    element.type = "button";
    element.dataset.person = personId;
    element.addEventListener("click", () => choosePerson(personId));
  } else {
    element.setAttribute("role", "img");
  }
  element.title = label + " · PC1 " + xy[0].toFixed(3) + " · PC2 " + xy[1].toFixed(3);
  element.setAttribute("aria-label", element.title);
  markerPositions.set(element, xy);
  return element;
}

function drawGallery(groups) {
  const key = JSON.stringify(groups);
  if (galleryKey === key) return;
  galleryKey = key;
  points.replaceChildren(); legend.replaceChildren(); markerPositions.clear();
  queryKey = null; queryMark = undefined;
  const templates = [];
  const people = new Map();
  for (const group of groups) {
    const color = colors[group.color_index] || `hsl(${(group.color_index * 137.508) % 360} 65% 38%)`;
    const title = group.name + " · " + handName(group.side);
    for (const photo of group.photos) {
      points.append(marker("photo", photo.xy, title + " · " + photo.name, color, group.person_id));
    }
    const star = marker("template", group.template, title + " · 模板", color, group.person_id);
    star.dataset.side = group.side;
    star.dataset.hand = handName(group.side);
    templates.push(star);
    if (!people.has(group.person_id)) people.set(group.person_id, {name: group.name, color, sides: [], reference: false});
    const person = people.get(group.person_id);
    person.sides.push(handName(group.side));
    person.reference ||= group.reference ?? group.photos.length > 0;
  }
  const legendOrder = [...people].sort(([, first], [, second]) => Number(first.reference) - Number(second.reference));
  for (const [personId, person] of legendOrder) {
    const button = document.createElement("button");
    button.type = "button"; button.dataset.person = personId;
    button.style.setProperty("--point-color", person.color);
    button.textContent = person.name; button.title = person.name + " · " + person.sides.join("、");
    button.addEventListener("click", () => choosePerson(selectedPerson === personId ? null : personId, true));
    legend.append(button);
  }
  points.append(...templates);
}

function drawQuery(query) {
  if (queryKey === query?.capture_id && $("pca-query").textContent) return;
  queryKey = query?.capture_id;
  if (queryMark) { markerPositions.delete(queryMark); queryMark.remove(); queryMark = undefined; }
  if (!query) { $("pca-query").textContent = "等待识别照片"; return; }
  const matched = query.status === "matched";
  const status = matched ? "匹配到 " + query.name + " · " + handName(query.side) :
    query.status === "unknown" ? "未匹配" : "暂无可匹配模板";
  queryMark = marker("query-mark", query.xy, "本次查询 · " + status, undefined, matched ? query.id : null);
  points.append(queryMark);
  $("pca-query").textContent = "本次查询 · " + status + (Number.isFinite(query.score) ?
    "　" + (matched ? "相似度 " : "最高分 ") + scoreText(query.score) + " / 阈值 " + scoreText(query.threshold) : "");
}

function displayAvailability(message) {
  $("pca-content").hidden = Boolean(message);
  $("pca-tools").hidden = Boolean(message);
  $("pca-status").hidden = !message;
  $("pca-status").textContent = message;
  if (message) $("pca-count").textContent = "";
}

export async function refreshFeatureMap(token) {
  const request = ++requestNumber;
  try {
    const data = await api("/api/studio/feature-map", token);
    if (request !== requestNumber) return;
    if (!data.available || !data.groups.length) {
      displayAvailability(data.available ? "当前模型下还没有可绘制的掌纹模板。" : "当前人员库尚未准备 PCA 图。");
      return;
    }
    radius = data.radius;
    drawGallery(data.groups); drawQuery(data.query);
    const [pc1, pc2] = data.variance.map(part => (part * 100).toFixed(1) + "%");
    $("pca-pc1").textContent = "横轴 PC1 · " + pc1;
    $("pca-pc2").textContent = "纵轴 PC2 · " + pc2;
    const count = data.groups.reduce((sum, group) => sum + group.photos.length, 0);
    const peopleCount = new Set(data.groups.map(group => group.person_id)).size;
    $("pca-count").textContent = `${peopleCount} 人 · ${data.groups.length} 个模板 · ${count} 张照片`;
    selectFeaturePerson(selectedPerson);
    displayAvailability(""); updateView();
  } catch {
    if (request === requestNumber) displayAvailability("暂时无法读取 PCA 图，请刷新工作台。");
  }
}
