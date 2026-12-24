import { $, api, handName, resultCard, syncSession } from "./session.js?v=surface-2";
import { setupDirectory } from "./scan-people.js?v=surface-2";
import { captureFrame, createTracker, drawPalmROI, palmGeometry, roiQuality } from "./camera.js?v=full-frame-1";

const params = new URLSearchParams(location.hash.slice(1));
const suppliedToken = params.get("pair");
if (suppliedToken) {
  localStorage.setItem("palmverify-phone-pair", suppliedToken);
  history.replaceState(null,"",location.pathname);
}
const androidApp = navigator.userAgent.includes("PalmVerifyAndroid/");
if (androidApp) document.body.classList.add("scanner-android");
const token = suppliedToken || localStorage.getItem("palmverify-phone-pair");
const video = $("scan-video"), overlay = $("roi-overlay");
const frame = document.createElement("canvas"), quality = document.createElement("canvas");
const trackingFrame = document.createElement("canvas");
const trackingContext = trackingFrame.getContext("2d");
quality.width = quality.height = 64;
const qualityContext = quality.getContext("2d", {willReadFrequently:true});
let state, sync, connected = false, stream, tracker, animation, cameraAttempt = 0;
let videoTime = -1, processedAt = 0, qualityAt = 0, ready = false, capturing = false;
let trackingTimestamp = 0;
let paddedTracking = false, missedFrames = 0;
let feedbackTimer;
let renderedResult, sampleSignature;
let stablePalm, lastAutoPose, handAwaySince, pendingUpload, removingSample = false;
const steadyProgress = $("steady-progress"), steadyDuration = steadyProgress.max;
const stabilityLimits = {distance: .12, scale: .13, angle: 10};
const newPoseLimits = {distance: .24, scale: .2, angle: 14};

function enrollmentSampleKey(snapshot) {
  return snapshot?.task.mode === "enroll" ? JSON.stringify([snapshot.task.id, snapshot.samples.map(sample => sample.id)]) : null;
}

function resetSteadiness() {
  stablePalm = null;
  steadyProgress.hidden = true;
  steadyProgress.value = 0;
}

function movedPalm(reference, current, limits) {
  const distance = Math.hypot(current.center[0] - reference.center[0], current.center[1] - reference.center[1]);
  const sizeChange = Math.abs(current.palmWidth / reference.palmWidth - 1);
  const alignment = current.down[0] * reference.down[0] + current.down[1] * reference.down[1];
  return distance > reference.palmWidth * limits.distance ||
    sizeChange > limits.scale || alignment < Math.cos(limits.angle * Math.PI / 180);
}

function trackSteadiness(now, geometry) {
  if (!stablePalm || now - stablePalm.lastSeen > 400 || movedPalm(stablePalm.reference, geometry, stabilityLimits)) {
    stablePalm = {reference: geometry, since: now};
  }
  stablePalm.lastSeen = now;
  const elapsed = now - stablePalm.since;
  steadyProgress.hidden = false;
  steadyProgress.value = Math.min(steadyDuration, elapsed);
  return elapsed >= steadyDuration;
}

function guideEnrollment(now, geometry, message, handsInFrame) {
  if (handsInFrame === 0) {
    handAwaySince ??= now;
    if (now - handAwaySince >= 300) lastAutoPose = null;
  } else {
    handAwaySince = null;
  }
  if (!ready) {
    resetSteadiness();
    setGuide(message);
    return;
  }
  if (lastAutoPose && !movedPalm(lastAutoPose, geometry, newPoseLimits)) {
    resetSteadiness();
    setGuide("换个小角度，或移开再伸回");
    return;
  }
  if (!trackSteadiness(now, geometry)) {
    setGuide("保持不动，将自动拍摄", true);
    return;
  }
  lastAutoPose = geometry;
  resetSteadiness();
  setGuide("正在检查照片…");
  void submitCapture();
}

