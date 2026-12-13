import { $, api, handName, resultCard, syncSession } from "./session.js?v=20261213-workbench";
import { captureFrame, createTracker, drawPalmROI, palmGeometry, roiQuality } from "./camera.js?v=20261203-module-mime";

const params = new URLSearchParams(location.hash.slice(1));
const suppliedToken = params.get("pair");
if (suppliedToken) {
  localStorage.setItem("palmverify-phone-pair", suppliedToken);
  history.replaceState(null,"",location.pathname);
}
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
let renderedResult, sampleSignature;
let stablePalm, lastAutoPose, handAwaySince, awaitingCaptureId, removingSample = false;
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

function feedback(message, error=false) {
  $("capture-feedback").textContent = message; $("capture-feedback").dataset.error=String(error);
}
function updateButton() {
  const enrolling = state?.task.mode === "enroll", busy = capturing || state?.busy;
  const button = $("capture-button");
  button.hidden = !stream || enrolling;
  button.disabled = !connected || !state || busy || !stream;
  button.dataset.ready = String(ready);
  $("capture-label").textContent = busy ? "正在处理照片…" : "拍摄并识别";
}
function setGuide(message, good=false) {
  const guide = $("scan-guide");
  if (guide.textContent !== message) guide.textContent = message;
  guide.dataset.ready = String(good);
}
function stopCamera() {
  resetSteadiness();
  handAwaySince = null;
  cameraAttempt++; cancelAnimationFrame(animation);
  stream?.getTracks().forEach(track=>track.stop()); stream=null; video.srcObject=null;
  const previousTracker=tracker; tracker=null;
  try { previousTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
  ready=false; videoTime=-1; qualityAt=0; track.qualityMessage="";
  drawPalmROI(overlay,null,false); $("camera-cover").hidden=false;
  $("live-guide").hidden=true; setGuide("");
  $("camera-toggle").hidden=true; $("start-camera").disabled=!connected;
  $("start-camera").textContent="开启相机"; feedback(""); updateButton();
}
async function startCamera() {
  if (!connected || stream) return;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    feedback("请在 Safari 或 Chrome 中使用扫码得到的 HTTPS 地址。",true); return;
  }
  const attempt=++cameraAttempt; $("start-camera").disabled=true; $("start-camera").textContent="正在加载相机…";
  feedback("");
  $("tracking-details").hidden=true;
  let pending, pendingTracker;
  try {
    pending = await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:"environment"},width:{ideal:1280},height:{ideal:960}}});
    if (attempt!==cameraAttempt || !connected) return;
    $("start-camera").textContent="正在加载手掌追踪…";
    pendingTracker = await createTracker();
    if (attempt!==cameraAttempt || !connected) return;
    video.srcObject=pending; await video.play();
    if (attempt!==cameraAttempt || !connected) return;
    tracker=pendingTracker; pendingTracker=null; trackingTimestamp=0;
    stream=pending; pending=null; syncOverlay();
    $("camera-cover").hidden=true; $("live-guide").hidden=false; $("camera-toggle").hidden=false;
    videoTime=-1; feedback(""); animation=requestAnimationFrame(track);
  } catch(error) {
    if (attempt!==cameraAttempt) return;
    stopCamera();
    showTrackingError("相机与追踪初始化",error);
    feedback(error.name === "NotAllowedError" ? "请在浏览器设置中允许相机权限，再开启相机。" :
      error.name === "NotFoundError" ? "未找到相机，请用手机浏览器打开。" : "相机加载失败，请重试。",true);
  } finally {
    pending?.getTracks().forEach(track=>track.stop());
    try { pendingTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
    if (attempt===cameraAttempt) { $("start-camera").disabled=!connected; $("start-camera").textContent="开启相机"; updateButton(); }
  }
}

function showTrackingError(stage,error) {
  const detail=`${stage}：${error?.name || "Error"} · ${error?.message || String(error)}`.slice(0,600);
  $("tracking-error").textContent=detail;
  $("tracking-details").hidden=false;
  console.error("PalmVerify tracking failure",stage,error);
}

