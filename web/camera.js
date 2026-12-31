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

// Same pixel geometry as palmverify.vision.roi.palm_corners (mediapipe-palm-v3).
export function palmGeometry(points, width, height) {
  const pixels = points.map(({ x, y }) => [x * width, y * height]);
  const knuckles = [5, 9, 13, 17].map(i => pixels[i]);
  const across = [pixels[17][0] - pixels[5][0], pixels[17][1] - pixels[5][1]];
  const palmWidth = Math.hypot(...across);
  if (!Number.isFinite(palmWidth) || palmWidth < 1) return { error: "Face your palm toward the camera" };
  const down = [-across[1] / palmWidth, across[0] / palmWidth];
  const middle = [0, 1].map(axis => knuckles.reduce((sum, p) => sum + p[axis], 0) / 4);
  const distance = (pixels[0][0] - middle[0]) * down[0] + (pixels[0][1] - middle[1]) * down[1];
  if (distance < 0) { down[0] *= -1; down[1] *= -1; }
  const right = [down[1], -down[0]];
  const center = middle.map((value, axis) => value + .424 * palmWidth * down[axis]);
  const half = .452 * palmWidth;
  const corners = [[-1, -1], [-1, 1], [1, 1], [1, -1]].map(([x, y]) =>
    center.map((value, axis) => value + half * (x * right[axis] + y * down[axis])));
  const captureScale = Math.min(1, 1280 / Math.max(width, height));
  let error = "";
  if (palmWidth * captureScale < 48 || palmWidth < Math.min(width, height) * .13) error = "Move closer";
  else if (Math.abs(distance) < .35 * palmWidth) error = "Flatten your hand";
  else if (corners.some(([x, y]) => x < 0 || y < 0 || x >= width || y >= height)) error = "Center your palm";
  return { center, half, corners, right, down, palmWidth, error };
}

export function drawPalmROI(canvas, geometry, ready, progress = 0) {
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!geometry?.corners) return;
  const color = ready ? "#6affcd" : "#ffcf78";
  const width = Math.max(2, Math.min(canvas.width, canvas.height) / 300);
  context.save();
  context.strokeStyle = color;
  context.fillStyle = ready ? "#63efb610" : "#ffce750a";
  context.lineWidth = width * .6;
  context.lineJoin = context.lineCap = "round";
  context.shadowColor = "#05153288";
  context.shadowBlur = width;
  context.beginPath();
  geometry.corners.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
  context.closePath(); context.fill(); context.stroke();
  // Use the same corner marks as the illustrated palm on the start screen.
  context.lineWidth = width * 1.75;
  context.beginPath();
  geometry.corners.forEach(([x, y], index, corners) => {
    const [px, py] = corners[(index + 3) % 4], [nx, ny] = corners[(index + 1) % 4];
    context.moveTo(x + (px - x) * .15, y + (py - y) * .15);
    context.lineTo(x, y);
    context.lineTo(x + (nx - x) * .15, y + (ny - y) * .15);
  });
  context.stroke();
  if (progress > 0) {
    // Trace the rotated guide in the same coordinates as the camera preview.
    const corners = geometry.corners, sides = progress * 4;
    context.beginPath();
    context.moveTo(...corners[0]);
    for (let i = 0; i < 4 && i < sides; i++) {
      const [x, y] = corners[i], [nx, ny] = corners[(i + 1) % 4];
      const fraction = Math.min(1, sides - i);
      context.lineTo(x + (nx - x) * fraction, y + (ny - y) * fraction);
    }
    context.strokeStyle = "#f5ffff";
    context.lineWidth = width * 1.35;
    context.stroke();
  }
  context.restore();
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
  if (brightness < 45) return {message: "Move to brighter light"};
  if (brightness > 235) return {message: "Avoid glare"};

  let contrast = 0;
  for (let y = 1; y < size - 1; y++) {
    for (let x = 1; x < size - 1; x++) {
      const i = y * size + x;
      const laplacian = gray[i - 1] + gray[i + 1] + gray[i - size] + gray[i + size] - 4 * gray[i];
      contrast += laplacian ** 2;
    }
  }
  const sharpness = contrast / ((size - 2) ** 2);
  if (sharpness < 14) return {message: "Hold still"};
  // Rank only valid frames. Clipping the sharpness gain limits the effect of noise.
  const detail = Math.min(1, Math.log2(sharpness / 14) / 4);
  const exposure = 1 - Math.abs(brightness - 140) / 95;
  return {message: "", score: .7 * detail + .3 * exposure};
}

export function copyFrame(canvas, video) {
  const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
  const width = Math.round(video.videoWidth * scale), height = Math.round(video.videoHeight * scale);
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
}
