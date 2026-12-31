import { $, api, avatarNode, handName, resultCard, scoreText, setQRCode, syncSession } from "./session.js?v=20261213-workbench";
import { focusFeaturePerson, refreshFeatureMap, selectFeaturePerson } from "./feature-map.js?v=20261213-sample-points";

let token, state, sync, qrAddress, renderedResult, peopleSignature, sampleSignature, avatarUrl, configuredOrigin;
let avatarPreset = "cat", toastTimer, peoplePage = 0, managedId, enrollmentPersonId, selectedPersonId;
let editing = false, submitting = false;
const peoplePageSize = 5;
const form = $("enrollment-form");
const names = {cat:"Cat",dog:"Dog",rabbit:"Rabbit",fox:"Fox",panda:"Panda",bear:"Bear"};

function toast(text) {
  $("toast").textContent = text; $("toast").hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").hidden = true, 5000);
}
function feedback(text, error = false) {
  $("form-message").textContent = text; $("form-message").dataset.error = String(error); $("form-message").hidden = !text;
}
function makeButton(label, action, className="button secondary") {
  const button = document.createElement("button"); button.type = "button"; button.className = className; button.textContent = label;
  button.addEventListener("click", () => Promise.resolve(action()).catch(error => toast(error.message)));
  return button;
}

function chooseAvatar(key) {
  avatarPreset = key; $("person-avatar").value = "";
  if (avatarUrl) URL.revokeObjectURL(avatarUrl);
  avatarUrl = null;
  $("avatar-preview").src = `/assets/avatars/${key}.png`;
  for (const choice of $("avatar-choices").children) choice.setAttribute("aria-pressed", String(choice.dataset.avatar === key));
}

for (const [key, name] of Object.entries(names)) {
  const button = makeButton(name, () => chooseAvatar(key), "avatar-choice");
  button.dataset.avatar = key;
  button.title = name; button.setAttribute("aria-label", name); button.setAttribute("aria-pressed", String(key === avatarPreset));
  const image = document.createElement("img"); image.src = `/assets/avatars/${key}.png`; image.alt = "";
  button.replaceChildren(image); $("avatar-choices").append(button);
}
$("person-avatar").addEventListener("change", () => {
  const file = $("person-avatar").files[0]; if (!file) return;
  if (file.size > 3 * 1024 * 1024) { feedback("Choose an image up to 3 MB .", true); $("person-avatar").value = ""; return; }
  avatarPreset = null; if (avatarUrl) URL.revokeObjectURL(avatarUrl);
  $("avatar-preview").src = avatarUrl = URL.createObjectURL(file);
  for (const choice of $("avatar-choices").children) choice.setAttribute("aria-pressed", "false");
});

function enrollmentPerson() {
  return state?.people.find(person => person.id === enrollmentPersonId);
}

function updateHandAction(person = enrollmentPerson()) {
  const side = form.elements.namedItem("side").value;
  const replacing = person?.sides.includes(side) || person?.outdated_sides?.includes(side);
  $("replace-note").hidden = !replacing;
  const action = replacing ? "Replace" : person ? "Add hand" : "Enroll";
  $("send-task").textContent = side ? action + handName(side) : "Start enrollment";
}

function updateProfile() {
  const person = enrollmentPerson();
  const profile = $("selected-profile");
  profile.hidden = !person;
  profile.replaceChildren();
  if (person) {
    const name = document.createElement("strong"); name.textContent = person.name;
    profile.append(avatarNode(person, token), name);
  }
  $("new-person-fields").hidden = Boolean(person);
  $("person-name").required = !person;
  for (const side of ["left", "right"]) {
    const status = $(`hand-${side}-status`);
    const recorded = Boolean(person?.sides.includes(side));
    status.hidden = !person;
    status.dataset.recorded = String(recorded);
    status.textContent = recorded ? "Enrolled" : person?.outdated_sides?.includes(side) ? "Update" : "Empty";
  }
  updateHandAction(person);
}

$("hand-picker").addEventListener("change", () => { feedback(""); updateHandAction(); });

function prepareHand(person, side) {
  if (submitting) return;
  $("person-dialog").close();
  enrollmentPersonId = person.id;
  const choice = $(`hand-${side}`);
  choice.checked = true;
  updateProfile();
  feedback("");
  setEditing(true);
  choice.focus({preventScroll:true});
}

