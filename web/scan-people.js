import { $, api, avatarNode, handName } from "./session.js?v=shutter-1";

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function handStatus(person, side) {
  if (person.fused_sides?.includes(side)) return ["仅均值", "recorded"];
  if (person.sides.includes(side)) return ["已录入", "recorded"];
  if (person.outdated_sides?.includes(side)) return ["需重录", "outdated"];
  return ["待录入", ""];
}

// Resize a camera roll photo locally before attaching it to the enrollment.
async function squareAvatar(file) {
  const image = await createImageBitmap(file);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 256;
  const ctx = canvas.getContext("2d");
  const size = Math.min(image.width, image.height);
  ctx.fillStyle = "#e4edff";
  ctx.fillRect(0, 0, 256, 256);
  ctx.drawImage(image, (image.width-size)/2, (image.height-size)/2, size, size, 0, 0, 256, 256);
  image.close();
  return new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", .9));
}

export function setupDirectory({token, session, snapshot}) {
  const panel = $("people-panel"), search = $("people-search"), form = $("person-create");
  const title = $("people-title"), error = $("people-error"), name = $("new-name");
  const pages = ["directory", "person-create", "person-detail", "people-confirm"];
  let page, people = [], selected, confirmAction, saving = false, loadId = 0, avatar, avatarId = 0;
  let fromHome = false;
  const headers = () => ({"X-Scanner-Key": session().scannerKey, "X-Task-Id": snapshot().task.id});
  const portrait = person => {
    const node = avatarNode(person, token, "monogram", headers());
    const code = person.name.match(/^MPD (\d+)$/)?.[1];
    if (code) {
      node.textContent = code;
      node.classList.add("sample-code");
    }
    node.setAttribute("aria-hidden", "true");
    return node;
  };
  const enrolling = () => snapshot().task.mode === "enroll";

  function show(id, heading) {
    page = id;
    error.textContent = "";
    title.textContent = heading;
    for (const other of pages) $(other).hidden = other !== page;
    $("people-back").hidden = page === "directory" || fromHome;
    panel.querySelector(".directory-body").scrollTop = 0;
    updateTask();
    title.focus();
  }

  function updateTask() {
    const {task, samples, processing, busy} = snapshot();
    $("ongoing").hidden = !enrolling() || page === "people-confirm";
    $("ongoing-label").textContent = enrolling()
      ? `${task.name}（${handName(task.side)}）已处理 ${samples.length} / 3 张，处理中 ${processing.length} 张` : "";
    $("add-person").disabled = enrolling() || busy;
    $("cancel-enroll").disabled = busy;
    for (const button of $("person-detail").querySelectorAll("button")) button.disabled = enrolling() || busy;
  }

  function showList() {
    selected = null;
    $("person-detail").replaceChildren();
    show("directory", "人员管理");
    drawList();
  }

  function drawList() {
    const query = search.value.trim().toLocaleLowerCase();
    const visible = people.filter(person => person.name.toLocaleLowerCase().includes(query));
    $("people-count").textContent = visible.length ? (query ? `找到 ${visible.length} 人` : `已登记 ${visible.length} 人`)
      : query ? "没有找到该姓名" : "人员库为空，点「新增人员」录入第一只手。";
    const rows = visible.map(person => {
      const row = element("button", "", "person-row");
      row.type = "button";
      const label = element("span", person.name), hands = element("small");
      for (const side of ["left","right"]) {
        const [status, style] = handStatus(person, side);
        hands.append(element("span", handName(side) + " " + status, style));
      }
      label.append(hands);
      const arrow = $("people-back").firstElementChild.cloneNode(true);
      arrow.style.transform = "rotate(180deg)";
      row.append(portrait(person), label, arrow);
      row.onclick = () => detail(person);
      return row;
    });
    $("directory-rows").replaceChildren(...rows);
  }

  async function load() {
    const id = ++loadId;
    $("retry-people").hidden = true;
    error.textContent = "";
    $("people-count").textContent = "正在读取人员库…";
    try {
      const list = await api("/api/people", token, {headers: headers()});
      if (id !== loadId || !panel.open) return;
      people = list;
      drawList();
      if (selected) {
        const person = people.find(item => item.id === selected.id);
        if (person) detail(person);
        else showList();
      }
    } catch (e) {
      if (id !== loadId || !panel.open) return;
      $("people-count").textContent = "";
      error.textContent = e.message;
      $("retry-people").hidden = false;
    }
  }

  function detail(person) {
    selected = person;
    const target = $("person-detail"), profile = element("div", "", "profile-top");
    profile.append(portrait(person), element("strong", person.name));
    target.replaceChildren(profile);
    if (person.fused_sides?.length) {
      target.append(element("p", "标有「仅均值」的手仍可识别，重录后可逐张比对。", "directory-hint"));
    }
    for (const side of ["left", "right"]) {
      const row = element("div", "", "hand-record"), label = element("strong", handName(side));
      const [status, style] = handStatus(person, side);
      label.append(element("small", status, style));
      const record = element("button", style ? "重录" : "录入");
      const who = `${person.name}的${handName(side)}`;
      record.setAttribute("aria-label", record.textContent + who);
      record.onclick = () => {
        const enroll = () => begin({person_id: person.id, side, replace: Boolean(style)});
        if (style) confirm("重录掌纹", `重录${who}？三张照片通过后才会替换旧掌纹。`, "开始重录", enroll, false);
        else enroll();
      };
      row.append(label, record);
      if (style) {
        const remove = element("button", "删除", "danger");
        remove.setAttribute("aria-label", "删除" + who);
        remove.onclick = () => confirm("删除掌纹", `删除${who}掌纹？人员档案会保留，删除后需重新录入。`,
          "删除掌纹", () => removeRecord(person.id + "/hands/" + side));
        row.append(remove);
      }
      target.append(row);
    }
    const remove = element("button", "删除人员", "danger");
    remove.id = "remove-person";
    remove.onclick = () => confirm("删除人员", `将永久删除「${person.name}」的档案、头像和全部掌纹。`,
      "删除人员", () => removeRecord(person.id));
    target.append(remove);
    show("person-detail", "掌纹管理");
  }

  function confirm(heading, message, label, action, destructive = true) {
    confirmAction = action;
    $("confirm-copy").textContent = message;
    $("confirm-yes").textContent = label;
    $("confirm-yes").className = destructive ? "danger" : "primary-action";
    show("people-confirm", heading);
    $("confirm-no").focus();
  }

  async function change(path, method, body) {
    if (saving || !panel.open) return;
    saving = true;
    panel.setAttribute("aria-busy", "true");
    $("people-saving").hidden = false;
    $("people-close").disabled = $("people-back").disabled = true;
    panel.querySelector(".directory-body").inert = true;
    error.textContent = "";
    const connection = session().scannerKey;
    try {
      const result = await api(path, token, {method, headers: headers(), body, signal: AbortSignal.timeout(20000)});
      if (panel.open && connection === session().scannerKey) return result;
    } catch (e) {
      error.textContent = e.name === "TimeoutError" ? "请求超时，请核对采集进度后重试。" : e.message;
      panel.querySelector(".directory-body").scrollTop = 0;
    } finally {
      panel.removeAttribute("aria-busy");
      $("people-saving").hidden = true;
      $("people-close").disabled = $("people-back").disabled = false;
      panel.querySelector(".directory-body").inert = false;
      saving = false;
    }
  }

  async function removeRecord(path) {
    if (!await change("/api/people/" + path, "DELETE")) return;
    people = [];
    showList();
    await load();
  }

  async function begin(fields) {
    const data = new FormData();
    for (const [key,value] of Object.entries(fields)) data.set(key, value);
    if (!fields.person_id && avatar) data.set("avatar", avatar, "avatar.jpg");
    const next = await change("/api/studio/enrollment", "POST", data);
    if (!next) return;
    session().applyState(next);
    panel.close();
  }

  function resetAvatar() {
    avatarId++;
    avatar = null;
    $("new-avatar").value = "";
    $("clear-avatar").hidden = true;
    $("avatar-preview").textContent = Array.from(name.value.trim())[0] || "姓";
    form.querySelector("[type=submit]").disabled = false;
  }
  $("choose-avatar").onclick = () => $("new-avatar").click();
  $("clear-avatar").onclick = resetAvatar;
  $("new-avatar").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    const id = ++avatarId;
    form.querySelector("[type=submit]").disabled = true;
    error.textContent = "";
    try {
      const blob = await squareAvatar(file);
      if (id !== avatarId) return;
      if (!blob) throw new Error();
      avatar = blob;
      const image = new Image();
      image.alt = "";
      image.onload = () => URL.revokeObjectURL(image.src);
      image.src = URL.createObjectURL(blob);
      $("avatar-preview").replaceChildren(image);
      $("clear-avatar").hidden = false;
    } catch {
      if (id === avatarId) error.textContent = "头像读取失败，请选择 JPG、PNG 或 WebP 图片。";
    } finally {
      if (id === avatarId) form.querySelector("[type=submit]").disabled = false;
    }
  };
  name.oninput = () => {
    name.setCustomValidity("");
    if (!avatar) $("avatar-preview").textContent = Array.from(name.value.trim())[0] || "姓";
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (!name.value.trim()) {
      name.setCustomValidity("请填写姓名或昵称");
      name.reportValidity();
      return;
    }
    begin({name: name.value.trim(), side: form.elements.side.value});
  };
  function createPerson() {
    form.reset();
    name.setCustomValidity("");
    resetAvatar();
    show("person-create", "新增人员");
    name.focus();
  }
  const cancelEnrollment = () => confirm("取消录入", "将清空本次未保存的照片，已有档案保留。", "取消录入", async () => {
    const next = await change("/api/studio/identify-mode", "POST");
    if (next) {
      session().applyState(next);
      if (fromHome) panel.close();
      else showList();
    }
  });
  $("add-person").onclick = createPerson;
  $("cancel-enroll").onclick = cancelEnrollment;
  $("continue-enroll").onclick = () => panel.close();
  $("confirm-yes").onclick = () => confirmAction();
  $("people-back").onclick = $("confirm-no").onclick = () => {
    if (saving) return;
    if (fromHome) dismiss();
    else if (page === "people-confirm" && selected) detail(selected);
    else showList();
  };
  search.oninput = drawList;
  $("retry-people").onclick = load;
  $("open-people").onclick = () => {
    fromHome = false;
    panel.showModal();
    showList();
    load();
  };
  $("home-enroll").onclick = () => {
    fromHome = true;
    panel.showModal();
    createPerson();
  };
  $("home-cancel").onclick = () => {
    fromHome = true;
    panel.showModal();
    cancelEnrollment();
  };
  function dismiss() {
    if (saving || panel.inert) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || !panel.animate) {
      panel.close();
      return;
    }
    panel.inert = true;
    const exit = panel.animate([{opacity: 1}, {opacity: 0, transform: "translateY(22px)"}],
      {duration: 160, easing: "ease-in"});
    exit.onfinish = () => {
      if (panel.open && panel.inert) panel.close();
      panel.inert = false;
    };
  }
  $("people-close").onclick = dismiss;
  panel.oncancel = event => {
    event.preventDefault();
    if (saving || panel.inert) return;
    if (page === "directory") dismiss();
    else $("people-back").click();
  };
  panel.onclose = () => {
    panel.inert = false;
    loadId++;
    people = [];
    selected = confirmAction = null;
    search.value = "";
    form.reset();
    resetAvatar();
    $("directory-rows").replaceChildren();
    $("person-detail").replaceChildren();
    $("confirm-copy").textContent = $("ongoing-label").textContent = "";
  };
  return (previous, next) => {
    if (!panel.open) return;
    if (!saving && previous?.task.id !== next.task.id) {
      if (fromHome) { panel.close(); return; }
      showList();
    }
    updateTask();
    if (!saving && previous?.people_revision !== next.people_revision) load();
  };
}
