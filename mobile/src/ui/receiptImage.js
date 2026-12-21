// quick-fixes item 10 (owner, 2 Dec): Settings › Payments › a receipt › Share. The receipt is drawn as a
// PNG (2× for sharpness) in our theme and handed to the phone's own share sheet (WhatsApp, Gmail, Drive,
// Save to Photos…), or the browser's Web Share / a download on the web. No new dependency: a canvas,
// @capacitor/filesystem (cache dir) and @capacitor/share, both already in the app.
// Privacy: the image carries ONLY product, amount, paid time (IST), status, receipt number, the MASKED
// payment reference, the member's first name when known, the test-payment line and the "not a tax
// invoice" line. Never a phone number, email, member id, Aadhaar / PAN or any other personal data.
import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {money} from '../payments.js';
import {dateTime} from '../dates.js';

export const W = 360, PAD = 24;
const C = {warm: '#FCFBF9', ink: '#25211F', terra: '#9E4F35', clay: '#F3DFD5', coral: '#ed7658', muted: '#6B625C', line: '#E7DCD4'};
const SANS = "'DM Sans', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";


// The same masking admin uses for a gateway payment id (admin_payments.masked_reference): prefix + last four.
export function maskReference(id) {
  if (typeof id !== 'string' || !id) return '—';
  const at = id.indexOf('_');
  const rest = at >= 0 ? id.slice(at + 1) : '';
  return rest ? `${id.slice(0, at)}_…${rest.slice(-4)}` : `…${id.slice(-4)}`;
}

export function firstName(profile) {
  const full = String(profile?.display_name || profile?.name || '').trim();
  const first = full.split(/\s+/)[0] || '';
  // A first name only; never anything that looks like an email, a phone number or an id.
  return /^[\p{L}][\p{L}'.-]{0,30}$/u.test(first) ? first : '';
}

// What the image says, in order. Pure: unit-tested for content and for what must never appear.
export function receiptFields(r, {name = ''} = {}) {
  const rows = [
    ['Product', r?.label || 'Payment'],
    ['Amount', money(r?.amount, r?.currency)],
    ['Paid', dateTime(r?.paid_at) || '—'],
    ['Status', r?.status_label || '—'],
    ['Receipt number', r?.receipt_number || '—'],
    ['Payment reference', maskReference(r?.payment_reference)],
  ];
  if (name) rows.push(['Name', name]);
  return {title: `Receipt ${r?.receipt_number || ''}`.trim(), rows, test: !!r?.test_payment,
    testLine: 'Test payment, no real money moved', footer: 'Payment receipt. Not a tax invoice.'};
}

export const fileName = (r) => `dhashu-receipt-${String(r?.receipt_number || 'receipt').replace(/[^A-Za-z0-9-]/g, '')}.png`;

function wrap(ctx, text, max) {
  const words = String(text).split(/\s+/); const lines = []; let line = '';
  for (const w of words) { const next = line ? line + ' ' + w : w; if (ctx.measureText(next).width > max && line) { lines.push(line); line = w; } else line = next; }
  if (line) lines.push(line);
  return lines;
}

// Draw the card (CSS px W wide; the canvas is `scale`× for sharpness). Returns the canvas.
export function drawReceipt(fields, {canvas, scale = 2, logoImage = null} = {}) {
  const ctx0 = canvas.getContext('2d');
  // First pass measures the height (values wrap on narrow amounts / long labels).
  ctx0.font = `500 15px ${SANS}`;
  const valueMax = W - PAD * 2 - 130;
  const blocks = fields.rows.map(([k, v]) => ({k, lines: wrap(ctx0, v, valueMax)}));
  let h = PAD + 30 + 16 + 34 + (fields.test ? 34 : 8);
  for (const b of blocks) h += Math.max(1, b.lines.length) * 20 + 12;
  h += 16 + 40 + PAD;
  canvas.width = Math.round(W * scale); canvas.height = Math.round(h * scale);
  const c = canvas.getContext('2d'); c.scale(scale, scale);
  // Card
  c.fillStyle = C.warm; c.fillRect(0, 0, W, h);
  c.fillStyle = C.terra; c.fillRect(0, 0, W, 6);
  let y = PAD + 22;
  // Approved wordmark; a receipt remains usable if its local asset is unavailable.
  c.fillStyle = C.ink;
  if (logoImage) c.drawImage(logoImage, PAD, y - 22, 140, 140 * 210 / 856);
  else { c.font = `700 22px ${SANS}`; c.textBaseline = 'alphabetic'; c.fillText('DhaShu', PAD, y); }
  y += 16 + 18;
  c.font = `600 18px ${SANS}`; c.fillText(fields.title, PAD, y);
  y += 16;
  if (fields.test) {
    c.font = `600 12px ${SANS}`; const tw = c.measureText(fields.testLine).width + 20;
    c.fillStyle = C.clay; roundRect(c, PAD, y, tw, 24, 12); c.fill();
    c.fillStyle = '#6E3520'; c.fillText(fields.testLine, PAD + 10, y + 16); y += 34;
  } else y += 8;
  c.strokeStyle = C.line; c.lineWidth = 1; c.beginPath(); c.moveTo(PAD, y); c.lineTo(W - PAD, y); c.stroke(); y += 22;
  for (const b of blocks) {
    c.fillStyle = C.muted; c.font = `400 13px ${SANS}`; c.fillText(b.k, PAD, y);
    c.fillStyle = b.k === 'Amount' ? C.terra : C.ink; c.font = `${b.k === 'Amount' ? 700 : 500} 15px ${SANS}`;
    b.lines.forEach((line, i) => { c.textAlign = 'right'; c.fillText(line, W - PAD, y + i * 20); c.textAlign = 'left'; });
    y += Math.max(1, b.lines.length) * 20 + 12;
  }
  c.strokeStyle = C.line; c.beginPath(); c.moveTo(PAD, y); c.lineTo(W - PAD, y); c.stroke(); y += 24;
  c.fillStyle = C.muted; c.font = `400 12px ${SANS}`; c.fillText(fields.footer, PAD, y);
  return canvas;
}
function roundRect(c, x, y, w, h, r) { c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r); c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); }

