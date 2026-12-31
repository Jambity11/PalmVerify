export const $ = id => document.getElementById(id);
export const handName = side => side === "left" ? "Left" : "Right";
export const scoreText = value => Number.isFinite(value) ? value.toFixed(3) : "—";
export const enrollmentPose = completed => ["Face the camera", "Move closer", "Move back slightly"][completed];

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
    const error = new Error(typeof detail === "string" ? detail : detail?.message || "Try again shortly.");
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
    onConnection(false, "Connecting…");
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
          onConnection(true, "Connected");
        }
      }
    });
    socket.addEventListener("close", event => {
      scannerKey = "";
      clearInterval(heartbeat);
      if (stopped) return;
      if ([4401, 4409, 1008].includes(event.code)) {
        stopped = true;
        onConnection(false, event.code === 4409 ? "Another scanner is active. Close it and refresh, or pair again." : "Pairing expired. Rescan the code on the computer.", true, event.code);
        return;
      }
      onConnection(false, "Reconnecting…");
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
  node.textContent = person?.name?.slice(0, 1) || "P";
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
  heading.textContent = ({matched: result?.name, enrolled: `${result?.name} enrolled`,
    sample: `Captured ${result?.count} / 3`, unknown: "No matching profile",
    empty: "Enroll someone first", idle: "Ready for capture", processing: "Processing",
    enrollment_wait: "Waiting for phone", retry: "Retake this photo"})[status] || "Ready for capture";
  const detail = document.createElement("p");
  if (matched) {
    const side = document.createElement("span");
    side.className = "result-hand";
    side.textContent = handName(result.side);
    const value = document.createElement("span");
    value.textContent = status === "enrolled" ? "Saved. Ready to scan" : showScore ? `Similarity ${scoreText(result.score)}` : "Matched";
    detail.append(side, " ", value);
  } else detail.textContent =
    ({sample: "Photo received. Continue on your phone", empty: "Add someone in People",
      processing: "Analyzing palm", enrollment_wait: "Take this photo on your phone",
      retry: result?.message})[status] || "Hold your palm steady";
  const time = document.createElement("span"); time.className = "result-time";
  time.hidden = !result?.timestamp;
  if (result?.timestamp) time.textContent = new Date(result.timestamp).toLocaleTimeString("en-US", {hour12:false});
  target.append(heading, detail, time);
}

export async function setQRCode(image, url, token) {
  image.dataset.url = url;
  image.hidden = true;
  const response = await fetch("/api/studio/qr", {method:"POST",headers:{"Content-Type":"application/json",Authorization:`Bearer ${token}`},body:JSON.stringify({url}),cache:"no-store"});
  if (!response.ok) throw new Error("QR code unavailable. Check server dependencies.");
  const blob = await response.blob();
  if (image.dataset.url !== url) return;
  if (image.dataset.blob) URL.revokeObjectURL(image.dataset.blob);
  image.src = image.dataset.blob = URL.createObjectURL(blob);
  image.hidden = false;
}
