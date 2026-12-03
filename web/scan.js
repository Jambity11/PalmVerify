import { $, api, handName, resultCard, syncSession } from "./session.js?v=20261203-cleanup";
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
let renderedResult, sampleSignature, lastTask;

function feedback(message, error=false) {
  $("capture-feedback").textContent = message; $("capture-feedback").dataset.error=String(error);
}
function updateButton() {
  $("capture-button").disabled = !connected || !state || capturing || state.busy || !stream;
  $("capture-button").dataset.ready = String(ready);
  $("capture-label").textContent = capturing || state?.busy ? "正在处理照片…" : state?.task.mode === "enroll"
    ? `拍摄第 ${Math.min(3,state.samples.length+1)} 张` : "拍摄并识别";
}
function setGuide(message, good=false) {
  $("scan-guide").textContent=message; $("scan-guide").dataset.ready=String(good);
}
function stopCamera() {
  cameraAttempt++; cancelAnimationFrame(animation);
  stream?.getTracks().forEach(track=>track.stop()); stream=null; video.srcObject=null;
  const previousTracker=tracker; tracker=null;
  try { previousTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
  ready=false; videoTime=-1; qualityAt=0; track.qualityMessage="";
  drawPalmROI(overlay,null,false); $("camera-cover").hidden=false;
  $("camera-toggle").disabled=true; $("start-camera").disabled=!connected;
  $("start-camera").textContent="开启相机"; setGuide("相机已暂停"); updateButton();
}
async function startCamera() {
  if (!connected || stream || capturing) return;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    feedback("请在 Safari 或 Chrome 中使用扫码得到的 HTTPS 地址。",true); return;
  }
  const attempt=++cameraAttempt; $("start-camera").disabled=true; $("start-camera").textContent="正在加载相机…";
  $("camera-cover-note").textContent="首次使用需要允许相机权限，追踪资源由电脑提供。";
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
    $("camera-cover").hidden=true; $("camera-toggle").disabled=false;
    videoTime=-1; feedback("掌心朝向镜头，绿框出现后点拍摄。"); animation=requestAnimationFrame(track);
  } catch(error) {
    if (attempt!==cameraAttempt) return;
    stopCamera();
    showTrackingError("相机与追踪初始化",error);
    feedback(error.name === "NotAllowedError" ? "请在浏览器设置中允许相机权限，再开启相机。" :
      error.name === "NotFoundError" ? "没有找到可用相机，请用手机浏览器打开。" : "相机或追踪资源加载失败，请检查与电脑的连接后重试。",true);
  } finally {
    pending?.getTracks().forEach(track=>track.stop());
    try { pendingTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
    if (attempt===cameraAttempt) { $("start-camera").disabled=!connected; $("start-camera").textContent="开启相机"; }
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
    setGuide("画面已调整，请重新对准掌心"); updateButton();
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
      let geometry, message="请把一只手掌放进画面";
      if (result.landmarks.length===1) {
        geometry=palmGeometry(result.landmarks[0],video.videoWidth,video.videoHeight);
        message=geometry.error;
        if (!message && now-qualityAt>130) {
          stage="掌心清晰度检查";
          qualityAt=now; track.qualityMessage=roiQuality(qualityContext,video,geometry);
        }
        if (!message) message=track.qualityMessage || "";
      } else if (result.landmarks.length>1) message="画面中请只放一只手掌";
      ready=Boolean(geometry && !message);
      stage="绘制掌心框";
      drawPalmROI(overlay,geometry,ready);
      setGuide(message || "掌心就绪，点下方按钮拍摄",ready); updateButton();
    } catch(error) {
      stopCamera();
      showTrackingError(stage,error);
      $("start-camera").textContent="重新开启相机";
      setGuide("追踪已暂停，可查看下方错误详情");
      feedback("请点「重新开启相机」。如果持续失败，请用独立 Chrome 打开，并查看错误详情。",true);
      return;
    }
  }
  animation=requestAnimationFrame(track);
}

function showResult(result) {
  if (!result || result.capture_id===renderedResult) return;
  renderedResult=result.capture_id; resultCard($("phone-result-content"),result,token);
  $("phone-result").hidden=false; $("roundtrip-time").textContent=`服务端处理 ${Math.round(result.server_ms)} ms`;
}