function syncOverlay() {
  if (!video.videoWidth || !video.videoHeight) return;
  if (overlay.width !== video.videoWidth || overlay.height !== video.videoHeight) {
    overlay.width=video.videoWidth; overlay.height=video.videoHeight;
    ready=false; videoTime=-1; processedAt=0; qualityAt=0; track.qualityMessage="";
    resetSteadiness();
    lastAutoPose = null;
    handAwaySince = null;
    setGuide("请重新对准掌心"); updateButton();
  }
}

function track(now) {
  if (!stream) return;
  syncOverlay();
  if (video.readyState>=2 && video.videoWidth>0 && video.videoHeight>0 && video.currentTime!==videoTime && now-processedAt>=100) {
    processedAt=now; videoTime=video.currentTime;
    let stage="读取相机画面";
    try {
      if (!trackingContext) throw new Error("当前浏览器未提供相机画布，请使用独立 Chrome 浏览器打开。");
      const scale=Math.min(1,640/Math.max(video.videoWidth,video.videoHeight));
      const width=Math.max(1,Math.round(video.videoWidth*scale)), height=Math.max(1,Math.round(video.videoHeight*scale));
      if (trackingFrame.width!==width || trackingFrame.height!==height) { trackingFrame.width=width;trackingFrame.height=height; }
      // Normalize the video frame before handing it to the mobile WASM runtime.
      trackingContext.drawImage(video,0,0,width,height);
      stage="手掌关键点检测";
      trackingTimestamp=Math.max(performance.now(),trackingTimestamp+1);
      const result=tracker.detectForVideo(trackingFrame,trackingTimestamp);
      stage="掌心定位";
      let geometry, message="将掌心放入画面";
      if (result.landmarks.length===1) {
        geometry=palmGeometry(result.landmarks[0],video.videoWidth,video.videoHeight);
        message=geometry.error;
        if (!message && (!qualityAt || now-qualityAt>130)) {
          stage="掌心清晰度检查";
          qualityAt=now; track.qualityMessage=roiQuality(qualityContext,video,geometry);
        }
        if (!message) message=track.qualityMessage || "";
      } else if (result.landmarks.length>1) message="画面中请只放一只手掌";
      ready=Boolean(geometry && !message);
      stage="绘制掌心框";
      drawPalmROI(overlay,geometry,ready);
      const enrolling = state?.task.mode === "enroll";
      if (capturing || state?.busy || awaitingCaptureId || removingSample) {
        resetSteadiness();
        if (enrolling) setGuide(removingSample ? "正在更新录入进度…" : "正在检查照片…");
        else setGuide("");
      } else if (connected && enrolling) {
        guideEnrollment(now, geometry, message, result.landmarks.length);
      } else {
        setGuide(message || "可以拍摄", ready);
      }
      updateButton();
    } catch(error) {
      stopCamera();
      showTrackingError(stage,error);
      $("start-camera").textContent="重新开启相机";
      feedback("手掌追踪中断，请重新开启相机。",true);
      return;
    }
  }
  animation=requestAnimationFrame(track);
}

function showResult(result) {
  if (!result || result.capture_id===renderedResult) return;
  renderedResult=result.capture_id; resultCard($("phone-result-content"),result,token);
  $("phone-result").hidden=["sample", "retry"].includes(result.status);
}

