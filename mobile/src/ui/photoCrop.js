// ui-ux 17: square crop + zoom before a profile photo is uploaded. The cropped image is
// drawn on a canvas on the device and only that result is uploaded; the existing size
// and type limits still apply (the caller checks them on the result).
export const OUTPUT_PX = 1024;
export const MIN_ZOOM = 1, MAX_ZOOM = 3;

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// The source rectangle (in image pixels) for a square crop.
// zoom 1 = the largest centred square; offsets -1..1 pan within the free space.
export function cropRect({width, height, zoom = 1, x = 0, y = 0}) {
  if (!(width > 0 && height > 0)) throw new Error('No image to crop.');
  const z = clamp(Number(zoom) || 1, MIN_ZOOM, MAX_ZOOM);
  const side = Math.min(width, height) / z;
  const freeX = width - side, freeY = height - side;
  const sx = freeX / 2 + clamp(x, -1, 1) * freeX / 2;
  const sy = freeY / 2 + clamp(y, -1, 1) * freeY / 2;
  return {sx: Math.round(sx), sy: Math.round(sy), side: Math.round(side)};
}

export function render(state, safe) {
  return `<div class="cropper-backdrop"></div><section class="cropper" role="dialog" aria-modal="true" aria-labelledby="crop-title">
    <h2 id="crop-title">Crop your photo</h2>
    <p class="hint">Drag to position your face in the square. Use the slider to zoom.</p>
    <div class="crop-frame" id="crop-frame"><img id="crop-image" src="${safe(state.src)}" alt="Photo to crop" draggable="false"><span class="crop-mask" aria-hidden="true"></span></div>
    <label for="crop-zoom">Zoom</label>
    <input id="crop-zoom" type="range" min="${MIN_ZOOM}" max="${MAX_ZOOM}" step="0.05" value="${safe(state.zoom || 1)}">
    <div class="confirm-actions"><button type="button" id="crop-use" class="primary">Use photo</button><button type="button" id="crop-cancel" class="secondary">Cancel</button></div>
  </section>`;
}

// Live preview: positions the image inside the square frame with a JS transform.
export function preview(img, frame, state) {
  if (!img?.naturalWidth || !frame) return;
  const box = frame.clientWidth || 1;
  const r = cropRect({width: img.naturalWidth, height: img.naturalHeight, zoom: state.zoom, x: state.x, y: state.y});
  const scale = box / r.side;
  img.style.width = `${img.naturalWidth * scale}px`;
  img.style.height = `${img.naturalHeight * scale}px`;
  img.style.transform = `translate(${-r.sx * scale}px, ${-r.sy * scale}px)`;
}

// Draws the crop and returns a JPEG data URL. canvasFactory is replaceable in tests.
export function cropToDataUrl(img, state, {size = OUTPUT_PX, canvasFactory = () => document.createElement('canvas'), quality = 0.88} = {}) {
  const r = cropRect({width: img.naturalWidth, height: img.naturalHeight, zoom: state.zoom, x: state.x, y: state.y});
  const out = Math.min(size, r.side);
  const canvas = canvasFactory();
  canvas.width = out; canvas.height = out;
  canvas.getContext('2d').drawImage(img, r.sx, r.sy, r.side, r.side, 0, 0, out, out);
  return canvas.toDataURL('image/jpeg', quality);
}

// Wires the cropper. Resolves the chosen data URL, or null when cancelled.
export function bind(root, state, {onUse, onCancel}) {
  const img = root.querySelector('#crop-image'), frame = root.querySelector('#crop-frame'), zoom = root.querySelector('#crop-zoom');
  if (!img || !frame) return;
  const draw = () => preview(img, frame, state);
  img.complete ? draw() : img.addEventListener('load', draw, {once: true});
  zoom?.addEventListener('input', () => { state.zoom = Number(zoom.value); draw(); });
  let drag = null;
  frame.addEventListener('pointerdown', (e) => { drag = {x: e.clientX, y: e.clientY, sx: state.x || 0, sy: state.y || 0}; frame.setPointerCapture?.(e.pointerId); });
  frame.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const box = frame.clientWidth || 1;
    state.x = clamp(drag.sx - (e.clientX - drag.x) / box * 2, -1, 1);
    state.y = clamp(drag.sy - (e.clientY - drag.y) / box * 2, -1, 1);
    draw();
  });
  const stop = () => { drag = null; };
  frame.addEventListener('pointerup', stop); frame.addEventListener('pointercancel', stop);
  root.querySelector('#crop-cancel')?.addEventListener('click', () => onCancel());
  root.querySelector('#crop-use')?.addEventListener('click', () => {
    try { onUse(cropToDataUrl(img, state)); } catch (e) { onCancel(e); }
  });
}

// Opens the cropper in its own layer (outside #app, so a re-render never closes it).
// Resolves the cropped data URL, or null when the member cancels.
let openHost = null, cancelOpen = null;
export function open(src, {doc = document, safe = (v) => String(v).replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]))} = {}) {
  cancelOpen?.();
  const state = {src, zoom: 1, x: 0, y: 0};
  openHost = doc.createElement('div');
  openHost.className = 'cropper-host';
  openHost.innerHTML = render(state, safe);
  doc.body.appendChild(openHost);
  doc.body.classList.add('has-sheet');
  return new Promise((resolve) => {
    const finish = (value) => { openHost?.remove(); openHost = null; cancelOpen = null; doc.body.classList.remove('has-sheet'); resolve(value); };
    cancelOpen = () => finish(null);
    bind(openHost, state, {onUse: (url) => finish(url), onCancel: () => finish(null)});
    openHost.addEventListener('keydown', (e) => { if (e.key === 'Escape') finish(null); });
    openHost.querySelector('#crop-zoom')?.focus();
  });
}
export const isOpen = () => !!openHost;
export const cancel = () => cancelOpen?.();