function setEditing(open) {
  editing = open;
  form.hidden = !open;
  $("enrollment-heading").textContent = open ? enrollmentPersonId ? "Existing person" : "New person" : "Enroll palm";
  $("close-enrollment").hidden = !open;
  const enrolling = state?.task.mode === "enroll";
  $("enrollment-panel").hidden = !open && !enrolling;
  $("enrollment-progress").hidden = open || !enrolling;
  if (!open) feedback("");
}

function renderPersonControls() {
  const person = state.people.find(person => person.id === managedId);
  if (!person) {
    $("person-dialog").close();
    return;
  }
  $("managed-person").textContent = person.name;
  const controls = document.createElement("div"); controls.className = "person-hands";
  for (const side of ["left", "right"]) {
    const outdated = person.outdated_sides?.includes(side);
    const recorded = person.sides.includes(side) || outdated;
    const hand = document.createElement("div"); hand.className = "person-hand";
    const label = document.createElement("span"); label.className = "hand-tag"; label.dataset.recorded = String(recorded);
    label.textContent = `${handName(side)} ${outdated ? "Update" : recorded ? "Enrolled" : "Empty"}`;
    const actions = document.createElement("div"); actions.className = "person-actions";
    actions.append(makeButton(recorded ? "Replace" : "Enroll", () => prepareHand(person, side)));
    if (recorded) {
      actions.append(makeButton("Delete", async () => {
        if (confirm(`Delete ${person.name} / ${handName(side)} template?`)) {
          await api(`/api/people/${person.id}/hands/${side}`, token, {method:"DELETE"});
        }
      }, "button quiet danger"));
    }
    hand.append(label, actions); controls.append(hand);
  }
  const removePerson = makeButton("Delete profile ", async () => {
    if (confirm(`Delete ${person.name} and all hand data?`)) {
      await api(`/api/people/${person.id}`, token, {method:"DELETE"});
      $("person-dialog").close();
    }
  }, "text-button danger");
  $("person-controls").replaceChildren(controls, removePerson);
}

function renderPeople() {
  const signature = JSON.stringify(state.people);
  if (signature !== peopleSignature) {
    peopleSignature = signature;
    if (selectedPersonId && !state.people.some(person => person.id === selectedPersonId)) {
      selectedPersonId = null;
      selectFeaturePerson(null);
    }
    if (enrollmentPersonId && !enrollmentPerson()) {
      enrollmentPersonId = undefined;
      if (editing) { setEditing(false); toast("Profile removed. Choose another."); }
    }
    $("people-count").textContent = `${state.people.length} people`;
    if ($("person-dialog").open) renderPersonControls();
    updateProfile();
    renderPeoplePage();
  }
}

function renderPeopleSelection() {
  const person = state.people.find(candidate => candidate.id === selectedPersonId);
  const summary = $("people-selection");
  summary.hidden = !person;
  summary.textContent = person ? person.sides.length ? `Selected  ${person.name}` : `${person.name} No samples to highlight` : "";
  for (const row of $("people-list").querySelectorAll(".person-row")) {
    if (row.dataset.person === selectedPersonId) row.setAttribute("aria-current", "true");
    else row.removeAttribute("aria-current");
  }
}

function selectPerson(personId, locate = false) {
  if (!state) return;
  const index = state.people.findIndex(person => person.id === personId);
  selectedPersonId = index >= 0 ? personId : null;
  selectFeaturePerson(selectedPersonId);
  if (locate && selectedPersonId) focusFeaturePerson(selectedPersonId);
  const targetPage = index >= 0 ? Math.floor(index / peoplePageSize) : peoplePage;
  if (targetPage === peoplePage) renderPeopleSelection();
  else { peoplePage = targetPage; renderPeoplePage(); }
}