function render(next) {
  const resultChanged = state?.latest?.capture_id !== next.latest?.capture_id;
  const taskChanged = state?.task.id !== next.task.id;
  const samplesChanged = enrollmentSampleKey(state) !== enrollmentSampleKey(next);
  state=next;
  if (state.busy || taskChanged || samplesChanged) resetSteadiness();
  if (taskChanged) {
    lastAutoPose = null;
    handAwaySince = null;
  }
  if (taskChanged || state.latest?.capture_id === awaitingCaptureId ||
      state.samples.some(sample => sample.id === awaitingCaptureId)) awaitingCaptureId = null;
  const enrolling=state.task.mode==="enroll";
  $("scan-task-label").textContent=enrolling ? `${state.task.name} · ${handName(state.task.side)}` : "刷掌识别";
  $("scan-task-note").hidden=!enrolling;
  $("scan-task-note").textContent=enrolling ? `已通过 ${state.samples.length} / 3 张` : "";
  $("phone-samples").hidden=!enrolling;
  const signature=JSON.stringify([state.task.id,state.samples.map(sample=>sample.id),state.busy]);
  if (signature!==sampleSignature) {
    sampleSignature=signature; $("phone-sample-list").replaceChildren();
    for (let index=0;index<3;index++) {
      const sample=state.samples[index], item=document.createElement("div"); item.className="sample-item";
      if (sample) {
        const image=document.createElement("img"); image.src=sample.debug.roi; image.alt=`第 ${index+1} 张掌心`;
        const remove=document.createElement("button"); remove.textContent="重拍"; remove.disabled=state.busy;
        remove.addEventListener("click",async()=> {
          if (state.busy || capturing || awaitingCaptureId || removingSample || !connected) return;
          removingSample = true;
          resetSteadiness();
          try { await api(`/api/studio/samples/${sample.id}`,token,{method:"DELETE"}); }
          catch(error) { feedback(error.message,true); }
          finally { removingSample = false; }
        }); item.append(image,remove);
      } else item.textContent=String(index+1);
      $("phone-sample-list").append(item);
    }
  }
  if (taskChanged && state.latest?.status!=="enrolled") $("phone-result").hidden=true;
  showResult(state.latest);
  if (!capturing && stream && (resultChanged || taskChanged || samplesChanged)) {
    const result = state.latest;
    feedback(result?.status === "retry" ? result.message : "", result?.status === "retry");
  }
  updateButton();
}

$("capture-button").addEventListener("click", () => {
  if (!connected || !state) { feedback("与电脑的连接已中断，请等待重连后拍摄。",true); return; }
  if (!stream || video.readyState<2) { feedback("请先开启相机，等待画面出现。",true); return; }
  if (capturing || state.busy) { feedback("正在处理上一张照片，请稍候。",true); return; }
  if (state.task.mode === "enroll") return;
  if (!ready || performance.now() - processedAt > 500) {
    feedback(ready ? "正在更新取景，请等绿框稳定后再拍。" : $("scan-guide").textContent, true); return;
  }
  void submitCapture();
});

async function submitCapture() {
  if (!connected || !state || !stream || capturing || state.busy || awaitingCaptureId || removingSample) return;
  capturing=true; updateButton(); feedback(""); $("phone-result").hidden=true;
  const taskId=state.task.id, attempt=cameraAttempt, sampleKey=enrollmentSampleKey(state);
  try {
    const photo=await captureFrame(frame,video);
    if (!photo) throw new Error("照片生成失败，请重拍。");
    if (!connected || attempt !== cameraAttempt || state.task.id !== taskId || enrollmentSampleKey(state) !== sampleKey) return;
    const data=new FormData(); data.set("photo",photo,"palm.jpg"); data.set("task_id",taskId); data.set("client_id",sync.clientId);
    const result=await api("/api/studio/capture",token,{method:"POST",body:data});
    if (state.task.id !== taskId && state.latest?.capture_id !== result.capture_id) return;
    if (sampleKey && state.task.id === taskId && state.latest?.capture_id !== result.capture_id &&
        !state.samples.some(sample => sample.id === result.capture_id)) awaitingCaptureId = result.capture_id;
    showResult(result);
  } catch(error) { if (state.task.id === taskId) feedback(error.message,true); }
  finally { capturing=false; updateButton(); }
}
$("start-camera").addEventListener("click",startCamera);
$("camera-toggle").addEventListener("click",stopCamera);
$("dismiss-result").addEventListener("click",()=>$("phone-result").hidden=true);
document.addEventListener("visibilitychange",()=> { if (document.hidden) stopCamera(); });
window.addEventListener("pagehide",()=> { stopCamera(); sync?.close(); });
window.addEventListener("pageshow",event=> { if (event.persisted) location.reload(); });
video.addEventListener("resize",syncOverlay);
window.addEventListener("resize",syncOverlay);

if (!token) {
  $("scan-connection").textContent="未连接"; $("scan-task-label").textContent="请扫描电脑上的二维码";
} else {
  $("start-camera").disabled=true;
  sync=syncSession(token,"phone",render,(online,message,terminal=false)=> {
    connected=online;
    $("scan-connection").textContent=online?"已连接":terminal?"未连接":message;
    $("start-camera").disabled=!online;
    if (!online) stopCamera();
    if (terminal) {
      localStorage.removeItem("palmverify-phone-pair");
      $("scan-task-label").textContent="请重新扫码配对";
      feedback(message,true);
    }
    updateButton();
  });
}
