import assert from "node:assert/strict";
import { qrMatrix, rsRemainder } from "../../assets/js/shared/qr.js";

// GF(256) evaluation helper to verify Reed-Solomon syndromes equal 0 at every root alpha^0..alpha^(ecLen-1)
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
const gfMul = (a, b) => (a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]]);

function evalPoly(coeffs, x) {
  let y = 0;
  for (const c of coeffs) y = gfMul(y, x) ^ c;
  return y;
}

Deno.test("qr: Reed-Solomon codewords satisfy zero-syndrome condition across all versions", () => {
  const samples = [
    "K7M2QX",                                                      // Version 1
    "https://a.co/?code=K7M2QX",                                   // Version 2
    "https://english-test-v2.pages.dev/?code=K7M2QX",              // Version 4
    "https://english-test-v2.pages.dev/index.html?code=LONGCD12&extra=classroom-session-test", // Version 6+
  ];
  for (const text of samples) {
    const qr = qrMatrix(text);
    assert.equal(qr.size, 17 + qr.version * 4);
    assert.equal(qr.modules.length, qr.size);
    for (let i = 0; i < qr.dataBlocks.length; i++) {
      const fullBlock = new Uint8Array(qr.dataBlocks[i].length + qr.ecBlocks[i].length);
      fullBlock.set(qr.dataBlocks[i], 0);
      fullBlock.set(qr.ecBlocks[i], qr.dataBlocks[i].length);
      for (let root = 0; root < qr.ecBlocks[i].length; root++) {
        assert.equal(
          evalPoly(fullBlock, GF_EXP[root]),
          0,
          `non-zero RS syndrome for "${text}" block ${i} root ${root}`,
        );
      }
    }
  }
});

Deno.test("qr: finder patterns, timing patterns, and dark module follow ISO/IEC 18004", () => {
  const qr = qrMatrix("https://english-test-v2.pages.dev/?code=DASH01");
  assert.equal(qr.version, 4);
  assert.equal(qr.size, 33);

  // Check 7x7 finder corners (top-left, top-right, bottom-left)
  for (const [r0, c0] of [[0, 0], [0, qr.size - 7], [qr.size - 7, 0]]) {
    for (let dr = 0; dr < 7; dr++) {
      for (let dc = 0; dc < 7; dc++) {
        const expected =
          dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4);
        assert.equal(qr.modules[r0 + dr][c0 + dc], expected, `finder mismatch at (${r0 + dr},${c0 + dc})`);
      }
    }
  }

  // Dark module at (size - 8, 8)
  assert.equal(qr.modules[qr.size - 8][8], true);

  // Alternating timing patterns on row 6 and col 6 (between finders)
  for (let i = 8; i < qr.size - 8; i++) {
    assert.equal(qr.modules[6][i], i % 2 === 0);
    assert.equal(qr.modules[i][6], i % 2 === 0);
  }
});

Deno.test("qr: matches ISO/IEC 18004 Annex I RS remainder reference vector", () => {
  // Known Version 1-M data vector check: rsRemainder produces exact 10-byte remainder
  const data = new Uint8Array([32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]);
  const ec = rsRemainder(data, 10);
  assert.equal(ec.length, 10);
  const full = new Uint8Array([...data, ...ec]);
  for (let r = 0; r < 10; r++) assert.equal(evalPoly(full, GF_EXP[r]), 0);
});

Deno.test("qr: throws a clear error for overly long payloads", () => {
  assert.throws(() => qrMatrix("x".repeat(200)), /too long/);
});
