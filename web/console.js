import { $, api, avatarNode, handName, resultCard, scoreText, setQRCode, syncSession } from "./session.js?v=20261203-cleanup";

let token, state, sync, qrAddress, renderedResult, peopleSignature, sampleSignature, avatarUrl, configuredOrigin;
let avatarPreset = "cat", toastTimer;
const form = $("enrollment-form");
const names = {cat:"小猫",dog:"小狗",rabbit:"兔子",fox:"狐狸",panda:"熊猫",bear:"小熊"};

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

for (const [key, name] of Object.entries(names)) {
  const button = makeButton(name, () => {
    avatarPreset = key; $("person-avatar").value = "";
    if (avatarUrl) URL.revokeObjectURL(avatarUrl);
    $("avatar-preview").src = `/assets/avatars/${key}.png`;
    for (const choice of $("avatar-choices").children) choice.setAttribute("aria-pressed", String(choice === button));
  }, "avatar-choice");
  button.title = name; button.setAttribute("aria-label", name); button.setAttribute("aria-pressed", String(key === avatarPreset));
  const image = document.createElement("img"); image.src = `/assets/avatars/${key}.png`; image.alt = "";
  button.replaceChildren(image); $("avatar-choices").append(button);
}
$("person-avatar").addEventListener("change", () => {
  const file = $("person-avatar").files[0]; if (!file) return;
  if (file.size > 3 * 1024 * 1024) { feedback("头像请选择 3 MB 以内的图片。", true); $("person-avatar").value = ""; return; }
  avatarPreset = null; if (avatarUrl) URL.revokeObjectURL(avatarUrl);
  $("avatar-preview").src = avatarUrl = URL.createObjectURL(file);
  for (const choice of $("avatar-choices").children) choice.setAttribute("aria-pressed", "false");
});

function updateFields() {
  const id = $("existing-person").value;
  const person = state?.people.find(person => person.id === id);
  $("new-person-fields").hidden = Boolean(id); $("person-name").required = !id;
  const recorded = person?.sides.includes($("person-side").value);
  $("replace-field").hidden = !recorded;
  if (!recorded) $("replace-hand").checked = false;
}
$("existing-person").addEventListener("change", () => { $("replace-hand").checked = false; updateFields(); });
$("person-side").addEventListener("change", () => { $("replace-hand").checked = false; updateFields(); });

function prepareHand(person, side, replace) {
  document.body.dataset.view = "work"; $("view-toggle").textContent = "演示模式"; $("view-toggle").setAttribute("aria-pressed", "false");
  $("existing-person").value = person.id; $("person-side").value = side; updateFields();
  $("replace-hand").checked = replace;
  feedback(`已选择${person.name}的${handName(side)}，确认后下发到手机。`);
  form.scrollIntoView({behavior:"smooth",block:"center"});
}

