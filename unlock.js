// Unlocks post texts and images that tools/build_site.py scrambled.
// Key derivation and scramble tables match the Python script byte for byte.

const PBKDF2_ITERATIONS = 150000;
const SALT_TEXT = "temeria:text:v1";
const SALT_IMAGE = "temeria:image:v1";
const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя";
const CHECK_TEXT = "unlocked";
const BLOCK = 4;
const STORAGE_KEY = "temeria:password";

class Rng {
  constructor(keyBytes) {
    const v = ((keyBytes[0] << 24) | (keyBytes[1] << 16) | (keyBytes[2] << 8) | keyBytes[3]) >>> 0;
    this.state = v || 0x9e3779b9;
  }

  next() {
    let x = this.state;
    x ^= x << 13;
    x >>>= 0;
    x ^= x >>> 17;
    x >>>= 0;
    x ^= x << 5;
    x >>>= 0;
    this.state = x;
    return x;
  }

  random() {
    return this.next() / 4294967296;
  }
}

async function deriveKey(password, salt) {
  const enc = new TextEncoder();
  const material = await crypto.subtle.importKey(
    "raw",
    enc.encode(password),
    "PBKDF2",
    false,
    ["deriveBits"]
  );
  const bits = await crypto.subtle.deriveBits(
    {
      name: "PBKDF2",
      salt: enc.encode(salt),
      iterations: PBKDF2_ITERATIONS,
      hash: "SHA-256",
    },
    material,
    256
  );
  return new Uint8Array(bits);
}

function buildDecodeMap(keyBytes) {
  const rng = new Rng(keyBytes);
  const chars = Array.from(ALPHABET);
  for (let i = chars.length - 1; i > 0; i -= 1) {
    const j = Math.floor(rng.random() * (i + 1));
    [chars[i], chars[j]] = [chars[j], chars[i]];
  }
  // Scrambling maps ALPHABET[i] -> chars[i]; decoding is the inverse.
  const map = new Map();
  for (let i = 0; i < ALPHABET.length; i += 1) {
    map.set(chars[i], ALPHABET[i]);
  }
  return map;
}

function decodeText(text, map) {
  let out = "";
  for (const ch of text) {
    out += map.get(ch) ?? ch;
  }
  return out;
}

function buildPermutation(count, keyBytes) {
  const rng = new Rng(keyBytes);
  const perm = new Array(count);
  for (let i = 0; i < count; i += 1) perm[i] = i;
  for (let i = count - 1; i > 0; i -= 1) {
    const j = Math.floor(rng.random() * (i + 1));
    const t = perm[i];
    perm[i] = perm[j];
    perm[j] = t;
  }
  return perm;
}

// Collect every text node inside the top-level [data-scramble] elements.
// Working on text nodes keeps nested markup (links, paragraphs, images) intact.
function collectTextEntries() {
  const entries = [];
  const seen = new Set();
  for (const root of document.querySelectorAll("[data-scramble]")) {
    if (root.parentElement && root.parentElement.closest("[data-scramble]")) continue;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (seen.has(node) || !node.nodeValue) continue;
      seen.add(node);
      entries.push([node, node.nodeValue]);
    }
  }
  return entries;
}

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Could not load " + src));
    img.src = src;
  });
}

