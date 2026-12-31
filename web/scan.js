import { $, api, enrollmentPose, handName, resultCard, syncSession } from "./session.js?v=shutter-1";
import { setupDirectory } from "./scan-people.js?v=home-1";
import { copyFrame, createTracker, drawPalmROI, palmGeometry, roiQuality } from "./camera.js?v=auto-1";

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
let videoTime = -1, processedAt = 0, ready = false, capturing = false;
let trackingTimestamp = 0, trackerExpiry;
let cameraSlot, opening = false, pendingStream;
let lastResultId;
let paddedTracking = false, missedFrames = 0;
let feedbackTimer;
let renderedResult, sampleSignature;
let stablePalm, pendingUpload, removingSample = false;
let autoIdentify = true, waitForRelease = false, handAwaySince = null;
let nextCaptureAt = 0, failures = 0;
const slots = [0, 1, 2];
// Track each upload separately so the next photo can be taken while the server processes this one.
const uploads = new Map();
const releaseDuration = 650, maxFailures = 2;
const steadyProgress = $("steady-progress"), steadyDuration = steadyProgress.max;
const stabilityLimits = {distance: .12, scale: .13, angle: 10};

function sampleAt(slot) {
  return state.samples.find(sample => sample.slot === slot);
}

function occupied(slot) {
  return uploads.has(slot) || state.processing.includes(slot) || Boolean(sampleAt(slot));
}

function nextSlot() {
  return slots.find(slot => !occupied(slot) && !state.retakes[slot]) ?? slots.find(slot => !occupied(slot));
}