function render(next) {
  state=next;
  const enrolling=state.task.mode==="enroll";
  $("scan-mode").textContent=enrolling ? "掌纹录入":"刷掌识别";
  $("scan-task-label").textContent=enrolling ? `${state.task.name} · ${handName(state.task.side)}` : "看准掌心，点拍摄识别";
  $("scan-task-note").textContent=enrolling ? `还需 ${Math.max(0,3-state.samples.length)} 张，请保持同一只手` : "电脑负责识别，结果会同步到两端。";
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
          try { await api(`/api/studio/samples/${sample.id}`,token,{method:"DELETE"}); }
          catch(error) { feedback(error.message,true); }
        }); item.append(image,remove);
      } else item.textContent=String(index+1);
      $("phone-sample-list").append(item);
    }
  }
  if (lastTask && lastTask!==state.task.id && state.latest?.status!=="enrolled") $("phone-result").hidden=true;
  lastTask=state.task.id;
  showResult(state.latest);
  if (!capturing) feedback(state.busy ? "电脑正在处理照片，请稍候…" : state.notice);
  updateButton();
}

$("capture-button").addEventListener("click",async()=> {
  if (!connected || !state) { feedback("与电脑的连接已中断，请等待重连后拍摄。",true); return; }
  if (!stream || video.readyState<2) { feedback("请先开启相机，等待画面出现。",true); return; }
  if (capturing || state.busy) { feedback("正在处理上一张照片，请稍候。",true); return; }
  if (!ready) { feedback($("scan-guide").textContent || "请调整掌心位置，绿框出现后再拍摄。",true); return; }
  capturing=true; updateButton(); feedback("正在发送这一张照片…"); $("phone-result").hidden=true;
  const taskId=state.task.id, start=performance.now();
  try {
    const photo=await captureFrame(frame,video);
    if (!photo) throw new Error("照片生成失败，请重拍。");
    const data=new FormData(); data.set("photo",photo,"palm.jpg"); data.set("task_id",taskId); data.set("client_id",sync.clientId);
    const result=await api("/api/studio/capture",token,{method:"POST",body:data});
    showResult(result); $("phone-result").hidden=false;
    $("roundtrip-time").textContent=`本次往返 ${( (performance.now()-start)/1000 ).toFixed(2)} 秒 · 服务端 ${Math.round(result.server_ms)} ms`;
    feedback(result.status==="sample" ? "已通过。稍微换个角度，再拍一张。" : result.status==="enrolled" ? "录入完成，可以开始刷掌识别。" : "识别完成，可以继续拍摄。");
  } catch(error) { feedback(error.message,true); }
  finally { capturing=false; updateButton(); }
});
$("start-camera").addEventListener("click",startCamera);
$("camera-toggle").addEventListener("click",stopCamera);
$("dismiss-result").addEventListener("click",()=>$("phone-result").hidden=true);
document.addEventListener("visibilitychange",()=> { if (document.hidden) stopCamera(); });
window.addEventListener("pagehide",()=> { stopCamera(); sync?.close(); });
window.addEventListener("pageshow",event=> { if (event.persisted) location.reload(); });
video.addEventListener("resize",syncOverlay);
window.addEventListener("resize",syncOverlay);

if (!token) {
  $("scan-connection").textContent="等待扫码配对"; $("scan-task-label").textContent="请先扫描电脑上的二维码";
  $("start-camera").disabled=true; feedback("请用手机相机扫描电脑控制台右侧的配对二维码。",true);
} else {
  $("start-camera").disabled=true;
  sync=syncSession(token,"phone",render,(online,message,terminal=false)=> {
    connected=online;
    $("scan-connection").textContent=online?"已连接电脑":message;
    $("start-camera").disabled=!online; if (!online) { stopCamera(); feedback(message,true); }
    else feedback("已配对。开启相机后，在绿框出现时点拍摄。");
    if (terminal) { localStorage.removeItem("palmverify-phone-pair"); $("scan-task-label").textContent="请重新扫码配对"; }
    updateButton();
  });
}