async function unscrambleImage(el, password) {
  const originalSrc = el.dataset.scrambledSrc || el.getAttribute("src");
  el.dataset.scrambledSrc = originalSrc;
  const img = await loadImage(originalSrc);
  const w = img.naturalWidth;
  const h = img.naturalHeight;
  const bw = Math.floor(w / BLOCK);
  const bh = Math.floor(h / BLOCK);
  const key = await deriveKey(password, SALT_IMAGE);
  const perm = buildPermutation(bw * bh, key);

  const srcCanvas = document.createElement("canvas");
  srcCanvas.width = w;
  srcCanvas.height = h;
  const srcCtx = srcCanvas.getContext("2d", { willReadFrequently: true });
  srcCtx.drawImage(img, 0, 0);
  const srcData = srcCtx.getImageData(0, 0, w, h);
  const sp = srcData.data;

  const outCanvas = document.createElement("canvas");
  outCanvas.width = w;
  outCanvas.height = h;
  const outCtx = outCanvas.getContext("2d");
  const outData = outCtx.createImageData(w, h);
  const op = outData.data;

  // Scrambled block k belongs at original block perm[k].
  for (let k = 0; k < bw * bh; k += 1) {
    const dest = perm[k];
    const sx = (k % bw) * BLOCK;
    const sy = Math.floor(k / bw) * BLOCK;
    const dx = (dest % bw) * BLOCK;
    const dy = Math.floor(dest / bw) * BLOCK;
    for (let row = 0; row < BLOCK; row += 1) {
      for (let col = 0; col < BLOCK; col += 1) {
        const si = ((sy + row) * w + (sx + col)) * 4;
        const di = ((dy + row) * w + (dx + col)) * 4;
        op[di] = sp[si];
        op[di + 1] = sp[si + 1];
        op[di + 2] = sp[si + 2];
        op[di + 3] = sp[si + 3];
      }
    }
  }
  outCtx.putImageData(outData, 0, 0);
  el.src = outCanvas.toDataURL("image/png");
}

async function main() {
  const form = document.getElementById("unlock-form");
  const input = document.getElementById("unlock-password");
  const button = document.getElementById("unlock-button");
  const status = document.getElementById("unlock-status");
  if (!form || !input || !button || !status) return;

  const textEntries = collectTextEntries();
  const imgEls = Array.from(document.querySelectorAll("img[data-scramble-block]"));
  const originalImg = new Map(imgEls.map((el) => [el, el.getAttribute("src")]));
  let unlocked = false;

  // Localized interface strings come from data-* attributes on <body>.
  const bodyData = document.body.dataset;
  const label = (key, fallback) => bodyData[key] || fallback;

  // Remember the unlocked state for this tab so navigating to a post page does
  // not ask for the password again. sessionStorage stays on this browser tab
  // and is cleared when the tab closes or the user presses Lock.
  function remember(password) {
    try {
      sessionStorage.setItem(STORAGE_KEY, password);
    } catch (err) {
      /* ignore storage failures */
    }
  }

  function forget() {
    try {
      sessionStorage.removeItem(STORAGE_KEY);
    } catch (err) {
      /* ignore storage failures */
    }
  }

  function recall() {
    try {
      return sessionStorage.getItem(STORAGE_KEY);
    } catch (err) {
      return null;
    }
  }

  function lock() {
    for (const [node, original] of textEntries) node.nodeValue = original;
    for (const el of imgEls) el.setAttribute("src", originalImg.get(el));
    unlocked = false;
    forget();
    button.textContent = label("unlockLabel", "Unlock");
    status.textContent = label("msgLocked", "Locked.");
  }

  async function unlockWith(password, silent) {
    button.disabled = true;
    if (!silent) status.textContent = label("msgChecking", "Checking...");
    try {
      const textKey = await deriveKey(password, SALT_TEXT);
      const map = buildDecodeMap(textKey);
      if (decodeText(document.body.dataset.check || "", map) !== CHECK_TEXT) {
        if (silent) {
          forget();
        } else {
          status.textContent = label("msgWrong", "Incorrect password.");
        }
        return false;
      }
      for (const [node, original] of textEntries) {
        node.nodeValue = decodeText(original, map);
      }
      await Promise.all(imgEls.map((el) => unscrambleImage(el, password)));
      unlocked = true;
      input.value = "";
      button.textContent = label("lockLabel", "Lock");
      status.textContent = label("msgUnlocked", "Unlocked.");
      remember(password);
      return true;
    } catch (err) {
      console.error(err);
      if (silent) {
        forget();
      } else {
        status.textContent = label("msgFailed", "Could not unlock") + ": " + err.message;
      }
      return false;
    } finally {
      button.disabled = false;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (unlocked) {
      lock();
      return;
    }
    const password = input.value;
    if (!password) {
      status.textContent = label("msgEmpty", "Enter the password first.");
      return;
    }
    await unlockWith(password, false);
  });

  // Auto-unlock when arriving from another page in the same tab.
  const saved = recall();
  if (saved) await unlockWith(saved, true);
}

main();
