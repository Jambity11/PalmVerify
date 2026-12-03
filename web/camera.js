const VISION_BASE = "/assets/vendor/mediapipe";

export async function createTracker() {
  const { FilesetResolver, HandLandmarker } = await import(`${VISION_BASE}/vision_bundle.mjs?v=0.10.21-mime-fix`);
  const files = await FilesetResolver.forVisionTasks(`${VISION_BASE}/wasm`);
  return HandLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetPath: "/models/hand-landmarker.task", delegate: "CPU" },
    runningMode: "VIDEO",
    numHands: 2,
    minHandDetectionConfidence: .45,
    minHandPresenceConfidence: .48,
    minTrackingConfidence: .5,
  });
}

// Same pixel geometry as palmverify.vision.roi.palm_corners (mediapipe-palm-v2).
export function palmGeometry(points, width, height) {
  const pixels = points.map(({ x, y }) => [x * width, y * height]);
  const knuckles = [5, 9, 13, 17].map(i => pixels[i]);
  const across = [pixels[17][0] - pixels[5][0], pixels[17][1] - pixels[5][1]];
  const palmWidth = Math.hypot(...across);
  if (!Number.isFinite(palmWidth) || palmWidth < 1) return { error: "请将手掌正对镜头" };
  const down = [-across[1] / palmWidth, across[0] / palmWidth];
  const middle = [0, 1].map(axis => knuckles.reduce((sum, p) => sum + p[axis], 0) / 4);
  const distance = (pixels[0][0] - middle[0]) * down[0] + (pixels[0][1] - middle[1]) * down[1];
  if (distance < 0) { down[0] *= -1; down[1] *= -1; }
  const right = [down[1], -down[0]];
  const center = middle.map((value, axis) => value + .42 * Math.abs(distance) * down[axis]);
  const half = .42 * palmWidth;
  const corners = [[-1, -1], [-1, 1], [1, 1], [1, -1]].map(([x, y]) =>
    center.map((value, axis) => value + half * (x * right[axis] + y * down[axis])));
  const captureScale = Math.min(1, 1280 / Math.max(width, height));
  let error = "";
  if (palmWidth * captureScale < 48 || palmWidth < Math.min(width, height) * .13) error = "再靠近一点";
  else if (Math.abs(distance) < .35 * palmWidth) error = "手掌放平，掌心朝向镜头";
  else if (corners.some(([x, y]) => x < 0 || y < 0 || x >= width || y >= height)) error = "掌心靠边了，请移到画面中央";
  return { center, half, corners, right, down, palmWidth, error };
}

export function drawPalmROI(canvas, geometry, ready) {
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!geometry?.corners) return;
  const color = ready ? "#63efb6" : "#ffce75";
  context.strokeStyle = color;
  context.fillStyle = ready ? "#63efb612" : "#ffce7510";
  context.lineWidth = Math.max(3, canvas.width / 260);
  context.lineJoin = "round";
  context.beginPath();
  geometry.corners.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
  context.closePath(); context.fill(); context.stroke();
  context.fillStyle = color;
  for (const [x, y] of geometry.corners) {
    context.beginPath(); context.arc(x, y, context.lineWidth * 1.4, 0, Math.PI * 2); context.fill();
  }
}

export function roiQuality(context, video, geometry) {
  const size = context.canvas.width;
  const scale = size / (2 * geometry.half);
  const [rx, ry] = geometry.right, [dx, dy] = geometry.down, [cx, cy] = geometry.center;
  context.save();
  try {
    context.setTransform(scale * rx, scale * dx, scale * ry, scale * dy,
      size / 2 - scale * (rx * cx + ry * cy), size / 2 - scale * (dx * cx + dy * cy));
    context.drawImage(video, 0, 0);
  } finally {
    context.restore();
  }
  return pixelQuality(context);
}

function pixelQuality(context) {
  const size = context.canvas.width;
  const pixels = context.getImageData(0, 0, size, size).data;
  const gray = new Float32Array(size * size);
  let brightness = 0;
  for (let i = 0; i < gray.length; i++) {
    gray[i] = .299 * pixels[i * 4] + .587 * pixels[i * 4 + 1] + .114 * pixels[i * 4 + 2];
    brightness += gray[i];
  }
  brightness /= gray.length;
  if (brightness < 45) return "把手移到光线更亮的位置";
  if (brightness > 235) return "避开掌心上的强光";

  let contrast = 0;
  for (let y = 1; y < size - 1; y++) {
    for (let x = 1; x < size - 1; x++) {
      const i = y * size + x;
      const laplacian = gray[i - 1] + gray[i + 1] + gray[i - size] + gray[i + size] - 4 * gray[i];
      contrast += laplacian ** 2;
    }
  }
  return contrast / ((size - 2) ** 2) < 14 ? "画面偏模糊，请稳住手掌" : "";
}

export async function captureFrame(canvas, video) {
  const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", .91));
}