function renderPeoplePage() {
  const pages = Math.max(1, Math.ceil(state.people.length / peoplePageSize));
  peoplePage = Math.max(0, Math.min(peoplePage, pages - 1));
  $("people-pages").hidden = pages === 1;
  $("people-page").textContent = `${peoplePage + 1} / ${pages}`;
  $("people-prev").disabled = peoplePage === 0;
  $("people-next").disabled = peoplePage === pages - 1;
  $("people-list").replaceChildren();
  if (!state.people.length) {
    const empty = document.createElement("p"); empty.className = "helper"; empty.textContent = "No profiles yet."; $("people-list").append(empty);
  }
  const start = peoplePage * peoplePageSize;
  for (const person of state.people.slice(start, start + peoplePageSize)) {
    const entry = document.createElement("div"); entry.className = "person-entry";
    const row = makeButton(person.name, () => selectPerson(person.id, true), "person-row");
    row.dataset.person = person.id;
    row.setAttribute("aria-label", `Locate  ${person.name}`);
    const manage = makeButton("Manage", () => {
      selectPerson(person.id);
      managedId = person.id;
      renderPersonControls();
      $("person-dialog").showModal();
    }, "person-manage");
    manage.setAttribute("aria-label", `Manage ${person.name}  templates`);
    manage.setAttribute("aria-haspopup", "dialog");
    const meta = document.createElement("span"); meta.className = "person-meta";
    const name = document.createElement("strong"); name.textContent = person.name; name.title = person.name;
    const hands = document.createElement("span"); hands.className = "person-side-summary";
    for (const side of ["left", "right"]) {
      const outdated = person.outdated_sides?.includes(side);
      const recorded = person.sides.includes(side) || outdated;
      const label = document.createElement("span"); label.className = "hand-tag"; label.dataset.recorded=String(recorded);
      label.textContent = `${handName(side)} ${outdated ? "Update" : recorded ? "✓" : "—"}`;
      label.setAttribute("aria-label", `${handName(side)}: ${outdated ? "Update" : recorded ? "Enrolled" : "Empty"}`);
      hands.append(label);
    }
    meta.append(name, hands);
    row.replaceChildren(avatarNode(person, token), meta);
    entry.append(row, manage); $("people-list").append(entry);
  }
  renderPeopleSelection();
}

$("pca-plot").closest(".pca-panel").addEventListener("pca-select", event => {
  selectPerson(event.detail.personId, event.detail.locate);
});
$("people-prev").addEventListener("click", () => { peoplePage--; renderPeoplePage(); });
$("people-next").addEventListener("click", () => { peoplePage++; renderPeoplePage(); });
$("new-person").addEventListener("click", () => {
  if (enrollmentPersonId || !editing) {
    $("hand-left").checked = false;
    $("hand-right").checked = false;
  }
  enrollmentPersonId = undefined;
  updateProfile(); feedback(""); setEditing(true); $("person-name").focus({preventScroll:true});
});
$("close-enrollment").addEventListener("click", () => { setEditing(false); $("new-person").focus(); });
$("open-debug").addEventListener("click", () => {
  $("debug-panel").showModal();
});

function renderSamples() {
  const signature = JSON.stringify([state.task.id, state.samples.map(s=>s.id), state.processing, state.retakes, state.busy]);
  if (signature === sampleSignature) return;
  sampleSignature = signature; $("samples").replaceChildren();
  for (let index=0;index<3;index++) {
    const sample = state.samples.find(s => s.slot === index);
    const item = document.createElement("div"); item.className = "sample-item";
    if (sample) {
      const image = document.createElement("img"); image.src = sample.debug.roi; image.alt = `Shot ${index+1} crop ROI`;
      const remove = makeButton("Retake", () => api(`/api/studio/samples/${sample.id}`, token, {method:"DELETE"}), "");
      remove.disabled = state.busy; item.append(image, remove);
    } else {
      const placeholder = document.createElement("span"); placeholder.className = "sample-placeholder";
      const number = document.createElement("strong"); number.textContent = `Shot ${index + 1}`;
      const label = document.createElement("span");
      label.textContent = state.processing.includes(index) ? "Processing" : state.retakes[index] ? "Retake" : "Pending";
      placeholder.append(number, label); item.append(placeholder);
    }
    $("samples").append(item);
  }
}

