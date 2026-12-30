export const $ = id => document.getElementById(id);
export const handName = side => side === "left" ? "左手" : "右手";
export const scoreText = value => Number.isFinite(value) ? value.toFixed(3) : "—";
export const enrollmentPose = completed => ["掌心正对镜头", "稍微靠近", "稍微退回"][completed];

export async function api(path, token, options = {}) {
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = options.body;
  if (body && !(body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(body);
  }
  const response = await fetch(path, { ...options, body, headers, cache: "no-store" });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = result.detail;
    const error = new Error(typeof detail === "string" ? detail : detail?.message || "操作未完成，请稍后重试。");
    error.status = response.status;
    error.state = result.state;
    throw error;
  }
  return result;
}

export function syncSession(token, role, onState, onConnection) {
  let scannerKey = "";
  const key = `palmverify-${role}-client`;
  const clientId = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, clientId);
  let socket, timer, heartbeat, lastSeen = 0, stopped = false, sequence = -1, retries = 0;
  function applyState(snapshot) {
    if (stopped || !snapshot || snapshot.sequence <= sequence) return;
    sequence = snapshot.sequence;
    onState(snapshot);
  }
  function connect() {
    if (stopped) return;
    let paired = false;
    onConnection(false, "正在连接电脑…");
    socket = new WebSocket(`${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws?client_id=${clientId}`, ["palmverify", `token.${token}`]);
    socket.addEventListener("open", () => {
      lastSeen = Date.now();
      heartbeat = setInterval(() => {
        if (Date.now() - lastSeen > 45000) socket.close();
        else if (socket.readyState === WebSocket.OPEN) socket.send("ping");
      }, 15000);
    });
    socket.addEventListener("message", event => {
      lastSeen = Date.now();
      const packet = JSON.parse(event.data);
      if (packet.type === "state" && !stopped) {
        scannerKey = packet.scanner_key || "";
        applyState(packet.state);
        if (!paired) {
          paired = true;
          retries = 0;
          onConnection(true, "已连接");
        }
      }
    });
    socket.addEventListener("close", event => {
      scannerKey = "";
      clearInterval(heartbeat);
      if (stopped) return;
      if ([4401, 4409, 1008].includes(event.code)) {
        stopped = true;
        onConnection(false, event.code === 4409 ? "已有采集页连接。请关闭旧页面后刷新，或在电脑端重新配对。" : "配对已过期，请在电脑端重新扫码。", true, event.code);
        return;
      }
      onConnection(false, "连接中断，正在重连…");
      timer = setTimeout(connect, Math.min(8000, 1000 * 2 ** retries++));
    });
    socket.addEventListener("error", () => socket.close());
  }
  connect();
  return { clientId, applyState, get scannerKey() { return scannerKey; },
    close() { scannerKey = ""; stopped = true; clearTimeout(timer); clearInterval(heartbeat); socket?.close(); } };
}

const avatarCache = new Map();
export function avatarNode(person, token, className = "avatar", headers = {}) {
  const node = document.createElement("span");
  node.className = className;
  node.textContent = person?.name?.slice(0, 1) || "掌";
  if (person?.id && person.has_avatar) {
    let pending = avatarCache.get(person.id);
    if (!pending) {
      pending = fetch(`/api/people/${person.id}/avatar`, {headers: {...headers, Authorization: `Bearer ${token}`}})
        .then(response => { if (!response.ok) throw new Error(); return response.blob(); })
        .then(blob => URL.createObjectURL(blob)).catch(() => { avatarCache.delete(person.id); return null; });
      avatarCache.set(person.id, pending);
    }
    pending.then(url => {
      if (!url) return;
      const image = document.createElement("img"); image.src = url; image.alt = "";
      node.replaceChildren(image);
    });
  }
  return node;
}

export function resultCard(target, result, token, {showScore = true} = {}) {
  target.replaceChildren();
  const status = result?.status || "idle";
  target.dataset.status = status;
  const matched = status === "matched" || status === "enrolled";
  target.append(avatarNode(matched ? result : null, token, "result-avatar"));
  const heading = document.createElement("h2");
  heading.textContent = ({matched: result?.name, enrolled: `${result?.name}录入完成`,
    sample: `已采集 ${result?.count} / 3 张`, unknown: "未匹配到已录入人物",
    empty: "先录入第一位成员", idle: "等待手机拍摄", processing: "正在处理照片",
    enrollment_wait: "等待手机采集", retry: "这张需要重拍"})[status] || "等待手机拍摄";
  const detail = document.createElement("p");
  if (matched) {
    const side = document.createElement("span");
    side.className = "result-hand";
    side.textContent = handName(result.side);
    const value = document.createElement("span");
    value.textContent = status === "enrolled" ? "已保存，可以刷掌识别" : showScore ? `相似度 ${scoreText(result.score)}` : "已匹配";
    detail.append(side, " ", value);
  } else detail.textContent =
    ({sample: "已收到照片，请按手机提示继续", empty: "在人员库发起录入",
      processing: "电脑已收到照片，正在分析掌心", enrollment_wait: "在手机上开始采集这一张",
      retry: result?.message})[status] || "对准掌心，稳住后自动识别";
  const time = document.createElement("span"); time.className = "result-time";
  time.hidden = !result?.timestamp;
  if (result?.timestamp) time.textContent = new Date(result.timestamp).toLocaleTimeString("zh-CN", {hour12:false});
  target.append(heading, detail, time);
}

export async function setQRCode(image, url, token) {
  image.dataset.url = url;
  image.hidden = true;
  const response = await fetch("/api/studio/qr", {method:"POST",headers:{"Content-Type":"application/json",Authorization:`Bearer ${token}`},body:JSON.stringify({url}),cache:"no-store"});
  if (!response.ok) throw new Error("二维码生成失败，请确认已安装服务端依赖。");
  const blob = await response.blob();
  if (image.dataset.url !== url) return;
  if (image.dataset.blob) URL.revokeObjectURL(image.dataset.blob);
  image.src = image.dataset.blob = URL.createObjectURL(blob);
  image.hidden = false;
}