function feedback(message, error=false, duration=0) {
  clearTimeout(feedbackTimer);
  $("capture-feedback").textContent = message; $("capture-feedback").dataset.error=String(error);
  if (duration) feedbackTimer = setTimeout(() => feedback(""), duration);
}
function updateButton() {
  const enrolling = state?.task.mode === "enroll", busy = capturing || state?.busy;
  $("open-people").disabled = !connected || !sync?.scannerKey || busy || removingSample || (!stream && $("start-camera").disabled);
  const button = $("capture-button");
  button.hidden = !stream || enrolling;
  button.disabled = !connected || !state || busy || !stream;
  const label = busy ? "正在处理照片…" : "拍摄并识别";
  if (button.dataset.ready !== String(ready)) button.dataset.ready = String(ready);
  if ($("capture-label").textContent !== label) $("capture-label").textContent = label;
}
function setGuide(message, good=false) {
  const guide = $("scan-guide");
  if (guide.textContent !== message) guide.textContent = message;
  if (guide.dataset.ready !== String(good)) guide.dataset.ready = String(good);
}
function cameraView(active) {
  document.body.classList.toggle("live", active);
  $("camera-cover").hidden = active;
  $("start-camera").hidden = active;
  $("live-guide").hidden = !active;
  $("camera-toggle").hidden = !active;
  $("fullscreen").hidden = !active || !document.fullscreenEnabled || !document.documentElement.requestFullscreen;
  if (!active && document.fullscreenElement === document.documentElement) {
    document.exitFullscreen().catch(() => {});
  }
}
function stopCamera() {
  pendingUpload?.abort();
  resetSteadiness();
  handAwaySince = null;
  cameraAttempt++; cancelAnimationFrame(animation);
  stream?.getTracks().forEach(track=>track.stop()); stream=null; video.srcObject=null;
  const previousTracker=tracker; tracker=null;
  try { previousTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
  ready=false; videoTime=-1; qualityAt=0; track.qualityMessage="";
  paddedTracking=false; missedFrames=0;
  drawPalmROI(overlay,null,false); cameraView(false); setGuide("");
  $("phone-result").hidden = true;
  $("start-camera").disabled=!connected;
  $("start-label").textContent="开启相机"; feedback(""); updateButton();
}
async function startCamera() {
  if (!connected || stream) return;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    feedback("请在 Safari 或 Chrome 中使用扫码得到的 HTTPS 地址。",true); return;
  }
  const attempt=++cameraAttempt; $("start-camera").disabled=true; $("start-label").textContent="正在加载相机…";
  updateButton();
  feedback("");
  $("tracking-details").hidden=true;
  let pending, pendingTracker;
  try {
    pending = await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:"environment"},width:{ideal:1280},height:{ideal:960}}});
    if (attempt!==cameraAttempt || !connected) return;
    $("start-label").textContent="正在加载手掌追踪…";
    pendingTracker = await createTracker();
    if (attempt!==cameraAttempt || !connected) return;
    video.srcObject=pending; await video.play();
    if (attempt!==cameraAttempt || !connected) return;
    tracker=pendingTracker; pendingTracker=null; trackingTimestamp=0;
    stream=pending; pending=null; syncOverlay();
    cameraView(true);
    videoTime=-1; feedback(""); animation=requestAnimationFrame(track);
  } catch(error) {
    if (attempt!==cameraAttempt) return;
    stopCamera();
    showTrackingError("相机与追踪初始化",error);
    const permissionHint = androidApp ? "请在安卓设置中允许 PalmVerify 使用相机，再开启相机。"
      : "请在浏览器设置中允许相机权限，再开启相机。";
    feedback(error.name === "NotAllowedError" ? permissionHint :
      error.name === "NotFoundError" ? "未找到可用的相机。" : "相机加载失败，请重试。",true);
  } finally {
    pending?.getTracks().forEach(track=>track.stop());
    try { pendingTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
    if (attempt===cameraAttempt) { $("start-camera").disabled=!connected; $("start-label").textContent="开启相机"; updateButton(); }
  }
}

function showTrackingError(stage,error) {
  const detail=`${stage}：${error?.name || "Error"} · ${error?.message || String(error)}`.slice(0,600);
  $("tracking-error").textContent=detail;
  $("tracking-details").hidden=false;
  console.error("PalmVerify tracking failure",stage,error);
}

// Both elements use object-fit: cover. Reject a palm outside the visible crop
// even if the full, uncropped camera frame still contains it.
let cropX = 0, cropY = 0;
function syncCrop() {
  const width = video.clientWidth, height = video.clientHeight;
  if (!width || !height || !video.videoWidth || !video.videoHeight) return;
  const scale = Math.max(width / video.videoWidth, height / video.videoHeight);
  cropX = Math.max(0, (video.videoWidth - width / scale) / 2);
  cropY = Math.max(0, (video.videoHeight - height / scale) / 2);
  ready = false;
  resetSteadiness();
}

