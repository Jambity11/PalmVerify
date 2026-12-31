import { $, api, handName, scoreText } from "./session.js?v=20261213-workbench";

const colors = ["#3569ec", "#e88635", "#159f86", "#8b58db", "#d9497a", "#079aba", "#bc8c10", "#5454ba", "#629534", "#dc5552"];
const plot = $("pca-plot"), grid = $("pca-grid"), points = $("pca-points"), legend = $("pca-legend");
const view = {zoom: 1, x: 0, y: 0};
let requestNumber = 0, selectedPerson = null, radius = 1, galleryKey, queryKey, queryMark;
const markerPositions = new Map();
let viewportFrame, drag, suppressClick = false, pendingFocus;

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
// Fit each labelled PCA axis to the gallery. The stored coordinates stay unchanged.
let extentX = 1, extentY = 1;
function scale(zoom = view.zoom) {
  return [plot.clientWidth * zoom / (2 * extentX), plot.clientHeight * zoom / (2 * extentY)];
}

function layoutViewport() {
  viewportFrame = undefined;
  const width = plot.clientWidth, height = plot.clientHeight;
  if (!width || !height) return;
  if (pendingFocus) centerPerson(width, height);
  const [sx, sy] = scale();
  const originX = width / 2 + view.x * sx, originY = height / 2 + view.y * sy;
  const lines = document.createDocumentFragment();
  for (const axis of ["x", "y"]) {
    const unit = axis === "x" ? sx : sy;
    const step = [.005, .01, .025, .05, .1, .2, .25, .5, 1, 2, 4].find(value => value * unit >= 42) || 8;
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
    const left = originX + x * sx, top = originY - y * sy;
    element.style.left = left + "px";
    element.style.top = top + "px";
    element.hidden = left < 0 || left > width || top < 0 || top > height;
  }
}

function queueLayout() {
  viewportFrame ??= requestAnimationFrame(layoutViewport);
}

function setZoom(next, x = plot.clientWidth / 2, y = plot.clientHeight / 2) {
  const [oldX, oldY] = scale();
  view.zoom = clamp(next, 1, 8);
  if (oldX && oldY) {
    const [sx, sy] = scale();
    view.x = clamp(view.x + (x - plot.clientWidth / 2) * (1 / sx - 1 / oldX), -radius, radius);
    view.y = clamp(view.y + (y - plot.clientHeight / 2) * (1 / sy - 1 / oldY), -radius, radius);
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
  $("pca-reset").title = "Zoom " + Math.round(view.zoom * 100) + "%";
}

function updateView() {
  updateControls();
  queueLayout();
}

function pan(dx, dy) {
  const [sx, sy] = scale();
  if (!sx || !sy) return;
  view.x = clamp(view.x + dx / sx, -radius, radius);
  view.y = clamp(view.y + dy / sy, -radius, radius);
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
$("pca-reset").addEventListener("click", () => { choosePerson(null); resetView(); });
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
  const [sx, sy] = scale(1);
  const fit = Math.min(width / ((right - left + .16) * sx), height / ((top - bottom + .16) * sy));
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
    element.dataset.label = label;
    element.addEventListener("click", () => choosePerson(personId));
  } else {
    element.setAttribute("role", "img");
  }
  element.title = label + "\nPC1  " + xy[0].toFixed(3) + "\nPC2  " + xy[1].toFixed(3);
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
    const title = group.name + " (" + handName(group.side) + ")";
    for (const [index, photo] of group.photos.entries()) {
      const dot = marker("photo", photo.xy, title + " · Shot " + (index + 1), color, group.person_id);
      dot.dataset.side = group.side;
      dot.dataset.sample = String(index + 1);
      points.append(dot);
    }
    const star = marker("template", group.template, title + " · Mean", color, group.person_id);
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
    button.textContent = person.name; button.title = person.name + " (" + person.sides.join(", ") + ")";
    button.addEventListener("click", () => choosePerson(selectedPerson === personId ? null : personId, true));
    legend.append(button);
  }
  points.append(...templates);
  plot.dispatchEvent(new CustomEvent("pca-colors", {
    bubbles: true, detail: new Map([...people].map(([id, person]) => [id, person.color])),
  }));
}

