/**
 * Minimal zero-dependency QR Code Model 2 generator (ISO/IEC 18004, Byte mode, EC Level M, Versions 1–8).
 * Produces crisp SVG QR codes for classroom projector join links (up to 152 UTF-8 bytes) with no external library.
 */

// GF(256) lookup tables with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D).
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
}

function gfMul(a, b) {
  return a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGenerator(degree) {
  let poly = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array(poly.length + 1).fill(0);
    const root = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], root);
    }
    poly = next;
  }
  return poly;
}

/** Computes `ecLen` Reed-Solomon error correction bytes for `data`. */
export function rsRemainder(data, ecLen) {
  const gen = rsGenerator(ecLen);
  const rem = new Uint8Array(ecLen);
  for (const b of data) {
    const factor = b ^ rem[0];
    for (let i = 0; i < ecLen - 1; i++) rem[i] = rem[i + 1];
    rem[ecLen - 1] = 0;
    if (factor !== 0) {
      for (let i = 0; i < ecLen; i++) {
        rem[i] ^= gfMul(gen[i + 1], factor);
      }
    }
  }
  return rem;
}

// ISO/IEC 18004 Table 9 — EC Level M specifications for Versions 1–8.
// blocks: [[count, dataCodewords], ...]
const VERSIONS_M = [
  {
    v: 1,
    cap: 14,
    dataTotal: 16,
    ecPerBlock: 10,
    blocks: [[1, 16]],
    align: [],
  },
  {
    v: 2,
    cap: 26,
    dataTotal: 28,
    ecPerBlock: 16,
    blocks: [[1, 28]],
    align: [6, 18],
  },
  {
    v: 3,
    cap: 42,
    dataTotal: 44,
    ecPerBlock: 26,
    blocks: [[1, 44]],
    align: [6, 22],
  },
  {
    v: 4,
    cap: 62,
    dataTotal: 64,
    ecPerBlock: 18,
    blocks: [[2, 32]],
    align: [6, 26],
  },
  {
    v: 5,
    cap: 84,
    dataTotal: 86,
    ecPerBlock: 24,
    blocks: [[2, 43]],
    align: [6, 30],
  },
  {
    v: 6,
    cap: 106,
    dataTotal: 108,
    ecPerBlock: 16,
    blocks: [[4, 27]],
    align: [6, 34],
  },
  {
    v: 7,
    cap: 122,
    dataTotal: 124,
    ecPerBlock: 18,
    blocks: [[4, 31]],
    align: [6, 22, 38],
  },
  {
    v: 8,
    cap: 152,
    dataTotal: 154,
    ecPerBlock: 22,
    blocks: [[2, 38], [2, 39]],
    align: [6, 24, 42],
  },
];

function bchFormatM(mask) {
  // EC Level M = 00 (0), 3-bit mask -> 5-bit data
  const data = (0 << 3) | (mask & 7);
  let rem = data << 10;
  for (let i = 14; i >= 10; i--) {
    if ((rem >> i) & 1) rem ^= 0x537 << (i - 10);
  }
  return ((data << 10) | rem) ^ 0x5412;
}

function bchVersion(version) {
  let rem = version << 12;
  for (let i = 17; i >= 12; i--) {
    if ((rem >> i) & 1) rem ^= 0x1f25 << (i - 12);
  }
  return (version << 12) | rem;
}

function encodeCodewords(bytes, spec) {
  const bits = [];
  const pushBits = (val, len) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
  };
  // Byte mode indicator (0100) + 8-bit character count (Versions 1–9)
  pushBits(0b0100, 4);
  pushBits(bytes.length, 8);
  for (const b of bytes) pushBits(b, 8);
  // Terminator (up to 4 zero bits)
  const maxBits = spec.dataTotal * 8;
  for (let i = 0; i < 4 && bits.length < maxBits; i++) bits.push(0);
  // Pad to byte boundary
  while (bits.length % 8 !== 0) bits.push(0);

  const data = new Uint8Array(spec.dataTotal);
  let byteCount = bits.length / 8;
  for (let i = 0; i < byteCount; i++) {
    let v = 0;
    for (let j = 0; j < 8; j++) v = (v << 1) | bits[i * 8 + j];
    data[i] = v;
  }
  // Pad codewords 0xEC, 0x11 alternating
  const pads = [0xec, 0x11];
  let p = 0;
  while (byteCount < spec.dataTotal) {
    data[byteCount++] = pads[p];
    p ^= 1;
  }

  // Split into RS blocks & compute EC codewords
  const dataBlocks = [];
  const ecBlocks = [];
  let offset = 0;
  for (const [count, len] of spec.blocks) {
    for (let c = 0; c < count; c++) {
      const slice = data.slice(offset, offset + len);
      offset += len;
      dataBlocks.push(slice);
      ecBlocks.push(rsRemainder(slice, spec.ecPerBlock));
    }
  }

  // Interleave data codewords, then EC codewords
  const out = [];
  const maxDataLen = Math.max(...dataBlocks.map((b) => b.length));
  for (let i = 0; i < maxDataLen; i++) {
    for (const blk of dataBlocks) if (i < blk.length) out.push(blk[i]);
  }
  for (let i = 0; i < spec.ecPerBlock; i++) {
    for (const blk of ecBlocks) out.push(blk[i]);
  }
  return { codewords: new Uint8Array(out), dataBlocks, ecBlocks };
}