function resetSteadiness() {
  if (stablePalm) frame.width = 0;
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

function trackSteadiness(now, geometry, qualityScore) {
  if (!stablePalm || now - stablePalm.lastSeen > 400 || movedPalm(stablePalm.reference, geometry, stabilityLimits)) {
    stablePalm = {reference: geometry, since: now, bestScore: -1};
  }
  stablePalm.lastSeen = now;
  if (qualityScore > stablePalm.bestScore) {
    copyFrame(frame, video);
    stablePalm.bestScore = qualityScore;
  }
  const elapsed = now - stablePalm.since;
  steadyProgress.hidden = false;
  steadyProgress.value = Math.min(steadyDuration, elapsed);
  return elapsed >= steadyDuration;
}

function guideCapture(now, geometry, message, qualityScore, enrolling) {
  if (enrolling) {
    setGuide(message || "Ready. Tap the shutter", ready);
    return;
  }
  if (!autoIdentify) {
    setGuide(message || "Ready", ready);
    return;
  }
  if (waitForRelease) {
    setGuide("Remove your hand, then scan again");
    return;
  }
  if (failures >= maxFailures || now < nextCaptureAt) {
    setGuide(failures >= maxFailures ? "Auto scan paused" : "Adjust your palm. Retrying soon");
    return;
  }
  if (!ready) {
    resetSteadiness();
    setGuide(message);
    return;
  }
  if (!stablePalm) $("phone-result").hidden = true;
  if (!trackSteadiness(now, geometry, qualityScore)) {
    setGuide("Hold still to scan", true);
    return;
  }
  void submitCapture(true);
}

function feedback(message, error=false, duration=0) {
  clearTimeout(feedbackTimer);
  $("capture-feedback").textContent = message; $("capture-feedback").dataset.error=String(error);
  if (duration) feedbackTimer = setTimeout(() => feedback(""), duration);
}
function updateButton() {
  const enrolling = state?.task.mode === "enroll", busy = capturing || state?.busy;
  const blocked = !connected || !sync?.scannerKey || busy || removingSample || opening;
  $("open-people").disabled = $("home-cancel").disabled = blocked;
  $("home-enroll").disabled = blocked || enrolling;
  $("start-camera").disabled = blocked || enrolling;
  const button = $("capture-button");
  const slot = enrolling ? cameraSlot ?? nextSlot() : undefined;
  button.hidden = !stream || (enrolling ? slot === undefined : autoIdentify);
  button.disabled = !connected || !state || busy || !stream || removingSample;
  if (!stream) {
    $("take-next").disabled = blocked || slot === undefined;
    $("start-label").textContent = opening ? "Starting camera…" : "Start scan";
    $("next-label").textContent = opening ? "Starting camera…" : slot === undefined ? "Finishing up" :
      `${state.retakes[slot] ? "Retake" : "Take photo"} #${slot + 1}`;
    $("phone-sample-list").inert = blocked;
  }
  const toggle = $("auto-mode");
  toggle.hidden = !stream || enrolling;
  toggle.disabled = busy || !connected;
  $("resume-auto").hidden = !stream || busy || failures < maxFailures || enrolling || !autoIdentify;
  const label = slot !== undefined ? `${state.retakes[slot] ? "Retake" : "Take photo"} #${slot + 1}` :
    busy ? "Processing…" : "Scan now";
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
  document.querySelector('meta[name="theme-color"]').content = active ? "#08152c" : "#f2f5fa";
  $("live-guide").hidden = !active;
  $("camera-toggle").hidden = !active;
  $("fullscreen").hidden = !active || !document.fullscreenEnabled || !document.documentElement.requestFullscreen;
  if (!active && document.fullscreenElement === document.documentElement) {
    document.exitFullscreen().catch(() => {});
  }
}
function releaseTracker() {
  clearTimeout(trackerExpiry);
  try { tracker?.close(); } catch (error) { console.warn("PalmVerify tracker cleanup", error); }
  tracker = null;
}

function stopCamera() {
  pendingUpload?.abort();
  resetSteadiness();
  waitForRelease = false;
  failures = nextCaptureAt = 0;
  handAwaySince = null;
  cameraAttempt++;
  cameraSlot = undefined;
  opening = false;
  cancelAnimationFrame(animation);
  pendingStream?.getTracks().forEach(track => track.stop());
  pendingStream = null;
  stream?.getTracks().forEach(track => track.stop());
  stream = null;
  video.srcObject = null;
  // Keep the detector warm between photos, with no active media tracks.
  clearTimeout(trackerExpiry);
  if (state?.task.mode === "enroll" && connected && !document.hidden) {
    trackerExpiry = setTimeout(releaseTracker, 60000);
  } else releaseTracker();
  ready = false;
  videoTime = -1;
  paddedTracking = false;
  missedFrames = 0;
  drawPalmROI(overlay,null,false);
  cameraView(false);
  setGuide("");
  $("phone-result").hidden = true;
  feedback("");
  updateButton();
  if (history.state?.palmCamera && !document.hidden) history.back();
}

async function startCamera(requestedSlot) {
  if (!connected || !state || stream || opening || removingSample || capturing || state.busy) return;
  const enrolling = state.task.mode === "enroll";
  const slot = enrolling ? (Number.isInteger(requestedSlot) ? requestedSlot : nextSlot()) : undefined;
  if (enrolling && slot === undefined) return;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    feedback("Open the scanned HTTPS URL in Safari or Chrome.",true); return;
  }
  const attempt = ++cameraAttempt;
  opening = true;
  cameraSlot = slot;
  if (enrolling) renderSamples();
  updateButton();
  feedback("");
  $("tracking-details").hidden=true;
  let pending, pendingTracker;
  try {
    pending = await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:"environment"},width:{ideal:1280},height:{ideal:960}}});
    if (attempt!==cameraAttempt || !connected) return;
    pendingStream = pending;
    clearTimeout(trackerExpiry);
    if (!tracker) pendingTracker = await createTracker();
    if (attempt!==cameraAttempt || !connected) return;
    video.srcObject=pending; await video.play();
    if (attempt!==cameraAttempt || !connected) return;
    if (pendingTracker) { tracker=pendingTracker; pendingTracker=null; trackingTimestamp=0; }
    stream=pending; pending=pendingStream=null;
    opening=false;
    cameraView(true);
    syncOverlay();
    syncCrop();
    if (!history.state?.palmCamera) history.pushState({palmCamera:true}, "");
    window.scrollTo(0,0);
    videoTime=-1; feedback(""); animation=requestAnimationFrame(track);
  } catch(error) {
    if (attempt!==cameraAttempt) return;
    stopCamera();
    releaseTracker();
    showTrackingError("Camera and tracking",error);
    const permissionHint = androidApp ? "Allow PalmVerify camera access, then try again."
      : "Allow camera access in browser settings and retry.";
    feedback(error.name === "NotAllowedError" ? permissionHint :
      error.name === "NotFoundError" ? "Camera unavailable." : "Could not start camera. Try again.",true);
  } finally {
    pending?.getTracks().forEach(track=>track.stop());
    try { pendingTracker?.close(); } catch(error) { console.warn("PalmVerify tracker cleanup",error); }
    if (attempt===cameraAttempt) updateButton();
  }
}

