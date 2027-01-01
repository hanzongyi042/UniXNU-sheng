/*
 * white_boot.cjs - build the white Apple-logo boot splash resources.
 *
 * Usage: node white_boot.cjs <AppleLogo2X.h> <new-output-dir>
 *
 * References:
 *   - AppleLogo2X.h (public Apple IOGraphics initialization image spec):
 *     source of gAppleLogoBlack2XPacked (raw LZVN stream) and
 *     gAppleLogoBlack2XClut (17-entry grayscale palette). The input file is
 *     locked by the SHA-256 digest below; no icon bytes live in this script.
 *   - lzvn_decode_base.c (Apple Open Source, BSD-3-Clause): reference for the
 *     LZVN instruction encoding, implemented here as a small bounded decoder.
 *   - RainbowSplash.h and encode_logo.cjs (previous splash format): reference
 *     for the C header layout (macros, struct, rows/spans arrays) and for the
 *     54-byte-header, 24-bit, positive-height, bottom-up BGR BMP layout only.
 *
 * Uses only Node built-ins (fs, path, crypto); no network, no child processes.
 */

'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const INPUT_SHA256 = 'b3fecb84afc89f6f830d0b9c133a633867aa87fde2a9f895e9fde4090c2ab5d1';
const SRC_W = 168;
const SRC_H = 206;
const UNPACKED_SIZE = SRC_W * SRC_H;
const PACKED_BYTES = 1982;
const CLUT_BYTES = 51;
const TARGET_H = 300;
const HEADER_NAME = 'RainbowSplash.h';
const BITMAP_NAME = 'BootLogo.bmp';
const BMP_HEADER_BYTES = 54;
const BMP_BPP = 24;

function fail(message) {
  throw new Error(message);
}

function sha256(buffer) {
  return crypto.createHash('sha256').update(buffer).digest('hex');
}

function readMacro(text, name) {
  const match = text.match(new RegExp('#define\\s+' + name + '\\s+\\(?\\s*(\\d+)\\s*\\)?'));
  if (!match) fail('missing macro ' + name);
  return Number(match[1]);
}

function readByteArray(text, name) {
  const re = new RegExp(
    '(?:static\\s+const\\s+)?(?:uint8_t|unsigned\\s+char)\\s+' + name +
    '\\s*\\[\\s*\\]\\s*=\\s*\\{([\\s\\S]*?)\\};'
  );
  const match = text.match(re);
  if (!match) fail('missing array ' + name);
  const raw = match[1].split(',');
  const bytes = [];
  for (let i = 0; i < raw.length; i++) {
    const token = raw[i].trim();
    if (token === '') {
      if (i !== raw.length - 1) fail('malformed byte list in ' + name);
      continue;
    }
    if (!/^0x[0-9a-fA-F]{1,2}$/.test(token)) fail('invalid byte token in ' + name);
    bytes.push(parseInt(token, 16));
  }
  return Buffer.from(bytes);
}

function parseSource(text) {
  const width = readMacro(text, 'kAppleLogo2XWidth');
  const height = readMacro(text, 'kAppleLogo2XHeight');
  const unpacked = readMacro(text, 'kAppleLogo2XUnpackedSize');
  if (width !== SRC_W || height !== SRC_H || unpacked !== UNPACKED_SIZE) {
    fail('unexpected AppleLogo2X.h dimensions');
  }

  const packed = readByteArray(text, 'gAppleLogoBlack2XPacked');
  if (packed.length !== PACKED_BYTES) {
    fail('gAppleLogoBlack2XPacked must be ' + PACKED_BYTES + ' bytes, got ' + packed.length);
  }
  const clut = readByteArray(text, 'gAppleLogoBlack2XClut');
  if (clut.length !== CLUT_BYTES) {
    fail('gAppleLogoBlack2XClut must be ' + CLUT_BYTES + ' bytes, got ' + clut.length);
  }
  if (clut.length % 3 !== 0) fail('CLUT byte count is not a multiple of 3');
  for (let i = 0; i < clut.length; i += 3) {
    if (clut[i] !== clut[i + 1] || clut[i] !== clut[i + 2]) {
      fail('CLUT entry ' + (i / 3) + ' is not grayscale');
    }
  }
  return { packed, clut };
}

// LZVN opcode classification derived from Apple's lzvn_decode_base.c jump table.
const OP_UNDEF = 0;
const OP_SML_D = 1;
const OP_MED_D = 2;
const OP_LRG_D = 3;
const OP_PRE_D = 4;
const OP_SML_M = 5;
const OP_LRG_M = 6;
const OP_SML_L = 7;
const OP_LRG_L = 8;
const OP_NOP = 9;
const OP_EOS = 10;