function renderPeople() {
  const signature = JSON.stringify(state.people);
  if (signature === peopleSignature) return;
  peopleSignature = signature;
  const selected = $("existing-person").value;
  $("existing-person").replaceChildren(new Option("新建人物", ""));
  $("people-list").replaceChildren(); $("people-count").textContent = `${state.people.length} 人`;
  if (!state.people.length) {
    const empty = document.createElement("p"); empty.className = "helper"; empty.textContent = "还没有人物档案，填写上方资料开始录入。"; $("people-list").append(empty);
  }
  for (const person of state.people) {
    $("existing-person").append(new Option(person.name, person.id));
    const row = document.createElement("article"); row.className = "person-row";
    const heading = document.createElement("div"); heading.className = "person-heading";
    const meta = document.createElement("div"); meta.className = "person-meta";
    const name = document.createElement("strong"); name.textContent = person.name;
    const hands = document.createElement("small"); hands.textContent = person.sides.length ? person.sides.map(handName).join(" · ") : "待录入当前模型的掌纹";
    meta.append(name, hands); heading.append(avatarNode(person, token), meta);
    const controls = document.createElement("div"); controls.className = "person-hands";
    for (const side of ["left", "right"]) {
      const recorded = person.sides.includes(side);
      const hand = document.createElement("div"); hand.className = "person-hand";
      const label = document.createElement("span"); label.className = "hand-tag"; label.dataset.recorded=String(recorded);
      label.textContent = `${handName(side)} · ${recorded ? "已录入" : "待录入"}`;
      const actions = document.createElement("div"); actions.className = "person-actions";
      const record = makeButton(recorded ? "重录" : "录入", () => prepareHand(person, side, recorded));
      record.setAttribute("aria-label",`${recorded ? "重录" : "录入"}${person.name}的${handName(side)}`);
      actions.append(record);
      if (recorded) {
        const remove = makeButton("删除", async () => {
          if (confirm(`删除${person.name}的${handName(side)}模板？`)) await api(`/api/people/${person.id}/hands/${side}`, token, {method:"DELETE"});
        }, "button quiet danger");
        remove.setAttribute("aria-label",`删除${person.name}的${handName(side)}模板`); actions.append(remove);
      }
      hand.append(label,actions); controls.append(hand);
    }
    const removePerson = makeButton("删除人物", async () => {
      if (confirm(`删除${person.name}的档案和全部掌纹？`)) await api(`/api/people/${person.id}`, token, {method:"DELETE"});
    }, "text-button danger");
    removePerson.setAttribute("aria-label",`删除人物${person.name}`);
    const footer = document.createElement("div"); footer.className="person-footer"; footer.append(removePerson);
    row.append(heading,controls,footer); $("people-list").append(row);
  }
  if (state.people.some(person => person.id === selected)) $("existing-person").value = selected;
  updateFields();
}

function renderSamples() {
  const signature = JSON.stringify([state.task.id, state.samples.map(s=>s.id), state.busy]);
  if (signature === sampleSignature) return;
  sampleSignature = signature; $("samples").replaceChildren();
  for (let index=0;index<3;index++) {
    const sample = state.samples[index];
    const item = document.createElement("div"); item.className = "sample-item";
    if (sample) {
      const image = document.createElement("img"); image.src = sample.debug.roi; image.alt = `第 ${index+1} 张掌心 ROI`;
      const remove = makeButton("重拍", () => api(`/api/studio/samples/${sample.id}`, token, {method:"DELETE"}), "");
      remove.disabled = state.busy; item.append(image, remove);
    } else item.textContent = String(index+1);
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
    threshold.title=`阈值 ${scoreText(result.threshold??state.threshold)}`; track.append(fill, threshold);
    row.append(label,track); $("top-candidates").append(row);
  }
  const scale = document.createElement("div"); scale.className="score-scale";
  if (result?.top_k?.length) {
    for (const text of ["−1", "0", "1 · 红线为阈值"]) { const label=document.createElement("span"); label.textContent=text; scale.append(label); }
    $("top-candidates").append(scale);
  } else { const p=document.createElement("p"); p.className="helper"; p.textContent=result?.status==="empty"?"人员库暂无可比较的掌纹。":"拍摄识别后显示候选人分数。"; $("top-candidates").append(p); }
  $("debug-timing").textContent = debug ? `定位与裁剪 ${debug.crop_ms} ms · 特征提取 ${debug.embedding_ms} ms · 服务端处理 ${result.server_ms} ms` : "";
}