function drawQuery(query) {
  if (queryKey === query?.capture_id && $("pca-query").textContent) return;
  queryKey = query?.capture_id;
  if (queryMark) { markerPositions.delete(queryMark); queryMark.remove(); queryMark = undefined; }
  points.querySelector(".pca-match-reference")?.classList.remove("pca-match-reference");
  if (!query) { $("pca-query").textContent = "Waiting for scan"; return; }
  const matched = query.status === "matched";
  const sample = query.best_sample ? ". Shot " + query.best_sample + " scored highest" : "";
  const status = matched ? "Matched " + query.name + " (" + handName(query.side) + ")" + sample :
    query.status === "unknown" ? "No match" : "No templates";
  queryMark = marker("query-mark", query.xy, "Probe, " + status, undefined, matched ? query.id : null);
  points.append(queryMark);
  if (matched) {
    const reference = [...points.querySelectorAll(query.best_sample ? ".pca-photo" : ".pca-template")].find(element =>
      element.dataset.person === query.id && element.dataset.side === query.side &&
      (!query.best_sample || element.dataset.sample === String(query.best_sample)));
    reference?.classList.add("pca-match-reference");
  }
  const [x, y] = query.xy;
  const [sx, sy] = scale();
  if (sx && sy && (Math.abs((x + view.x) * sx) > plot.clientWidth / 2 - 16 ||
    Math.abs((y - view.y) * sy) > plot.clientHeight / 2 - 16)) {
    Object.assign(view, {x: -x, y});
  }
  $("pca-query").textContent = "Probe, " + status + (Number.isFinite(query.score) ?
    " " + (matched ? "Similarity " : "Top score ") + scoreText(query.score) + " / Threshold " + scoreText(query.threshold) : "");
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
    if (!data.available || (!data.groups.length && !data.query)) {
      displayAvailability(data.available ? "No samples for this model." : "No PCA plot available.");
      return;
    }
    radius = data.radius;
    drawGallery(data.groups);
    extentX = extentY = .18;
    for (const [marker, [x, y]] of markerPositions) {
      if (marker === queryMark) continue;
      extentX = Math.max(extentX, Math.abs(x) * 1.20);
      extentY = Math.max(extentY, Math.abs(y) * 1.30);
    }
    if (data.query) {
      extentX = Math.max(extentX, Math.abs(data.query.xy[0]) * 1.20);
      extentY = Math.max(extentY, Math.abs(data.query.xy[1]) * 1.30);
    }
    drawQuery(data.query);
    const [pc1, pc2] = data.variance.map(part => (part * 100).toFixed(1) + "%");
    for (const [id, axis, value] of [["pca-pc1", "X PC1", pc1], ["pca-pc2", "Y PC2", pc2]]) {
      const number = document.createElement("strong");
      number.textContent = value;
      $(id).replaceChildren(axis + " ", number);
    }
    const count = data.groups.reduce((sum, group) => sum + group.photos.length, 0);
    const peopleCount = new Set(data.groups.map(group => group.person_id)).size;
    const totals = [[peopleCount, peopleCount === 1 ? "person" : "people"],
      [data.groups.length, data.groups.length === 1 ? "hand" : "hands"], [count, "samples"]];
    $("pca-count").replaceChildren(...totals.map(([value, unit]) => {
      const group = document.createElement("span"), number = document.createElement("strong");
      number.textContent = value;
      group.append(number, " " + unit + " ");
      return group;
    }));
    selectFeaturePerson(selectedPerson);
    displayAvailability(""); updateView();
  } catch {
    if (request === requestNumber) displayAvailability("Unable to load PCA plot. Refresh the console.");
  }
}