const OPCODE_KIND = (function buildOpcodeKind() {
  const kind = new Uint8Array(256).fill(OP_UNDEF);
  for (let opc = 0; opc < 256; opc++) {
    if (opc >= 0xe0) {
      if (opc === 0xe0) kind[opc] = OP_LRG_L;
      else if (opc <= 0xef) kind[opc] = OP_SML_L;
      else if (opc === 0xf0) kind[opc] = OP_LRG_M;
      else kind[opc] = OP_SML_M;
    } else if (opc >= 0xa0 && opc <= 0xbf) {
      kind[opc] = OP_MED_D;
    } else if ((opc >= 0x70 && opc <= 0x7f) || (opc >= 0xd0 && opc <= 0xdf)) {
      kind[opc] = OP_UNDEF;
    } else {
      const low = opc & 7;
      if (low <= 5) kind[opc] = OP_SML_D;
      else if (low === 7) kind[opc] = OP_LRG_D;
      else if (opc === 0x06) kind[opc] = OP_EOS;
      else if (opc === 0x0e || opc === 0x16) kind[opc] = OP_NOP;
      else if (opc <= 0x3e) kind[opc] = OP_UNDEF;
      else kind[opc] = OP_PRE_D;
    }
  }
  return kind;
})();

function lzvnDecode(src, expectedOut) {
  const n = src.length;
  const out = Buffer.alloc(expectedOut);
  let ip = 0;
  let op = 0;
  let dist = 0;

  function copyLiteral(length) {
    if (length < 0 || ip + length > n) fail('LZVN truncated literal');
    if (op + length > expectedOut) fail('LZVN output overflow');
    if (length > 0) src.copy(out, op, ip, ip + length);
    ip += length;
    op += length;
  }

  function copyMatch(length) {
    if (dist === 0 || dist > op) fail('LZVN invalid match distance');
    if (length < 0 || op + length > expectedOut) fail('LZVN output overflow');
    for (let i = 0; i < length; i++) out[op + i] = out[op + i - dist];
    op += length;
  }


  while (true) {
    if (ip >= n) fail('LZVN stream ended before EOS');
    const opc = src[ip];
    const kind = OPCODE_KIND[opc];

    if (kind === OP_UNDEF) {
      fail('LZVN undefined opcode 0x' + opc.toString(16).padStart(2, '0'));
    } else if (kind === OP_EOS) {
      if (ip + 8 > n) fail('LZVN truncated EOS');
      if (op !== expectedOut) fail('LZVN output size mismatch: got ' + op + ', expected ' + expectedOut);
      if (ip + 8 !== n) fail('LZVN trailing bytes after EOS');
      return out;
    } else if (kind === OP_NOP) {
      ip += 1;
    } else if (kind === OP_SML_L) {
      const literalLen = opc & 0x0f;
      ip += 1;
      copyLiteral(literalLen);
    } else if (kind === OP_LRG_L) {
      if (ip + 2 > n) fail('LZVN truncated opcode');
      const literalLen = src[ip + 1] + 16;
      ip += 2;
      copyLiteral(literalLen);
    } else if (kind === OP_SML_M) {
      const matchLen = opc & 0x0f;
      ip += 1;
      copyMatch(matchLen);
    } else if (kind === OP_LRG_M) {
      if (ip + 2 > n) fail('LZVN truncated opcode');
      const matchLen = src[ip + 1] + 16;
      ip += 2;
      copyMatch(matchLen);
    } else {
      let literalLen;
      let matchLen;
      if (kind === OP_SML_D) {
        if (ip + 2 > n) fail('LZVN truncated opcode');
        literalLen = (opc >> 6) & 3;
        matchLen = ((opc >> 3) & 7) + 3;
        dist = ((opc & 7) << 8) | src[ip + 1];
        ip += 2;
      } else if (kind === OP_LRG_D) {
        if (ip + 3 > n) fail('LZVN truncated opcode');
        literalLen = (opc >> 6) & 3;
        matchLen = ((opc >> 3) & 7) + 3;
        dist = src[ip + 1] | (src[ip + 2] << 8);
        ip += 3;
      } else if (kind === OP_MED_D) {
        if (ip + 3 > n) fail('LZVN truncated opcode');
        const opc23 = src[ip + 1] | (src[ip + 2] << 8);
        literalLen = (opc >> 3) & 3;
        matchLen = (((opc & 7) << 2) | (opc23 & 3)) + 3;
        dist = opc23 >> 2;
        ip += 3;
      } else if (kind === OP_PRE_D) {
        literalLen = (opc >> 6) & 3;
        matchLen = ((opc >> 3) & 7) + 3;
        ip += 1;
      } else {
        fail('internal: unhandled LZVN opcode');
      }
      copyLiteral(literalLen);
      copyMatch(matchLen);
    }
  }
}