function renderDebug(result) {
  const debug = result?.debug;
  for (const [id,key] of [["debug-original","original"],["debug-roi","roi"]]) {
    $(id).hidden = !debug; if (debug) $(id).src = debug[key];
  }
  $("top-candidates").replaceChildren();
  for (const candidate of result?.top_k || []) {
    const row = document.createElement("div"); row.className="candidate";
    const label = document.createElement("div"); label.className="candidate-label";
    const name = document.createElement("span"); name.textContent=`${candidate.name} · ${handName(candidate.side)}`;
    const score = document.createElement("span"); score.textContent = scoreText(candidate.score); label.append(name,score);
    const track = document.createElement("div"); track.className="score-track";
    const fill = document.createElement("div"); fill.className="score-fill"; fill.style.width=`${(candidate.score+1)*50}%`;
    const threshold = document.createElement("span"); threshold.className="threshold-line"; threshold.style.left=`${((result.threshold??state.threshold)+1)*50}%`;
    threshold.title=`Threshold ${scoreText(result.threshold??state.threshold)}`; track.append(fill, threshold);
    row.append(label,track);
    if (candidate.sample_scores) {
      const scores = document.createElement("p");
      scores.className = "helper";
      scores.textContent = candidate.sample_scores.map((value, i) =>
        `Shot ${i+1} ${scoreText(value)}${candidate.best_sample === i+1 ? " (best)" : ""}`).join(" ");
      row.append(scores);
    }
    $("top-candidates").append(row);
  }
  const scale = document.createElement("div"); scale.className="score-scale";
  if (result?.top_k?.length) {
    for (const text of ["−1", "0", "1 · Red line = threshold"]) { const label=document.createElement("span"); label.textContent=text; scale.append(label); }
    $("top-candidates").append(scale);
  } else { const p=document.createElement("p"); p.className="helper"; p.textContent=result?.status==="empty"?"No enrolled palms to compare.":"Scan to see scores."; $("top-candidates").append(p); }
  $("debug-timing").textContent = debug ? `Crop ${debug.crop_ms} ms · Embedding ${debug.embedding_ms} ms · Server time ${result.server_ms} ms` : "";
}

function renderMatchScore(result) {
  const scored = ["matched", "unknown"].includes(result?.status) &&
    Number.isFinite(result.score) && Number.isFinite(result.threshold);
  $("match-score").hidden = !scored;
  if (!scored) return;
  $("match-score-value").textContent = `${result.status === "matched" ? "Similarity" : "Top score"} ${scoreText(result.score)}`;
  $("match-threshold").textContent = `Threshold ${scoreText(result.threshold)}`;
  const position = value => `${(Math.max(-1, Math.min(1, value)) + 1) * 50}%`;
  $("match-score-fill").style.width = position(result.score);
  $("match-threshold-marker").style.left = position(result.threshold);
}

function render(next) {
  if (state && next.sequence < state.sequence) return;
  const projectionChanged = !state || state.latest?.capture_id !== next.latest?.capture_id ||
    JSON.stringify(next.people) !== peopleSignature;
  state = next;
  if (projectionChanged && document.body.dataset.view === "work") void refreshFeatureMap(token);
  for (const id of ["phone-status", "card-phone-status"]) {
    $(id).textContent = state.phone_connected ? "Connected" : "Waiting for a device";
    $(id).dataset.connected = String(state.phone_connected);
  }
  $("pair-card").dataset.connected = String(state.phone_connected);
  $("unpair").hidden = !state.phone_connected;
  $("open-local-scanner").href = state.local_scanner_url || "/scan";
  $("tunnel-status").textContent = state.tunnel.message;
  $("model-info").textContent = `Encoder ${state.model}`;
  $("threshold-info").textContent = `Threshold ${scoreText(state.threshold)}`;
  const enrolling = state.task.mode === "enroll";
  $("mode-label").textContent = enrolling ? "Enrollment" : "Identify";
  form.hidden = !editing;
  $("enrollment-panel").hidden = !editing && !enrolling;
  $("enrollment-progress").hidden = editing || !enrolling;
  $("task-label").textContent = enrolling ? `${state.task.name} · ${handName(state.task.side)}` : "";
  $("task-count").textContent = `Ready ${state.samples.length} / 3${state.phone_connected ? "" : " · Waiting for device"}`;
  $("new-person").disabled = state.busy || submitting;
  $("close-enrollment").disabled = submitting;
  $("send-task").disabled = state.busy || submitting;
  $("profile-fields").disabled = state.busy || submitting;
  renderPeople(); renderSamples();
  const result = state.busy ? {status: "processing"} : state.latest;
  const resultKey = result?.capture_id || (state.busy ? "processing" : `idle-${state.task.id}`);
  if (renderedResult !== resultKey) {
    renderedResult = resultKey;
    resultCard($("main-result"), result || (enrolling ? {status: "enrollment_wait"} : null), token, {showScore:false});
    renderDebug(result);
    renderMatchScore(result);
  }
  $("session-notice").textContent = result ? "" : state.notice;
  $("timing").textContent = Number.isFinite(result?.server_ms) ? `Server ${Math.round(result.server_ms)} ms` : "";
  $("copy-link").disabled = !state.phone_url;
  $("tunnel-status").dataset.status = state.tunnel.status;
  if (configuredOrigin !== state.public_url) {
    configuredOrigin = state.public_url;
    $("public-url").value = state.public_url || "";
  }
  if (qrAddress !== state.phone_url) {
    const address = qrAddress = state.phone_url;
    $("pair-qr").dataset.url = address || ""; $("pair-qr").hidden = true;
    $("qr-message").hidden = false;
    $("phone-link").hidden = !address;
    if (address) {
      $("qr-message").textContent="Preparing QR code…";
      setQRCode($("pair-qr"), address, token).then(()=> {
        if (qrAddress === address) $("qr-message").hidden=true;
      }).catch(error=> { if (qrAddress === address) $("qr-message").textContent=error.message; });
      $("phone-link").href = address; $("phone-link").textContent = `${state.public_url}/scan`;
    } else {
      $("phone-link").removeAttribute("href"); $("phone-link").textContent="";
      $("qr-message").textContent="Set up the HTTPS domain or select Use webcam below.";
    }
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (submitting || !state || state.busy) return;
  if (state?.task.mode === "enroll" && state.samples.length && !confirm("Discard unsaved samples and switch tasks?")) return;
  const person = enrollmentPerson();
  const side = form.elements.namedItem("side").value;
  const data = new FormData(); data.set("side",side);
  if (person) { data.set("person_id",person.id); data.set("replace",String(person.sides.includes(side) || Boolean(person.outdated_sides?.includes(side)))); }
  else {
    data.set("name",$("person-name").value.trim());
    const file = $("person-avatar").files[0];
    if (file) data.set("avatar",file);
  }
  submitting = true;
  const preset = !person && !data.has("avatar") ? avatarPreset : null;
  render(state);
  try {
    if (preset) {
      try {
        const response = await fetch(`/assets/avatars/${preset}.png`);
        if (!response.ok) throw new Error();
        data.set("avatar",await response.blob(),`${preset}.png`);
      } catch { feedback("Avatar unavailable. Reload or upload a photo.",true); return; }
    }
    const next = await api("/api/studio/enrollment",token,{method:"POST",body:data});
    render(next);
    if (!person) { form.reset(); chooseAvatar("cat"); updateHandAction(); }
    setEditing(false);
  }
  catch(error) { feedback(error.message,true); }
  finally { submitting = false; render(state); }
});