function framingHint(corners) {
  const width = video.videoWidth - 2 * cropX;
  const height = video.videoHeight - 2 * cropY;
  if (corners.every(([x,y]) => x >= cropX && x < cropX + width && y >= cropY && y < cropY + height)) return "";
  const xs = corners.map(([x]) => x), ys = corners.map(([,y]) => y);
  return Math.max(...xs) - Math.min(...xs) > width * .86 || Math.max(...ys) - Math.min(...ys) > height * .86
    ? "手掌离镜头远一点" : "请将掌心移到画面中央";
}

function syncOverlay() {
  if (!video.videoWidth || !video.videoHeight) return;
  if (overlay.width !== video.videoWidth || overlay.height !== video.videoHeight) {
    overlay.width=video.videoWidth; overlay.height=video.videoHeight;
    syncCrop();
    ready=false; videoTime=-1; processedAt=0; qualityAt=0; track.qualityMessage="";
    paddedTracking=false; missedFrames=0;
    resetSteadiness();
    lastAutoPose = null;
    handAwaySince = null;
    setGuide("请重新对准掌心"); updateButton();
  }
}

function locateHands() {
  // Close-up hands may be missed at the image boundary. After several misses,
  // switch to a padded view, then keep whichever view is tracking the hand.
  // Only one inference runs per tracking frame. Capture always uses the video.
  const maxSide = paddedTracking ? 484 : 640;
  const scale = Math.min(1, maxSide / Math.max(video.videoWidth, video.videoHeight));
  const width = Math.max(1, Math.round(video.videoWidth * scale));
  const height = Math.max(1, Math.round(video.videoHeight * scale));
  const frameWidth = paddedTracking ? 640 : width;
  const frameHeight = paddedTracking ? 640 : height;
  const x = Math.floor((frameWidth - width) / 2), y = Math.floor((frameHeight - height) / 2);
  if (trackingFrame.width !== frameWidth || trackingFrame.height !== frameHeight) {
    trackingFrame.width = frameWidth;
    trackingFrame.height = frameHeight;
  }
  if (paddedTracking) {
    trackingContext.fillStyle = "#808080";
    trackingContext.fillRect(0, 0, frameWidth, frameHeight);
  }
  trackingContext.drawImage(video, x, y, width, height);
  trackingTimestamp = Math.max(performance.now(), trackingTimestamp + 1);
  const { landmarks } = tracker.detectForVideo(trackingFrame, trackingTimestamp);
  if (landmarks.length !== 1) {
    qualityAt = 0;
    missedFrames = landmarks.length ? 0 : missedFrames + 1;
    if (missedFrames >= 4) {
      paddedTracking = !paddedTracking;
      missedFrames = 0;
    }
    return landmarks;
  }
  missedFrames = 0;
  if (!paddedTracking) return landmarks;
  return [landmarks[0].map(point => ({
    x: (point.x * frameWidth - x) / width,
    y: (point.y * frameHeight - y) / height,
  }))];
}

function track(now) {
  if (!stream || $("people-panel").open) return;
  syncOverlay();
  if (video.readyState>=2 && video.videoWidth>0 && video.videoHeight>0 && video.currentTime!==videoTime && now-processedAt>=100) {
    processedAt=now; videoTime=video.currentTime;
    let stage="读取相机画面";
    try {
      if (!trackingContext) throw new Error("当前浏览器未提供相机画布，请使用独立 Chrome 浏览器打开。");
      stage="手掌关键点检测";
      const landmarks=locateHands();
      stage="掌心定位";
      let geometry, message="将掌心放入画面";
      if (landmarks.length===1) {
        geometry=palmGeometry(landmarks[0],video.videoWidth,video.videoHeight);
        message=geometry.error || framingHint(geometry.corners);
        if (!message && (!qualityAt || now-qualityAt>130)) {
          stage="掌心清晰度检查";
          qualityAt=now; track.qualityMessage=roiQuality(qualityContext,video,geometry);
        }
        if (!message) message=track.qualityMessage || "";
      } else if (landmarks.length>1) message="画面中请只放一只手掌";
      ready=Boolean(geometry && !message);
      stage="绘制掌心框";
      drawPalmROI(overlay,geometry,ready);
      const enrolling = state?.task.mode === "enroll";
      if (capturing || state?.busy || removingSample) {
        resetSteadiness();
        if (enrolling) setGuide(removingSample ? "正在更新录入进度…" : "正在检查照片…");
        else setGuide("");
      } else if (connected && enrolling) {
        guideEnrollment(now, geometry, message, landmarks.length);
      } else {
        setGuide(message || "可以拍摄", ready);
      }
      updateButton();
    } catch(error) {
      stopCamera();
      showTrackingError(stage,error);
      $("start-label").textContent="重新开启相机";
      feedback("手掌追踪中断，请重新开启相机。",true);
      return;
    }
  }
  animation=requestAnimationFrame(track);
}