function showTrackingError(stage,error) {
  const detail=`${stage}: ${error?.name || "Error"} · ${error?.message || String(error)}`.slice(0,600);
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
    ? "Move back slightly" : "Center your palm";
}

function syncOverlay() {
  if (!video.videoWidth || !video.videoHeight) return;
  if (overlay.width !== video.videoWidth || overlay.height !== video.videoHeight) {
    overlay.width=video.videoWidth; overlay.height=video.videoHeight;
    syncCrop();
    ready=false; videoTime=-1; processedAt=0;
    paddedTracking=false; missedFrames=0;
    resetSteadiness();
    handAwaySince = null;
    setGuide("Realign your palm"); updateButton();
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
    let stage="Reading camera";
    try {
      if (!trackingContext) throw new Error("No camera canvas. Use standalone Chrome browser.");
      stage="Hand detection";
      const landmarks=locateHands();
      stage="Palm alignment";
      // Ignore transient tracking misses when waiting for the next hand.
      if (landmarks.length) handAwaySince = null;
      else handAwaySince ??= now;
      if (waitForRelease && handAwaySince !== null && now - handAwaySince >= releaseDuration) {
        waitForRelease = false;
      }
      let geometry, qualityScore, message="Show your palm";
      if (landmarks.length===1) {
        geometry=palmGeometry(landmarks[0],video.videoWidth,video.videoHeight);
        message=geometry.error || framingHint(geometry.corners);
        if (!message) {
          stage="Checking focus";
          const quality = roiQuality(qualityContext,video,geometry);
          message = quality.message;
          qualityScore = quality.score;
        }
      } else if (landmarks.length>1) message="Show one hand only";
      ready=Boolean(geometry && !message);
      stage="Drawing guide";
      const enrolling = state?.task.mode === "enroll";
      if (capturing || state?.busy || removingSample) {
        resetSteadiness();
        setGuide(removingSample ? "Updating progress…" : enrolling ? "Checking photo…" : "Identifying…");
      } else if (connected && state) {
        guideCapture(now, geometry, message, qualityScore, enrolling);
      }
      const progress = capturing ? 1 : steadyProgress.value / steadyDuration;
      const taken = enrolling ? slots.filter(occupied).length : 0;
      const active = ready && taken < 3 && !capturing && !state?.busy && !removingSample &&
        (enrolling || !autoIdentify || (!waitForRelease && failures < maxFailures && now >= nextCaptureAt));
      drawPalmROI(overlay, geometry, active, enrolling ? taken / 3 : progress);
      updateButton();
    } catch(error) {
      stopCamera();
      showTrackingError(stage,error);
      releaseTracker();
      feedback("Tracking stopped. Restart the camera.",true);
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
  if (panel.hidden) return;
  const content = $("phone-result-content");
  resultCard(content,result,token);
  if (result.status === "unknown" || result.status === "empty") {
    content.querySelector(".result-avatar").textContent = "?";
    if (result.status === "unknown") content.querySelector("p").textContent = "Below the match threshold";
  }
  if (result.status === "matched") {
    const status = document.createElement("span");
    status.textContent = "Match found";
    content.querySelector("p").prepend(status);
  }
  if (!result.has_avatar && /^MPD \d+$/.test(result.name)) {
    content.querySelector(".result-avatar").textContent = result.name.slice(4);
  }
}

const updateDirectory = setupDirectory({token, session: () => sync, snapshot: () => state});

function renderRecent(result) {
  if (lastResultId === result?.capture_id) return;
  lastResultId = result?.capture_id;
  const target = $("recent-result");
  target.hidden = !result;
  $("recent-empty").hidden = Boolean(result);
  $("recent-time").textContent = result?.timestamp
    ? new Date(result.timestamp).toLocaleTimeString("en-US", {hour12:false}) : "";
  if (result) resultCard(target, result, token);
  else target.replaceChildren();
}

function render(next) {
  const previous = state;
  const resultChanged = state?.latest?.capture_id !== next.latest?.capture_id;
  const taskChanged = state?.task.id !== next.task.id;
  state=next;
  updateDirectory(previous, next);
  if (state.busy || taskChanged) resetSteadiness();
  if (taskChanged) {
    for (const upload of uploads.values()) upload.abort();
    uploads.clear();
    if (stream || opening) stopCamera();
    if (state.task.mode !== "enroll") releaseTracker();
    $("tracking-details").hidden = true;
    if (previous && connected) feedback("");
    failures = nextCaptureAt = 0;
    waitForRelease = false;
    if (state.latest?.status !== "enrolled") handAwaySince = null;
  }
  if (state.task.mode === "enroll") {
    for (const slot of slots) {
      // A WebSocket acknowledgement can arrive well before the HTTP response.
      // Let the server own the slot immediately so a retake never waits for HTTP.
      if (sampleAt(slot) || (state.retakes[slot] && !previous?.retakes?.[slot])) uploads.delete(slot);
    }
  }
  if (cameraSlot !== undefined && occupied(cameraSlot)) stopCamera();
  if (resultChanged && ["matched", "unknown", "enrolled", "empty"].includes(state.latest?.status)) {
    renderRecent(state.latest);
    if (state.latest.status === "enrolled" && previous) {
      window.scrollTo(0, 0);
      navigator.vibrate?.([45,60,45]);
    }
  }
  // The HTTP response and WebSocket event may carry the same capture.
  if (stream && resultChanged && state.latest) {
    const {status} = state.latest;
    if (["matched", "unknown", "empty"].includes(status)) {
      failures = 0;
      waitForRelease = handAwaySince === null || performance.now() - handAwaySince < releaseDuration;
      feedback("");
      if (status === "matched") navigator.vibrate?.([45, 60, 45]);
    }
  }
  const enrolling=state.task.mode==="enroll";
  document.body.classList.toggle("enrolling", enrolling);
  $("scan-task-label").textContent=enrolling ? state.task.name : "Identify";
  $("scan-side").hidden = !enrolling;
  $("scan-side").textContent = enrolling ? handName(state.task.side) : "";
  $("scan-task-note").hidden=!enrolling;
  $("phone-samples").hidden=!enrolling;
  $("enroll-name").textContent = enrolling ? state.task.name : "";
  $("enroll-side").textContent = enrolling ? handName(state.task.side) : "";
  renderSamples();
  showResult(state.latest);
  updateButton();
}

function renderSamples() {
  if (state.task.mode !== "enroll") {
    $("phone-sample-list").replaceChildren();
    sampleSignature = null;
    return;
  }
  const next = nextSlot(), current = cameraSlot ?? next;
  const count = slots.filter(occupied).length;
  $("scan-task-note").textContent = current === undefined ? "Captured" :
    `Shot ${current+1} ${enrollmentPose(current)}`;
  $("enroll-count").textContent = `Taken ${count} / 3`;
  $("enroll-hint").textContent = next === undefined
    ? "Keep this page open while saving."
    : state.retakes[next] || "Use one hand. Each shot returns you here.";
  const signature=JSON.stringify([state.task.id,state.samples.map(sample=>sample.id),state.processing,state.retakes,[...uploads.keys()]]);
  if (signature === sampleSignature) return;
  sampleSignature=signature;
  const rows = slots.map(index => {
    const sample=sampleAt(index), item=document.createElement("li");
    const retry = Boolean(state.retakes[index]) && !occupied(index);
    const pending = state.processing.includes(index) ? "Processing" : uploads.has(index) ? "Uploading" : "";
    item.className="sample-item";
    item.dataset.phase = sample ? "done" : pending ? "working" : retry ? "retry" : index === next ? "next" : "later";
    const preview = document.createElement("span");
    preview.className = "slot-preview";
    if (sample) {
      const image=document.createElement("img");
      image.src=sample.debug.roi;
      image.alt=`Shot ${index+1} crop`;
      preview.append(image);
    } else preview.textContent = String(index + 1).padStart(2, "0");
    const copy = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = enrollmentPose(index);
    const pose = document.createElement("small");
    pose.textContent = sample ? `Shot ${index+1} ready` : ["Spread fingers naturally", "Keep the whole palm in view", "Return to the first position"][index];
    copy.append(title, pose);
    item.append(preview, copy);
    if (sample) {
      const remove=document.createElement("button");
      remove.textContent="Retake";
      remove.setAttribute("aria-label", `Retake shot ${index+1}`);
      remove.onclick = () => retake(sample);
      item.append(remove);
    } else {
      const label = document.createElement("span");
      label.textContent = pending || (retry ? "Retake" : index === next ? "Pending" : "No photo");
      item.append(label);
    }
    return item;
  });
  $("phone-sample-list").replaceChildren(...rows);
}

async function retake(sample) {
  if (removingSample || !connected || opening || stream) return;
  const taskId = state.task.id;
  removingSample = true;
  updateButton();
  try {
    const response = await api(`/api/studio/samples/${sample.id}?client_id=${encodeURIComponent(sync.clientId)}`,token,{method:"DELETE"});
    sync.applyState(response.state);
  } catch(error) { feedback(error.message,true,3500); }
  finally { removingSample = false; updateButton(); }
  if (state.task.id === taskId && !occupied(sample.slot)) startCamera(sample.slot);
}

function resumeCapture() {
  failures = nextCaptureAt = 0;
  resetSteadiness();
  feedback("");
  updateButton();
}
$("resume-auto").addEventListener("click", resumeCapture);
$("auto-mode").addEventListener("click", () => {
  autoIdentify = !autoIdentify;
  $("auto-mode").setAttribute("aria-checked", String(autoIdentify));
  resumeCapture();
});
$("capture-button").addEventListener("click", () => {
  if (!connected || !state) { feedback("Disconnected. Wait for reconnection.",true); return; }
  if (!stream || video.readyState<2) { feedback("Start the camera and wait for a preview.",true); return; }
  if (capturing || state.busy) { feedback("Processing the last photo. Please wait.",true); return; }
  const enrolling = state.task.mode === "enroll";
  if (removingSample || (!enrolling && autoIdentify)) return;
  if (!ready || performance.now() - processedAt > 500) {
    feedback(ready ? "Wait for a steady green frame." : $("scan-guide").textContent || "Align your palm first.", true, 1300); return;
  }
  if (enrolling) {
    if (cameraSlot !== undefined && !occupied(cameraSlot)) void uploadEnrollment(cameraSlot);
  } else void submitCapture();
});

async function sendFrame(taskId, upload, slot) {
  // toBlob snapshots the frame before the next shutter press reuses the canvas.
  const encoded = new Promise(resolve => frame.toBlob(resolve, "image/jpeg", .91));
  resetSteadiness();
  const photo = await encoded;
  if (!photo) throw new Error("Capture failed. Try again.");
  if (state.task.id !== taskId || upload.signal.aborted) return;
  const data = new FormData();
  data.set("photo", photo, "palm.jpg");
  data.set("task_id", taskId);
  data.set("client_id", sync.clientId);
  if (slot !== undefined) data.set("slot", String(slot));
  const result = await api("/api/studio/capture", token, {method:"POST", body:data, signal:upload.signal});
  if (!result.state) throw new Error("No result yet. Check the console.");
  return result.state;
}

async function uploadEnrollment(slot) {
  const taskId = state.task.id;
  const upload = new AbortController();
  uploads.set(slot, upload);
  const timeout = setTimeout(() => upload.abort(), 30000);
  try {
    copyFrame(frame, video);
    // Take the canvas snapshot before releasing the camera. Upload stays in flight.
    const sent = sendFrame(taskId, upload, slot);
    frame.width = 0;
    stopCamera();
    renderSamples();
    navigator.vibrate?.(30);
    const snapshot = await sent;
    if (uploads.get(slot) === upload) sync.applyState(snapshot);
  } catch (error) {
    if (uploads.get(slot) !== upload) return;
    if (error.state) {
      // The inconsistent photo may be a different slot from the last response.
      sync.applyState(error.state);
    } else if (!sampleAt(slot) && !state.processing.includes(slot)) {
      feedback(upload.signal.aborted ? "Upload timed out. Check progress before continuing." :
        error instanceof TypeError ? "Network error. Check progress before continuing." : error.message, true);
    }
  } finally {
    clearTimeout(timeout);
    if (uploads.get(slot) === upload) {
      uploads.delete(slot);
      renderSamples();
      updateButton();
    }
  }
}

async function submitCapture(automatic = false) {
  if (!connected || !state || !stream || capturing || state.busy || removingSample) return;
  handAwaySince = null;
  capturing=true; updateButton(); feedback(""); $("phone-result").hidden=true;
  setGuide("Identifying…");
  const taskId=state.task.id, attempt=cameraAttempt;
  const previousResult = state.latest?.capture_id;
  const upload = new AbortController();
  pendingUpload = upload;
  const timeout = setTimeout(() => upload.abort(), 30000);
  try {
    if (!automatic) copyFrame(frame, video);
    const snapshot = await sendFrame(taskId, upload);
    if (connected && attempt === cameraAttempt) sync.applyState(snapshot);
  } catch(error) {
    if (state.task.id === taskId && cameraAttempt === attempt) {
      if (previousResult !== state.latest?.capture_id && state.latest?.status !== "retry") return;
      const message = upload.signal.aborted ? "Upload timed out. Check the console before retrying." :
        error instanceof TypeError ? "Connection error. Check the console." : error.message;
      if (automatic) {
        // Retry one rejected photo. A network timeout may conceal a successful capture.
        failures = error.status === 422 ? failures + 1 : maxFailures;
        nextCaptureAt = performance.now() + 1500;
        feedback(message, true, failures >= maxFailures ? 0 : 1500);
      } else feedback(message, true, 3000);
    }
  } finally {
    clearTimeout(timeout);
    pendingUpload = null;
    frame.width = 0;
    capturing=false;
    updateButton();
  }
}
$("start-camera").addEventListener("click",startCamera);
$("take-next").addEventListener("click",startCamera);
$("camera-toggle").addEventListener("click",stopCamera);
window.addEventListener("popstate", () => {
  if (stream || opening) stopCamera();
});
$("fullscreen").addEventListener("click", async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch { feedback("Full screen unavailable. You can keep scanning.", false, 2400); }
});
document.addEventListener("fullscreenchange", () => {
  const full = Boolean(document.fullscreenElement);
  $("fullscreen").setAttribute("aria-label", full ? "Exit full screen" : "Full screen");
  $("fullscreen").querySelector("path").setAttribute("d", full ?
    "M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5" : "M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5");
});
$("dismiss-result").addEventListener("click",()=>$("phone-result").hidden=true);
document.addEventListener("visibilitychange",()=> { if (document.hidden) stopCamera(); });
window.addEventListener("pagehide",()=> { stopCamera(); sync?.close(); });
window.addEventListener("palmverify:pause",()=> { stopCamera(); releaseTracker(); });
window.addEventListener("pageshow",event=> { if (event.persisted) location.reload(); });
video.addEventListener("resize",syncOverlay);
if (window.ResizeObserver) new ResizeObserver(syncCrop).observe(video);
else window.addEventListener("resize",syncCrop);

if (!token) {
  $("scan-connection").textContent="Offline";
  $("scan-task-label").textContent="Ready to pair";
  feedback(androidApp ? "Tap Switch computer and scan the new code." : "Scan the QR code on your computer.");
} else {
  $("start-camera").disabled=true;
  sync=syncSession(token,"phone",render,(online,message,terminal=false,code)=> {
    connected=online;
    const badge = $("scan-connection");
    badge.dataset.online = String(online);
    badge.textContent = online ? "Connected" : terminal ? "Pair again" : "Connecting";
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
      renderRecent(null);
      document.body.classList.remove("enrolling");
      $("scan-task-note").hidden=true;
      $("scan-side").hidden=true;
      $("phone-samples").hidden=true;
      $("scan-task-label").textContent=code === 4409 ? "Device busy" : "Scan again to pair";
      feedback(androidApp && code !== 4409 ? "Choose Switch computer and scan again." : message,true);
    }
    updateButton();
  });
}
