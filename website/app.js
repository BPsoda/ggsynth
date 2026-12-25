"use strict";
const one = selector => document.querySelector(selector);
const all = selector => document.querySelectorAll(selector);
const sounds = JSON.parse(one("#sounds").textContent);
const audio = one("#audio");
const play = one("#play");
const seek = one("#seek");
const error = one("#player-error");
let raf;
let active;

function progress() {
  const t = Math.min(active.duration, audio.currentTime);
  const ratio = t / active.duration;
  one("#cursor").style.left = (100 * ratio) + "%";
  one("#time strong").textContent = t.toFixed(3);
  seek.value = Math.round(1000 * ratio);
  seek.setAttribute("aria-valuetext", t.toFixed(3) + " 秒");
}

function updateButton() {
  cancelAnimationFrame(raf);
  const paused = audio.paused || audio.ended;
  play.setAttribute("aria-label", paused ? "播放" : "暂停");
  one("#play path").setAttribute("d",
    paused ? "M7 4L20 12 7 20Z" : "M6 4H10V20H6ZM14 4H18V20H14Z");
  function tick() {
    progress();
    if (!audio.paused && !audio.ended) raf = requestAnimationFrame(tick);
  }
  tick();
}

function selectSound(key) {
  audio.pause();
  error.textContent = "";
  active = sounds[key];
  all("[data-sound]").forEach(button => {
    button.setAttribute("aria-pressed", button.dataset.sound === key);
  });
  one("#save").href = audio.src = key + ".wav";
  audio.load();
  one("#time span").textContent = active.duration.toFixed(3);
  one(".level").textContent = active.peak.toFixed(2) + " dBFS";
  // Power-law scaling keeps echoes visible without changing playback levels.
  const max = Math.max(...active.peaks);
  const bars = active.peaks.map((peak, i) => {
    const half = Math.max(.3, 91 * Math.pow(peak / max, .55));
    return "M" + (i * 4 + 2) + " " + (97 - half).toFixed(1) + "v" + (half * 2).toFixed(1);
  });
  one("#bars").setAttribute("d", bars.join(""));
  one(".scale").replaceChildren(...Array.from({length: 5}, (_, i) => {
    const el = document.createElement("span");
    el.textContent = (active.duration * i / 4).toFixed(2) + "s";
    return el;
  }));
  updateButton();
}

play.addEventListener("click", async () => {
  if (!audio.paused) return audio.pause();
  error.textContent = "";
  try {
    if (audio.ended) audio.currentTime = 0;
    await audio.play();
  } catch (e) {
    if (e.name !== "AbortError") error.textContent = "无法播放，请下载 WAV 后用本地播放器打开。";
  }
});
["play", "pause", "ended"].forEach(event => audio.addEventListener(event, updateButton));
seek.addEventListener("input", () => {
  audio.currentTime = active.duration * seek.value / 1000;
  progress();
});
all("[data-sound]").forEach(button => {
  button.addEventListener("click", () => selectSound(button.dataset.sound));
});
selectSound("laser");

function chooseOS(os) {
  all("[data-os]").forEach(btn => btn.setAttribute("aria-pressed", btn.dataset.os === os));
  all("[data-for]").forEach(el => el.hidden = el.dataset.for !== os);
}
all("[data-os]").forEach(btn => btn.addEventListener("click", () => chooseOS(btn.dataset.os)));
chooseOS(/Linux/.test(navigator.platform) ? "linux" : "win");

let clearMessage;
all("pre").forEach(pre => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy";
  button.innerHTML = '<svg aria-hidden="true"><use href="#copy"/></svg>复制';
  const code = pre.querySelector("code");
  button.addEventListener("click", async () => {
    const message = one("#message");
    clearTimeout(clearMessage);
    try {
      await navigator.clipboard.writeText(code.textContent);
      message.textContent = "已复制";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      message.textContent = "已选中，请手动复制";
    }
    clearMessage = setTimeout(() => message.textContent = "", 1800);
  });
  pre.append(button);
});

const links = Array.from(all("aside a"));
function markSection() {
  const end = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2;
  const current = end ? links.at(-1) : links.filter(a => one(a.hash).getBoundingClientRect().top < 155).at(-1) || links[0];
  if (current.hasAttribute("aria-current")) return;
  links.forEach(a => a.removeAttribute("aria-current"));
  current.setAttribute("aria-current", "location");
  const nav = current.parentElement;
  if (nav.scrollWidth > nav.clientWidth) {
    nav.scrollLeft = current.offsetLeft - (nav.clientWidth - current.offsetWidth) / 2;
  }
}
window.addEventListener("scroll", markSection, {passive: true});
window.addEventListener("resize", markSection);
markSection();