function buildTemplate(spec) {
  const size = 17 + spec.v * 4;
  const mod = Array.from({ length: size }, () => new Uint8Array(size));
  const fn = Array.from({ length: size }, () => new Uint8Array(size));

  const setFn = (r, c, dark) => {
    if (r < 0 || r >= size || c < 0 || c >= size) return;
    mod[r][c] = dark ? 1 : 0;
    fn[r][c] = 1;
  };

  // Finder patterns + 1-module separators
  const placeFinder = (row, col) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = row + dr;
        const c = col + dc;
        if (r < 0 || r >= size || c < 0 || c >= size) continue;
        const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const onBorder = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const inCore = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        setFn(r, c, inOuter && (onBorder || inCore));
      }
    }
  };
  placeFinder(0, 0);
  placeFinder(0, size - 7);
  placeFinder(size - 7, 0);

  // Alignment patterns (Versions 2+)
  const centers = spec.align;
  for (const r of centers) {
    for (const c of centers) {
      if (fn[r][c]) continue; // skip overlap with finder patterns
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const dist = Math.max(Math.abs(dr), Math.abs(dc));
          setFn(r + dr, c + dc, dist !== 1);
        }
      }
    }
  }

  // Timing patterns
  for (let i = 8; i < size - 8; i++) {
    if (!fn[6][i]) setFn(6, i, i % 2 === 0);
    if (!fn[i][6]) setFn(i, 6, i % 2 === 0);
  }

  // Dark module
  setFn(size - 8, 8, true);

  // Reserve format info areas
  for (let i = 0; i <= 8; i++) {
    if (!fn[8][i]) setFn(8, i, false);
    if (!fn[i][8]) setFn(i, 8, false);
  }
  for (let i = size - 8; i < size; i++) {
    if (!fn[8][i]) setFn(8, i, false);
    if (!fn[i][8]) setFn(i, 8, false);
  }

  // Version info blocks (Versions 7+)
  if (spec.v >= 7) {
    const bits = bchVersion(spec.v);
    for (let i = 0; i < 18; i++) {
      const bit = ((bits >> i) & 1) === 1;
      const a = Math.floor(i / 3);
      const b = size - 11 + (i % 3);
      setFn(a, b, bit);
      setFn(b, a, bit);
    }
  }

  return { size, mod, fn };
}

function writeFormat(mod, size, mask) {
  const bits = bchFormatM(mask);
  const bit = (i) => ((bits >> i) & 1) === 1 ? 1 : 0;

  // Around top-left finder
  const tl = [
    [8, 0],
    [8, 1],
    [8, 2],
    [8, 3],
    [8, 4],
    [8, 5],
    [8, 7],
    [8, 8],
    [7, 8],
    [5, 8],
    [4, 8],
    [3, 8],
    [2, 8],
    [1, 8],
    [0, 8],
  ];
  for (let i = 0; i < 15; i++) {
    const [r, c] = tl[i];
    mod[r][c] = bit(14 - i);
  }
  // Split between bottom-left and top-right finders
  for (let i = 0; i < 7; i++) mod[size - 1 - i][8] = bit(14 - i);
  for (let i = 0; i < 8; i++) mod[8][size - 8 + i] = bit(7 - i);
}