function showResult(result) {
  const panel = $("phone-result");
  if (!result || !stream) {
    panel.hidden = true;
    $("phone-result-content").replaceChildren();
    renderedResult = result?.capture_id;
    return;
  }
  if (result.capture_id===renderedResult) return;
  renderedResult=result.capture_id;
  panel.dataset.status = result.status;
  panel.hidden=["sample", "retry"].includes(result.status);
  if (result.status === "retry" && stream) feedback(result.message || "请调整手掌后重拍。", true, 2800);
  if (panel.hidden) return;
  const content = $("phone-result-content");
  resultCard(content,result,token);
  if (result.status === "unknown" || result.status === "empty") {
    content.querySelector(".result-avatar").textContent = "?";
    if (result.status === "unknown") content.querySelector("p").textContent = "请换个角度再试";
  }
  if (result.status === "matched") {
    const status = document.createElement("span");
    status.textContent = "识别成功";
    content.querySelector("p").prepend(status);
  }
  if (!result.has_avatar && /^MPD \d+$/.test(result.name)) {
    content.querySelector(".result-avatar").textContent = result.name.slice(4);
  }
}

const updateDirectory = setupDirectory({
  token, session: () => sync, snapshot: () => state, startCamera,
  pauseTracking() {
    cancelAnimationFrame(animation);
    resetSteadiness();
    ready = false;
    $("phone-result").hidden = true;
  },
  resumeTracking() {
    if (!stream) return;
    cancelAnimationFrame(animation);
    videoTime = -1;
    qualityAt = 0;
    animation = requestAnimationFrame(track);
  }
});

function render(next) {
  const previous = state;
  const resultChanged = state?.latest?.capture_id !== next.latest?.capture_id;
  const taskChanged = state?.task.id !== next.task.id;
  const samplesChanged = enrollmentSampleKey(state) !== enrollmentSampleKey(next);
  state=next;
  updateDirectory(previous, next);
  if (state.busy || taskChanged || samplesChanged) resetSteadiness();
  if (taskChanged) {
    lastAutoPose = null;
    handAwaySince = null;
  }
  const enrolling=state.task.mode==="enroll";
  document.body.classList.toggle("enrolling", enrolling);
  $("scan-task-label").textContent=enrolling ? state.task.name : "刷掌识别";
  $("scan-side").hidden = !enrolling;
  $("scan-side").textContent = enrolling ? handName(state.task.side) : "";
  $("scan-task-note").hidden=!enrolling;
  $("scan-task-note").textContent=enrolling ? `自动采集　${state.samples.length} / 3 张` : "";
  $("phone-samples").hidden=!enrolling;
  const signature=JSON.stringify([state.task.id,state.samples.map(sample=>sample.id),state.busy]);
  if (signature!==sampleSignature) {
    sampleSignature=signature; $("phone-sample-list").replaceChildren();
    for (let index=0;index<3;index++) {
      const sample=state.samples[index], item=document.createElement("div"); item.className="sample-item";
      if (sample) {
        const image=document.createElement("img"); image.src=sample.debug.roi; image.alt=`第 ${index+1} 张掌心`;
        const remove=document.createElement("button"); remove.textContent="重拍"; remove.disabled=state.busy;
        remove.setAttribute("aria-label", `重拍第 ${index+1} 张掌心照片`);
        remove.addEventListener("click",async()=> {
          if (state.busy || capturing || removingSample || !connected) return;
          removingSample = true;
          resetSteadiness();
          try {
            const response = await api(`/api/studio/samples/${sample.id}?client_id=${encodeURIComponent(sync.clientId)}`,token,{method:"DELETE"});
            sync.applyState(response.state);
          }
          catch(error) { feedback(error.message,true,3500); }
          finally { removingSample = false; }
        }); item.append(image,remove);
      } else {
        item.textContent = `第 ${index+1} 张`;
        item.dataset.pending = index === state.samples.length ? "next" : "later";
      }
      $("phone-sample-list").append(item);
    }
  }
  showResult(state.latest);
  if (stream && state.latest?.status !== "retry" && (resultChanged || taskChanged || samplesChanged)) feedback("");
  updateButton();
}

