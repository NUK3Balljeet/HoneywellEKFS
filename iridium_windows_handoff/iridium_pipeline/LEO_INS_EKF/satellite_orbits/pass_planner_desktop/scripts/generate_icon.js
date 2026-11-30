/**
 * Zero-dependency generator for assets/icon.png and assets/icon.ico (256x256 PNG-in-ICO).
 */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const SIZE = 256;
const rgba = Buffer.alloc(SIZE * SIZE * 4);

function blendPixel(x, y, r, g, b, a) {
  if (x < 0 || y < 0 || x >= SIZE || y >= SIZE || a <= 0) return;
  const idx = (y * SIZE + x) * 4;
  const sa = a / 255;
  const da = rgba[idx + 3] / 255;
  const outA = sa + da * (1 - sa);
  if (outA <= 0) return;
  rgba[idx] = Math.round((r * sa + rgba[idx] * da * (1 - sa)) / outA);
  rgba[idx + 1] = Math.round((g * sa + rgba[idx + 1] * da * (1 - sa)) / outA);
  rgba[idx + 2] = Math.round((b * sa + rgba[idx + 2] * da * (1 - sa)) / outA);
  rgba[idx + 3] = Math.round(outA * 255);
}

const cx = SIZE / 2;
const cy = SIZE / 2;

for (let y = 0; y < SIZE; y++) {
  for (let x = 0; x < SIZE; x++) {
    // Rounded square background
    const pad = 16;
    const rad = 46;
    const dx = Math.max(0, Math.abs(x - cx) - (SIZE / 2 - pad - rad));
    const dy = Math.max(0, Math.abs(y - cy) - (SIZE / 2 - pad - rad));
    const distCorner = Math.hypot(dx, dy);
    if (distCorner <= rad) {
      const alpha = distCorner > rad - 1.5 ? Math.round((rad - distCorner) / 1.5 * 255) : 255;
      // Clean deep ocean-teal vertical gradient
      const t = y / SIZE;
      const r = Math.round(11 + t * 5);
      const g = Math.round(88 + t * 24);
      const b = Math.round(132 + t * 22);
      blendPixel(x, y, r, g, b, alpha);

      // Concentric sky-plot rings
      const dr = Math.hypot(x - cx, y - cy);
      for (const ringR of [84, 54, 26]) {
        const dRing = Math.abs(dr - ringR);
        if (dRing < 2.2) {
          blendPixel(x, y, 224, 242, 254, Math.round((1 - dRing / 2.2) * 165));
        }
      }

      // Crosshairs inside outer ring
      if (dr <= 84 && (Math.abs(x - cx) < 1.5 || Math.abs(y - cy) < 1.5)) {
        blendPixel(x, y, 224, 242, 254, 110);
      }

      // Diagonal satellite pass arc
      const arcDist = Math.abs((x - cx) * 0.65 + (y - cy) * 0.76 + 18);
      if (dr <= 84 && arcDist < 3.0) {
        blendPixel(x, y, 52, 211, 153, Math.round((1 - arcDist / 3.0) * 235));
      }

      // Satellite marker dot
      const dSat1 = Math.hypot(x - (cx + 38), y - (cy - 48));
      if (dSat1 < 12) {
        blendPixel(x, y, 255, 255, 255, dSat1 > 10 ? Math.round((12 - dSat1) / 2 * 255) : 255);
      }
      const dSat2 = Math.hypot(x - (cx - 46), y - (cy + 14));
      if (dSat2 < 9) {
        blendPixel(x, y, 251, 191, 36, dSat2 > 7 ? Math.round((9 - dSat2) / 2 * 255) : 255);
      }
    }
  }
}

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i];
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, data) {
  const typeBuf = Buffer.from(type, 'ascii');
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crcBuf]);
}

function encodePng(w, h, pixels) {
  const raw = Buffer.alloc(h * (1 + w * 4));
  for (let y = 0; y < h; y++) {
    raw[y * (1 + w * 4)] = 0;
    pixels.copy(raw, y * (1 + w * 4) + 1, y * w * 4, (y + 1) * w * 4);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0);
  ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // RGBA
  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  return Buffer.concat([
    sig,
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    pngChunk('IEND', Buffer.alloc(0)),
  ]);
}

function wrapPngAsIco(pngBuf) {
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0); // reserved
  header.writeUInt16LE(1, 2); // icon type
  header.writeUInt16LE(1, 4); // 1 image

  const entry = Buffer.alloc(16);
  entry[0] = 0; // 256 px
  entry[1] = 0; // 256 px
  entry[2] = 0; // color palette
  entry[3] = 0;
  entry.writeUInt16LE(1, 4); // color planes
  entry.writeUInt16LE(32, 6); // bpp
  entry.writeUInt32LE(pngBuf.length, 8);
  entry.writeUInt32LE(22, 12); // offset

  return Buffer.concat([header, entry, pngBuf]);
}

const assetsDir = path.resolve(__dirname, '../assets');
fs.mkdirSync(assetsDir, { recursive: true });
const png = encodePng(SIZE, SIZE, rgba);
fs.writeFileSync(path.join(assetsDir, 'icon.png'), png);
fs.writeFileSync(path.join(assetsDir, 'icon.ico'), wrapPngAsIco(png));
console.log('Generated assets/icon.png and assets/icon.ico');
