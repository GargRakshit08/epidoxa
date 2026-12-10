"""Build a static GitHub Pages bundle (_site/) from web/ and netlify/functions/."""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"

PURE_JS_SHA256 = r"""
const _SHA256_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function sha256Hex(str) {
  const bytes = new TextEncoder().encode(String(str));
  const bitLen = bytes.length * 8;
  const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
  const buf = new Uint8Array(paddedLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(paddedLen - 4, bitLen >>> 0, false);

  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));

  for (let off = 0; off < paddedLen; off += 64) {
    for (let i = 0; i < 16; i += 1) w[i] = view.getUint32(off + i * 4, false);
    for (let i = 16; i < 64; i += 1) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let i = 0; i < 64; i += 1) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const t1 = (h + S1 + ch + _SHA256_K[i] + w[i]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + t1) >>> 0;
      d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((x) => x.toString(16).padStart(8, "0"))
    .join("");
}

function createHash(alg) {
  if (alg !== "sha256") throw new Error(`Unsupported hash algorithm: ${alg}`);
  let data = "";
  return {
    update(chunk) {
      data += String(chunk);
      return this;
    },
    digest(enc) {
      if (enc && enc !== "hex") throw new Error(`Unsupported encoding: ${enc}`);
      return sha256Hex(data);
    },
  };
}
""".strip()

SHIM_JS = """import localApi from "./local-api.mjs";

const nativeFetch = window.fetch.bind(window);
window.fetch = async (input, init = {}) => {
  const rawUrl = typeof input === "string" ? input : input.url;
  const resolved = new URL(rawUrl, window.location.origin);
  if (resolved.pathname.startsWith("/api/")) {
    const req = input instanceof Request ? input : new Request(resolved.href, init);
    return localApi(req);
  }
  return nativeFetch(input, init);
};
"""


def build() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)

    # Ensure GitHub Pages serves underscore-prefixed files (_snapshot.mjs)
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    # Copy static frontend assets
    shutil.copy2(ROOT / "web" / "styles.css", OUT / "styles.css")
    shutil.copy2(ROOT / "web" / "app.js", OUT / "app.js")
    shutil.copy2(ROOT / "netlify" / "functions" / "_snapshot.mjs", OUT / "_snapshot.mjs")

    # Build browser-compatible local-api.mjs from netlify/functions/api.mjs
    api_src = (ROOT / "netlify" / "functions" / "api.mjs").read_text(encoding="utf-8")
    target_import = 'import { createHash } from "node:crypto";'
    if target_import not in api_src:
        raise RuntimeError("Expected node:crypto import not found in netlify/functions/api.mjs")
    (OUT / "local-api.mjs").write_text(api_src.replace(target_import, PURE_JS_SHA256, 1), encoding="utf-8")

    # Write fetch interceptor shim
    (OUT / "pages-fetch-shim.js").write_text(SHIM_JS, encoding="utf-8")

    # Rewrite index.html paths for GitHub Pages subpath hosting
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/styles.css?v=7"', 'href="./styles.css?v=7"')
    html = html.replace(
        '<script type="module" src="/static/app.js?v=7"></script>',
        '<script type="module" src="./pages-fetch-shim.js?v=1"></script>\n  <script type="module" src="./app.js?v=7"></script>',
    )
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"Built GitHub Pages bundle at {OUT}")


if __name__ == "__main__":
    build()