function decodeIndices(decoded, clut) {
  const paletteCount = clut.length / 3;
  const gray = new Uint8Array(decoded.length);
  for (let i = 0; i < decoded.length; i++) {
    const index = decoded[i];
    if (index >= paletteCount) fail('palette index out of range at ' + i + ': ' + index);
    gray[i] = clut[index * 3];
  }
  return gray;
}

function findForegroundBbox(gray) {
  let minX = SRC_W;
  let minY = SRC_H;
  let maxX = -1;
  let maxY = -1;
  for (let y = 0; y < SRC_H; y++) {
    const rowBase = y * SRC_W;
    for (let x = 0; x < SRC_W; x++) {
      if (gray[rowBase + x] > 0) {
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (maxX < 0) fail('source image has no non-black foreground');
  return { minX, minY, maxX, maxY, width: maxX - minX + 1, height: maxY - minY + 1 };
}

function nearestEven(value) {
  return Math.round(value / 2) * 2;
}

// Map the foreground bounding box proportionally to TARGET_H, center it on a
// pure-black canvas whose width is rounded up to a multiple of 4, and resample
// with pixel-center bilinear interpolation on the grayscale source intensities.
function renderWhiteLogo(gray, bbox) {
  const fgW = bbox.width;
  const fgH = bbox.height;
  const scaledW = nearestEven((fgW * TARGET_H) / fgH);
  if (scaledW < 2) fail('scaled logo width is too small');
  const finalW = Math.ceil(scaledW / 4) * 4;
  const finalH = TARGET_H;
  if (finalW % 2 !== 0 || finalH % 2 !== 0) fail('final dimensions must be even');
  const leftBorder = (finalW - scaledW) / 2;
  const rightBorder = finalW - scaledW - leftBorder;
  if (!Number.isInteger(leftBorder) || leftBorder !== rightBorder) fail('borders are not symmetric');

  const rgb = new Uint8Array(finalW * finalH * 3);

  function sample(x, y) {
    if (x < 0 || x >= SRC_W || y < 0 || y >= SRC_H) return 0;
    return gray[y * SRC_W + x];
  }

  const ratioX = fgW / scaledW;
  const ratioY = fgH / finalH;
  for (let oy = 0; oy < finalH; oy++) {
    const sy = bbox.minY + (oy + 0.5) * ratioY - 0.5;
    const y0 = Math.floor(sy);
    const fy = sy - y0;
    for (let ox = 0; ox < scaledW; ox++) {
      const sx = bbox.minX + (ox + 0.5) * ratioX - 0.5;
      const x0 = Math.floor(sx);
      const fx = sx - x0;
      const v00 = sample(x0, y0);
      const v10 = sample(x0 + 1, y0);
      const v01 = sample(x0, y0 + 1);
      const v11 = sample(x0 + 1, y0 + 1);
      const blended =
        v00 * (1 - fx) * (1 - fy) +
        v10 * fx * (1 - fy) +
        v01 * (1 - fx) * fy +
        v11 * fx * fy;
      let v = Math.round(blended);
      if (v < 0) v = 0;
      if (v > 255) v = 255;
      const dst = (oy * finalW + leftBorder + ox) * 3;
      rgb[dst] = v;
      rgb[dst + 1] = v;
      rgb[dst + 2] = v;
    }
  }

  return { rgb, finalW, finalH, scaledW, leftBorder, rightBorder };
}

function hexRgb(pixel) {
  return '0x' + pixel.toString(16).toUpperCase().padStart(6, '0');
}

function encodeSpans(rgb, width, height) {
  const rows = new Array(height + 1);
  const spans = [];
  for (let y = 0; y < height; y++) {
    rows[y] = spans.length;
    if (spans.length > 0xffff) fail('row offset exceeds UINT16');
    let skip = 0;
    const rowBase = y * width * 3;
    for (let x = 0; x < width; x++) {
      const p = rowBase + x * 3;
      const r = rgb[p];
      const g = rgb[p + 1];
      const b = rgb[p + 2];
      if (r !== g || g !== b) fail('non-grayscale pixel in rendered image');
      const pixel = (r << 16) | (g << 8) | b;
      if (pixel === 0) {
        skip++;
      } else {
        const last = spans.length > 0 ? spans[spans.length - 1] : null;
        if (last && skip === 0 && last.pixel === pixel) {
          last.length++;
        } else {
          spans.push({ skip, length: 1, pixel });
        }
        skip = 0;
      }
    }
    if (skip > 0xffff) fail('skip exceeds UINT16');
  }
  rows[height] = spans.length;
  if (spans.length > 0xffff) fail('row offset exceeds UINT16');
  for (const span of spans) {
    if (span.skip > 0xffff || span.length < 1 || span.length > 0xffff) {
      fail('span field exceeds UINT16');
    }
    if (span.pixel <= 0 || span.pixel > 0xffffff) fail('span pixel is not a non-black 24-bit value');
  }
  return { rows, spans };
}

function buildHeader(width, height, rows, spans) {
  const lines = [];
  lines.push('/** @file');
  lines.push('  White Apple logo boot splash data generated from AppleLogo2X.h.');
  lines.push('');
  lines.push('  Format: per-row run-length spans over a pure black background. Pixel is');
  lines.push('  24-bit RGB (0xRRGGBB); every pixel is grayscale with R = G = B.');
  lines.push('  Skip counts black pixels from the previous span end in the same row.');
  lines.push('  Header layout follows the previous RainbowSplash.h resource.');
  lines.push('**/');
  lines.push('');
  lines.push('#ifndef RAINBOW_SPLASH_H_');
  lines.push('#define RAINBOW_SPLASH_H_');
  lines.push('');
  lines.push('#define RAINBOW_SPLASH_WIDTH  ' + width);
  lines.push('#define RAINBOW_SPLASH_HEIGHT ' + height);
  lines.push('');
  lines.push('typedef struct {');
  lines.push('  UINT16  Skip;');
  lines.push('  UINT16  Length;');
  lines.push('  UINT32  Pixel;');
  lines.push('} RAINBOW_SPLASH_SPAN;');
  lines.push('');
  lines.push('STATIC CONST UINT16  mRainbowSplashRows[RAINBOW_SPLASH_HEIGHT + 1] = {');
  for (let i = 0; i < rows.length; i += 16) {
    const chunk = rows.slice(i, i + 16).map(function (v) {
      return String(v).padStart(5);
    }).join(', ');
    lines.push('  ' + chunk + (i + 16 < rows.length ? ',' : ''));
  }
  lines.push('};');
  lines.push('');
  lines.push('STATIC CONST RAINBOW_SPLASH_SPAN  mRainbowSplashSpans[] = {');
  const spanTexts = spans.map(function (s) {
    return '{ ' + s.skip + ', ' + s.length + ', ' + hexRgb(s.pixel) + ' }';
  });
  for (let i = 0; i < spanTexts.length; i += 4) {
    const chunk = spanTexts.slice(i, i + 4).join(', ');
    lines.push('  ' + chunk + (i + 4 < spanTexts.length ? ',' : ''));
  }
  lines.push('};');
  lines.push('');
  lines.push('#endif');
  lines.push('');
  const header = lines.join('\n');
  if (/[^\x00-\x7f]/.test(header)) fail('generated header is not pure ASCII');
  return Buffer.from(header, 'ascii');
}

function buildBmp(rgb, width, height) {
  const rowBytes = width * 3;
  if (rowBytes % 4 !== 0) fail('BMP row stride is not 4-byte aligned');
  const imageBytes = rowBytes * height;
  const fileBytes = BMP_HEADER_BYTES + imageBytes;
  const bmp = Buffer.alloc(fileBytes);

  bmp.write('BM', 0, 2, 'ascii');
  bmp.writeUInt32LE(fileBytes, 2);
  bmp.writeUInt32LE(0, 6);
  bmp.writeUInt32LE(BMP_HEADER_BYTES, 10);
  bmp.writeUInt32LE(40, 14);
  bmp.writeInt32LE(width, 18);
  bmp.writeInt32LE(height, 22);
  bmp.writeUInt16LE(1, 26);
  bmp.writeUInt16LE(BMP_BPP, 28);
  bmp.writeUInt32LE(0, 30);
  bmp.writeUInt32LE(imageBytes, 34);
  bmp.writeInt32LE(0, 38);
  bmp.writeInt32LE(0, 42);
  bmp.writeUInt32LE(0, 46);
  bmp.writeUInt32LE(0, 50);

  for (let y = 0; y < height; y++) {
    const srcBase = y * width * 3;
    // Positive height: the bottom source row is stored first.
    const dstBase = BMP_HEADER_BYTES + (height - 1 - y) * rowBytes;
    for (let x = 0; x < width; x++) {
      const s = srcBase + x * 3;
      const d = dstBase + x * 3;
      if (s < 0 || s + 3 > rgb.length || d < BMP_HEADER_BYTES || d + 3 > fileBytes) {
        fail('pixel write out of bounds');
      }
      bmp[d] = rgb[s + 2];
      bmp[d + 1] = rgb[s + 1];
      bmp[d + 2] = rgb[s];
    }
  }
  return bmp;
}

function summarizeRgb(rgb) {
  let nonBlack = 0;
  const levels = new Set();
  for (let i = 0; i < rgb.length; i += 3) {
    const v = rgb[i];
    if (v > 0) {
      nonBlack++;
      levels.add(v);
    }
  }
  return { nonBlackPixels: nonBlack, grayLevels: levels.size };
}

function main() {
  const args = process.argv.slice(2);
  if (args.length !== 2 || args[0] === '' || args[1] === '') {
    console.error('Usage: node white_boot.cjs <AppleLogo2X.h> <new-output-dir>');
    process.exitCode = 2;
    return;
  }
  try {
    const inputPath = args[0];
    const outDir = path.resolve(args[1]);

    const rawInput = fs.readFileSync(inputPath);
    const inputDigest = sha256(rawInput);
    if (inputDigest !== INPUT_SHA256) {
      fail('input SHA-256 mismatch: expected ' + INPUT_SHA256 + ', got ' + inputDigest);
    }
    const parsed = parseSource(rawInput.toString('utf8'));
    const packed = parsed.packed;
    const clut = parsed.clut;
    const decoded = lzvnDecode(packed, UNPACKED_SIZE);
    const gray = decodeIndices(decoded, clut);
    const bbox = findForegroundBbox(gray);
    const rendered = renderWhiteLogo(gray, bbox);
    const encoded = encodeSpans(rendered.rgb, rendered.finalW, rendered.finalH);
    const rows = encoded.rows;
    const spans = encoded.spans;
    const header = buildHeader(rendered.finalW, rendered.finalH, rows, spans);
    const bmp = buildBmp(rendered.rgb, rendered.finalW, rendered.finalH);
    const renderStats = summarizeRgb(rendered.rgb);

    const outputs = {};
    outputs[HEADER_NAME] = { bytes: header.length, sha256: sha256(header) };
    outputs[BITMAP_NAME] = { bytes: bmp.length, sha256: sha256(bmp) };

    const stats = {
      source: {
        sha256: inputDigest,
        width: SRC_W,
        height: SRC_H,
        packedBytes: packed.length,
        clutBytes: clut.length,
        unpackedBytes: decoded.length,
        unpackedSha256: sha256(decoded)
      },
      bbox: {
        left: bbox.minX,
        top: bbox.minY,
        right: bbox.maxX,
        bottom: bbox.maxY,
        width: bbox.width,
        height: bbox.height
      },
      transform: {
        targetHeight: TARGET_H,
        scaledWidth: rendered.scaledW,
        finalWidth: rendered.finalW,
        finalHeight: rendered.finalH,
        leftBorder: rendered.leftBorder,
        rightBorder: rendered.rightBorder
      },
      render: renderStats,
      spans: {
        count: spans.length,
        rowOffsets: rows.length
      },
      outputs: outputs
    };

    if (fs.existsSync(outDir)) fail('output directory already exists; refusing to overwrite');
    const headerPath = path.join(outDir, HEADER_NAME);
    const bitmapPath = path.join(outDir, BITMAP_NAME);
    try {
      fs.mkdirSync(outDir);
    } catch (error) {
      if (error && error.code === 'EEXIST') fail('output directory already exists; refusing to overwrite');
      throw error;
    }
    fs.writeFileSync(headerPath, header, { flag: 'wx' });
    fs.writeFileSync(bitmapPath, bmp, { flag: 'wx' });

    console.log(JSON.stringify(stats, null, 2));
  } catch (error) {
    console.error('white_boot: ' + (error && error.message ? error.message : String(error)));
    process.exitCode = 1;
  }
}

main();