export async function renderPng(receipt, {name = '', doc = globalThis.document, scale = 2} = {}) {
  try { await doc?.fonts?.ready; } catch { /* draw with the fallback fonts */ }
  let logoImage = null;
  try {
    const image = doc.createElement('img');
    image.src = '/brand/dhashu-wordmark-20261209.png';
    await image.decode();
    logoImage = image;
  } catch { /* the receipt text is still available if the bundled logo cannot load */ }
  const canvas = drawReceipt(receiptFields(receipt, {name}), {canvas: doc.createElement('canvas'), scale, logoImage});
  const blob = await new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('Could not make the receipt image.'))), 'image/png'));
  return blob;
}

const blobToBase64 = (blob) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
  reader.onerror = () => reject(reader.error || new Error('Could not read the receipt image.'));
  reader.readAsDataURL(blob);
});

// A cancelled share sheet is not an error (Capacitor: "Share canceled"; Web Share: AbortError).
export const isCancel = (e) => e?.name === 'AbortError' || /cancel|abort|dismiss/i.test(String(e?.message || e || ''));

export function download(blob, name, {doc = globalThis.document, url = globalThis.URL} = {}) {
  const href = url.createObjectURL(blob);
  const a = Object.assign(doc.createElement('a'), {href, download: name});
  doc.body.append(a); a.click(); a.remove();
  setTimeout(() => url.revokeObjectURL(href), 1500);
  return 'downloaded';
}

async function loadNative() {
  const [{Filesystem, Directory}, {Share}] = await Promise.all([import('@capacitor/filesystem'), import('@capacitor/share')]);
  return {Filesystem, Directory, Share};
}

// Share the receipt image. Returns 'shared' | 'cancelled' | 'downloaded'; throws on a real failure (the
// screen then offers "Download instead"). Native: PNG into the cache dir (old receipt images removed),
// then the share sheet. Web: Web Share with a file where the browser can, otherwise a download.
export async function shareReceipt(receipt, {name = '', platform = 'web', load = loadNative, nav = globalThis.navigator, doc = globalThis.document, png = renderPng, toBase64 = blobToBase64} = {}) {
  const blob = await png(receipt, {name, doc});
  const title = `DhaShu receipt ${receipt?.receipt_number || ''}`.trim();
  const text = `${title} · ${money(receipt?.amount, receipt?.currency)}`;
  const file = fileName(receipt);
  try {
    if (platform !== 'web') {
      const {Filesystem, Directory, Share} = await load();
      try {
        const old = await Filesystem.readdir({path: '', directory: Directory.Cache});
        for (const f of old?.files || []) {
          const n = typeof f === 'string' ? f : f?.name;
          if (n && /^dhashu-receipt-.*\.png$/.test(n) && n !== file) await Filesystem.deleteFile({path: n, directory: Directory.Cache}).catch(() => {});
        }
      } catch { /* nothing cached yet */ }
      const saved = await Filesystem.writeFile({path: file, data: await toBase64(blob), directory: Directory.Cache});
      expectExternal('share');
      await Share.share({title, text, files: [saved.uri], dialogTitle: 'Share receipt'});
      return 'shared';
    }
    const asFile = typeof File === 'function' ? new File([blob], file, {type: 'image/png'}) : null;
    if (asFile && nav?.canShare?.({files: [asFile]})) { await nav.share({title, text, files: [asFile]}); return 'shared'; }
    return download(blob, file, {doc});
  } catch (e) {
    if (isCancel(e)) return 'cancelled';
    e.blob = blob; e.fileName = file;          // the screen's "Download instead" uses the same image
    throw e;
  }
}