async function identifyMode() {
  if (state?.task.mode==="enroll" && state.samples.length && !confirm("End enrollment and discard unsaved samples?")) return;
  try { render(await api("/api/studio/identify-mode",token,{method:"POST"})); feedback(""); }
  catch(error) { toast(error.message); }
}
$("cancel-task").addEventListener("click",identifyMode);
$("copy-link").addEventListener("click",async()=> {
  try { await navigator.clipboard.writeText(state.phone_url); toast("Pairing link copied."); }
  catch { toast("Copy the link below the QR code."); }
});
$("unpair").addEventListener("click",async()=> {
  if (!confirm("Disconnect this phone and issue a new QR code? Pending samples will be lost.")) return;
  try { await api("/api/studio/unpair",token,{method:"POST"}); } catch(error) { toast(error.message); }
});
$("connection-form").addEventListener("submit",async event=> {
  event.preventDefault();
  try { await api("/api/studio/connection",token,{method:"POST",body:{public_url:$("public-url").value}}); }
  catch(error) { toast(error.message); }
});
$("view-toggle").addEventListener("click",()=> {
  const demo = document.body.dataset.view !== "demo";
  document.body.dataset.view = demo ? "demo":"work";
  $("view-toggle").textContent = demo ? "Console":"Present";
  $("view-toggle").setAttribute("aria-pressed",String(demo));
  if (!demo && token) void refreshFeatureMap(token);
});
window.addEventListener("pagehide",()=>sync?.close());

resultCard($("main-result"),null,"");
try {
  const bootstrap = await api("/api/studio/bootstrap"); token = bootstrap.controller_token; render(bootstrap.state);
  sync = syncSession(token,"controller",render,(connected,message)=> {
    if (!connected) $("session-notice").textContent = message;
  });
} catch(error) {
  $("session-notice").textContent=error.message; feedback(error.message,true);
  $("send-task").disabled=true; $("copy-link").disabled=true;
  $("qr-message").textContent="Connection failed. Check the server log.";
  $("pca-status").textContent="Server offline.";
}