function render(next) {
  state = next;
  for (const id of ["phone-status", "card-phone-status"]) {
    $(id).textContent = state.phone_connected ? "采集端已连接" : "等待采集端连接";
    $(id).dataset.connected = String(state.phone_connected);
  }
  $("unpair").hidden = !state.phone_connected;
  $("open-local-scanner").href = state.local_scanner_url || "/scan";
  $("tunnel-status").textContent = state.tunnel.message;
  $("session-notice").textContent = state.notice;
  $("model-info").textContent = `特征模型 ${state.model}`;
  $("threshold-info").textContent = `当前识别阈值 ${scoreText(state.threshold)}`;
  const enrolling = state.task.mode === "enroll";
  $("mode-label").textContent = enrolling ? `正在录入 · ${state.task.name}` : "刷掌识别";
  $("identify-mode").hidden = !enrolling; $("enrollment-progress").hidden = !enrolling;
  $("task-label").textContent = enrolling ? `${state.task.name} · ${handName(state.task.side)}` : "";
  $("task-count").textContent = `已通过 ${state.samples.length} / 3 张${state.phone_connected ? "" : " · 等待手机连接"}`;
  $("send-task").disabled = state.busy;
  $("profile-fields").disabled = state.busy;
  renderPeople(); renderSamples();
  const resultKey = state.latest?.capture_id || "empty";
  if (renderedResult !== resultKey) {
    renderedResult = resultKey; resultCard($("main-result"), state.latest, token); renderDebug(state.latest);
  }
  $("timing").textContent = state.busy ? "正在处理…" : state.latest ? `${Math.round(state.latest.server_ms)} ms 服务端` : "";
  $("copy-link").disabled = !state.phone_url;
  $("tunnel-status").dataset.status = state.tunnel.status;
  if (configuredOrigin !== state.public_url) {
    configuredOrigin = state.public_url;
    $("public-url").value = state.public_url || "";
    if (!state.public_url) $("connection-settings").open = true;
  }
  if (qrAddress !== state.phone_url) {
    const address = qrAddress = state.phone_url;
    $("pair-qr").dataset.url = address || ""; $("pair-qr").hidden = true;
    $("qr-message").hidden = false;
    $("phone-link").hidden = !address;
    if (address) {
      $("qr-message").textContent="正在准备二维码…";
      setQRCode($("pair-qr"), address, token).then(()=> {
        if (qrAddress === address) $("qr-message").hidden=true;
      }).catch(error=> { if (qrAddress === address) $("qr-message").textContent=error.message; });
      $("phone-link").href = address; $("phone-link").textContent = `${state.public_url}/scan`;
    } else {
      $("phone-link").removeAttribute("href"); $("phone-link").textContent="";
      $("qr-message").textContent="暂未设置 HTTPS 域名；可直接点下方「电脑摄像头采集」，或展开设置填写域名。";
    }
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (state?.task.mode === "enroll" && state.samples.length && !confirm("切换采集任务将清空当前尚未保存的样本，继续吗？")) return;
  const personId = $("existing-person").value;
  if (personId && !$("replace-field").hidden && !$("replace-hand").checked) { feedback("这只手已录入。重新采集时请勾选更新模板。", true); return; }
  const data = new FormData(); data.set("side",$("person-side").value);
  if (personId) { data.set("person_id",personId); data.set("replace",String($("replace-hand").checked)); }
  else {
    data.set("name",$("person-name").value.trim());
    const file = $("person-avatar").files[0];
    if (file) data.set("avatar",file);
    else if (avatarPreset) {
      try {
        const response = await fetch(`/assets/avatars/${avatarPreset}.png`);
        if (!response.ok) throw new Error();
        data.set("avatar",await response.blob(),`${avatarPreset}.png`);
      } catch { feedback("头像加载失败，请刷新页面或选择上传头像。",true); return; }
    }
  }
  $("send-task").disabled = true;
  try { await api("/api/studio/enrollment",token,{method:"POST",body:data}); feedback("任务已下发，请在手机上拍摄三张掌心照片。"); }
  catch(error) { feedback(error.message,true); }
  finally { $("send-task").disabled = state?.busy || false; }
});

async function identifyMode() {
  if (state?.task.mode==="enroll" && state.samples.length && !confirm("结束这次采集并清空未保存样本？")) return;
  try { await api("/api/studio/identify-mode",token,{method:"POST"}); feedback(""); }
  catch(error) { toast(error.message); }
}
$("cancel-task").addEventListener("click",identifyMode); $("identify-mode").addEventListener("click",identifyMode);
$("copy-link").addEventListener("click",async()=> {
  try { await navigator.clipboard.writeText(state.phone_url); toast("手机配对链接已复制。"); }
  catch { toast("请选中二维码下方的入口链接复制。"); }
});
$("unpair").addEventListener("click",async()=> {
  if (!confirm("断开当前手机并生成新的配对二维码？正在采集的样本会清空。")) return;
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
  $("view-toggle").textContent = demo ? "工作台模式":"演示模式";
  $("view-toggle").setAttribute("aria-pressed",String(demo));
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
  $("qr-message").textContent="本地服务连接失败，请查看启动终端。";
}