$("capture-button").addEventListener("click", () => {
  if (!connected || !state) { feedback("与电脑的连接已中断，请等待重连后拍摄。",true); return; }
  if (!stream || video.readyState<2) { feedback("请先开启相机，等待画面出现。",true); return; }
  if (capturing || state.busy) { feedback("正在处理上一张照片，请稍候。",true); return; }
  if (state.task.mode === "enroll") return;
  if (!ready || performance.now() - processedAt > 500) {
    feedback(ready ? "正在更新取景，请等绿框稳定后再拍。" : $("scan-guide").textContent || "请先对准掌心。", true, 1300); return;
  }
  void submitCapture();
});

async function submitCapture() {
  if (!connected || !state || !stream || capturing || state.busy || removingSample) return;
  capturing=true; updateButton(); feedback(""); $("phone-result").hidden=true;
  const taskId=state.task.id, attempt=cameraAttempt, sampleKey=enrollmentSampleKey(state);
  const upload = new AbortController();
  pendingUpload = upload;
  const timeout = setTimeout(() => upload.abort(), 30000);
  try {
    const photo=await captureFrame(frame,video);
    if (!photo) throw new Error("照片生成失败，请重拍。");
    if (!connected || attempt !== cameraAttempt || state.task.id !== taskId || enrollmentSampleKey(state) !== sampleKey) return;
    const data=new FormData(); data.set("photo",photo,"palm.jpg"); data.set("task_id",taskId); data.set("client_id",sync.clientId);
    const result=await api("/api/studio/capture",token,{method:"POST",body:data,signal:upload.signal});
    if (connected && attempt === cameraAttempt) sync.applyState(result.state);
  } catch(error) {
    if (state.task.id === taskId && cameraAttempt === attempt && sampleKey === enrollmentSampleKey(state)) {
      feedback(upload.signal.aborted ? "上传超时，请核对电脑端进度后再拍。" : error.message,true,3500);
    }
  } finally {
    clearTimeout(timeout);
    pendingUpload = null;
    capturing=false;
    updateButton();
  }
}
$("start-camera").addEventListener("click",startCamera);
$("camera-toggle").addEventListener("click",stopCamera);
$("fullscreen").addEventListener("click", async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch { feedback("浏览器未允许全屏，仍可继续拍摄。", false, 2400); }
});
document.addEventListener("fullscreenchange", () => {
  const full = Boolean(document.fullscreenElement);
  $("fullscreen").setAttribute("aria-label", full ? "退出全屏" : "全屏取景");
  $("fullscreen").querySelector("path").setAttribute("d", full ?
    "M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5" : "M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5");
});
$("dismiss-result").addEventListener("click",()=>$("phone-result").hidden=true);
document.addEventListener("visibilitychange",()=> { if (document.hidden) stopCamera(); });
window.addEventListener("pagehide",()=> { stopCamera(); sync?.close(); });
window.addEventListener("palmverify:pause",()=> { if (stream) stopCamera(); });
window.addEventListener("pageshow",event=> { if (event.persisted) location.reload(); });
video.addEventListener("resize",syncOverlay);
if (window.ResizeObserver) new ResizeObserver(syncCrop).observe(video);
else window.addEventListener("resize",syncCrop);

if (!token) {
  $("scan-connection").textContent="未连接";
  $("scan-task-label").textContent="等待配对";
  feedback(androidApp ? "点「更换电脑」，扫描电脑工作台的新二维码。" : "请用手机扫描电脑工作台上的二维码。");
} else {
  $("start-camera").disabled=true;
  sync=syncSession(token,"phone",render,(online,message,terminal=false,code)=> {
    connected=online;
    const badge = $("scan-connection");
    badge.dataset.online = String(online);
    badge.textContent = online ? "已连接" : terminal ? "需重新配对" : "连接中";
    $("start-camera").disabled=!online;
    if (!online) {
      $("people-panel").close();
      stopCamera();
      feedback(message, terminal);
    } else {
      feedback("");
    }
    if (terminal) {
      if (code !== 4409 && localStorage.getItem("palmverify-phone-pair") === token) {
        localStorage.removeItem("palmverify-phone-pair");
      }
      document.body.classList.remove("enrolling");
      $("scan-task-note").hidden=true;
      $("scan-side").hidden=true;
      $("phone-samples").hidden=true;
      $("scan-task-label").textContent=code === 4409 ? "采集端已被占用" : "请重新扫码配对";
      feedback(androidApp && code !== 4409 ? "点「更换电脑」后重新扫码。" : message,true);
    }
    updateButton();
  });
}
