'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const INPUT_SHA256 = 'a926684cfc383debe5dda307e2b7be4c57c1bb08a2d30ec22f2b653cdda6249f';
const SRC_W = 258;
const SRC_H = 300;
const ROW_OFFSETS = SRC_H + 1;
const SPAN_COUNT = 1354;
const NONBLACK_PIXELS = 49897;
const OUT_W = SRC_W + 2;
const OUT_H = SRC_H;
const BPP = 24;
const ROW_BYTES = OUT_W * (BPP / 8);
const HEADER_BYTES = 54;
const IMAGE_BYTES = ROW_BYTES * OUT_H;
const FILE_BYTES = HEADER_BYTES + IMAGE_BYTES;

function fail(message) {
  throw new Error(message);
}

function parseHeader(text) {
  const width = text.match(/#define\s+RAINBOW_SPLASH_WIDTH\s+(\d+)\b/);
  const height = text.match(/#define\s+RAINBOW_SPLASH_HEIGHT\s+(\d+)\b/);
  if (!width || Number(width[1]) !== SRC_W || !height || Number(height[1]) !== SRC_H) {
    fail('unexpected source dimensions');
  }

  const rowsMatch = text.match(/mRainbowSplashRows\s*\[[^\]]*\]\s*=\s*\{([\s\S]*?)};/);
  if (!rowsMatch) fail('missing mRainbowSplashRows');
  const rowTokens = rowsMatch[1].trim().split(',');
  if (rowTokens.length !== ROW_OFFSETS) {
    fail(`expected ${ROW_OFFSETS} row offsets, got ${rowTokens.length}`);
  }
  const rows = rowTokens.map((token) => {
    if (!/^\s*\d+\s*$/.test(token)) fail('invalid row offset');
    const value = Number(token);
    if (!Number.isSafeInteger(value) || value < 0 || value > SPAN_COUNT) {
      fail('row offset out of range');
    }
    return value;
  });
  if (rows[0] !== 0 || rows[rows.length - 1] !== SPAN_COUNT) {
    fail('row offsets do not cover all spans');
  }
  for (let i = 1; i < rows.length; i++) {
    if (rows[i] < rows[i - 1]) fail('row offsets are not monotonic');
  }

  const spansMatch = text.match(/mRainbowSplashSpans\s*\[[^\]]*\]\s*=\s*\{([\s\S]*?)};/);
  if (!spansMatch) fail('missing mRainbowSplashSpans');
  const spanBody = spansMatch[1];
  const spanRe = /\{\s*(\d+)\s*,\s*(\d+)\s*,\s*(0x[0-9a-fA-F]+)\s*\}/g;
  const spans = [...spanBody.matchAll(spanRe)].map((match) => ({
    skip: Number(match[1]),
    length: Number(match[2]),
    pixel: Number.parseInt(match[3], 16),
  }));
  if (spanBody.replace(spanRe, '').replace(/[\s,]/g, '') !== '') {
    fail('unexpected token in mRainbowSplashSpans');
  }
  if (spans.length !== SPAN_COUNT) {
    fail(`expected ${SPAN_COUNT} spans, got ${spans.length}`);
  }
  for (const { skip, length, pixel } of spans) {
    if (!Number.isSafeInteger(skip) || skip < 0 || skip > 0xffff) {
      fail('span skip out of UINT16 range');
    }
    if (!Number.isSafeInteger(length) || length < 1 || length > 0xffff) {
      fail('span length out of UINT16 range');
    }
    if (!Number.isSafeInteger(pixel) || pixel <= 0 || pixel > 0xffffff) {
      fail('span pixel is not a non-black 24-bit value');
    }
  }
  return { rows, spans };
}

function buildBmp(rows, spans) {
  if (ROW_BYTES !== 780 || IMAGE_BYTES !== 234000 || FILE_BYTES !== 234054) {
    fail('unexpected BMP geometry');
  }
  if (ROW_BYTES % 4 !== 0) fail('row stride is not 4-byte aligned');

  const bmp = Buffer.alloc(FILE_BYTES);
  bmp.write('BM', 0, 2, 'ascii');
  bmp.writeUInt32LE(FILE_BYTES, 2);
  bmp.writeUInt32LE(0, 6);
  bmp.writeUInt32LE(HEADER_BYTES, 10);
  bmp.writeUInt32LE(40, 14);
  bmp.writeInt32LE(OUT_W, 18);
  bmp.writeInt32LE(OUT_H, 22);
  bmp.writeUInt16LE(1, 26);
  bmp.writeUInt16LE(BPP, 28);
  bmp.writeUInt32LE(0, 30);
  bmp.writeUInt32LE(IMAGE_BYTES, 34);
  bmp.writeInt32LE(0, 38);
  bmp.writeInt32LE(0, 42);
  bmp.writeUInt32LE(0, 46);
  bmp.writeUInt32LE(0, 50);

  let painted = 0;
  for (let y = 0; y < SRC_H; y++) {
    let x = 0;
    // Positive BMP height stores the bottom source row first.
    const rowBase = HEADER_BYTES + (SRC_H - 1 - y) * ROW_BYTES;
    for (let s = rows[y]; s < rows[y + 1]; s++) {
      const { skip, length, pixel } = spans[s];
      x += skip;
      const end = x + length;
      if (!Number.isSafeInteger(end) || end > SRC_W) {
        fail(`span out of bounds on row ${y}`);
      }
      const b = pixel & 0xff;
      const g = (pixel >>> 8) & 0xff;
      const r = (pixel >>> 16) & 0xff;
      for (let px = x; px < end; px++) {
        const offset = rowBase + (px + 1) * 3;
        if (offset < HEADER_BYTES || offset + 3 > FILE_BYTES) {
          fail('pixel write out of bounds');
        }
        bmp[offset] = b;
        bmp[offset + 1] = g;
        bmp[offset + 2] = r;
      }
      x = end;
      painted += length;
    }
  }
  if (painted !== NONBLACK_PIXELS) {
    fail(`expected ${NONBLACK_PIXELS} painted pixels, got ${painted}`);
  }
  return bmp;
}

function main() {
  if (process.argv.length !== 3 || process.argv[2] === '') {
    console.error('Usage: node encode_logo.cjs <output>');
    process.exitCode = 2;
    return;
  }
  try {
    const input = fs.readFileSync(path.join(__dirname, 'RainbowSplash.h'));
    const digest = crypto.createHash('sha256').update(input).digest('hex');
    if (digest !== INPUT_SHA256) fail(`RainbowSplash.h SHA-256 mismatch: ${digest}`);
    const { rows, spans } = parseHeader(input.toString('utf8'));
    const bmp = buildBmp(rows, spans);
    const output = path.resolve(process.argv[2]);
    fs.writeFileSync(output, bmp, { flag: 'wx' });
    console.log(`Wrote ${output}: ${bmp.length} bytes, ${OUT_W}x${OUT_H}, 24-bit BMP`);
  } catch (error) {
    console.error(`encode_logo: ${error.message}`);
    process.exitCode = 1;
  }
}

main();