const MASK_FN = [
  (r, c) => (r + c) % 2 === 0,
  (r) => r % 2 === 0,
  (_r, c) => c % 3 === 0,
  (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0,
  (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0,
  (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
];

function penaltyScore(mod, size) {
  let score = 0;
  // Rule 1: 5+ consecutive same-colored modules in row/col
  for (let r = 0; r < size; r++) {
    let runR = 1;
    let runC = 1;
    for (let c = 1; c < size; c++) {
      if (mod[r][c] === mod[r][c - 1]) runR++;
      else {
        if (runR >= 5) score += 3 + (runR - 5);
        runR = 1;
      }
      if (mod[c][r] === mod[c - 1][r]) runC++;
      else {
        if (runC >= 5) score += 3 + (runC - 5);
        runC = 1;
      }
    }
    if (runR >= 5) score += 3 + (runR - 5);
    if (runC >= 5) score += 3 + (runC - 5);
  }
  // Rule 2: 2x2 same-colored blocks
  for (let r = 0; r < size - 1; r++) {
    for (let c = 0; c < size - 1; c++) {
      const v = mod[r][c];
      if (
        v === mod[r][c + 1] && v === mod[r + 1][c] && v === mod[r + 1][c + 1]
      ) {
        score += 3;
      }
    }
  }
  // Rule 4: dark/light balance
  let dark = 0;
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) dark += mod[r][c];
  }
  const pct = (dark * 100) / (size * size);
  score += Math.floor(Math.abs(pct - 50) / 5) * 10;
  return score;
}

/**
 * Generates a QR Code matrix for `text` (UTF-8, EC Level M, Versions 1–8).
 * Returns `{ version, size, mask, modules, dataBlocks, ecBlocks }`.
 */
export function qrMatrix(text) {
  const bytes = new TextEncoder().encode(String(text));
  const spec = VERSIONS_M.find((s) => bytes.length <= s.cap);
  if (!spec) {
    throw new Error(`QR payload too long (${bytes.length} bytes, max 152).`);
  }
  const { codewords, dataBlocks, ecBlocks } = encodeCodewords(bytes, spec);
  const { size, mod: base, fn } = buildTemplate(spec);

  // Place data bits in standard upward/downward 2-column zig-zag
  let bitIdx = 0;
  const totalBits = codewords.length * 8;
  let upward = true;
  for (let col = size - 1; col >= 1; col -= 2) {
    if (col === 6) col--; // skip vertical timing column
    for (let step = 0; step < size; step++) {
      const row = upward ? size - 1 - step : step;
      for (let dc = 0; dc < 2; dc++) {
        const c = col - dc;
        if (fn[row][c]) continue;
        let bit = 0;
        if (bitIdx < totalBits) {
          bit = (codewords[bitIdx >> 3] >> (7 - (bitIdx & 7))) & 1;
          bitIdx++;
        }
        base[row][c] = bit;
      }
    }
    upward = !upward;
  }

  // Pick lowest-penalty mask among all 8 standard masks
  let bestMask = 0;
  let bestScore = Infinity;
  let bestMod = null;
  for (let m = 0; m < 8; m++) {
    const candidate = base.map((row) => new Uint8Array(row));
    const maskFn = MASK_FN[m];
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (!fn[r][c] && maskFn(r, c)) candidate[r][c] ^= 1;
      }
    }
    writeFormat(candidate, size, m);
    const sc = penaltyScore(candidate, size);
    if (sc < bestScore) {
      bestScore = sc;
      bestMask = m;
      bestMod = candidate;
    }
  }

  return {
    version: spec.v,
    size,
    mask: bestMask,
    modules: bestMod.map((row) => Array.from(row, (v) => v === 1)),
    dataBlocks,
    ecBlocks,
  };
}

/** Builds a crisp DOM `<svg>` QR code element (zero innerHTML, safe for any URL). */
export function qrSvgElement(
  text,
  { size = 260, quietZone = 4, label = "QR code to join exam" } = {},
) {
  const { size: n, modules } = qrMatrix(text);
  const full = n + quietZone * 2;
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${full} ${full}`);
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);
  svg.setAttribute("shape-rendering", "crispEdges");
  svg.classList.add("qr-svg");

  const bg = document.createElementNS(NS, "rect");
  bg.setAttribute("width", String(full));
  bg.setAttribute("height", String(full));
  bg.setAttribute("fill", "#ffffff");
  svg.append(bg);

  let d = "";
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      if (modules[r][c]) {
        d += `M${c + quietZone},${r + quietZone}h1v1h-1z`;
      }
    }
  }
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", d);
  path.setAttribute("fill", "#101828");
  svg.append(path);
  return svg;
}
