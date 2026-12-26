// Reads explanations aloud with the device's own voice.
export const voiceOn = () => { try { return localStorage.getItem("omnidoc.voice") !== "off"; } catch { return true; } };
export const setVoice = (on) => { try { localStorage.setItem("omnidoc.voice", on ? "on" : "off"); } catch { /* storage blocked */ } };

let release = null;
// Only one narration at a time: starting a new one stops the previous owner.
export function claim(stop) {
  release?.();
  release = stop;
}

export function plain(markdown) {
  return markdown
    .replace(/```[\s\S]*?```/g, " The code is shown on screen. ")
    .replace(/\[S\d+\]/g, "")
    .replace(/^\s*\|?[-:| ]+\|?\s*$/gm, "")
    .replace(/^\s*\|(.*)\|\s*$/gm, "$1.")
    .replace(/\|/g, ", ")
    .replace(/[*`#>]/g, "").replace(/ +([.,!?])/g, "$1");
}

let current = 0;
// Speaks sentence by sentence, then calls done. Returns a stop function.
export function say(text, done, minMs = 1500) {
  const synth = window.speechSynthesis;
  const mine = ++current;
  const parts = plain(text || "").split(/(?<=[.!?])\s+|\n+/).map((s) => s.trim()).filter(Boolean);
  const start = performance.now();
  let stopped = false, timer;
  const next = (i) => {
    if (stopped) return;
    if (!synth || !voiceOn() || i >= parts.length) {
      timer = setTimeout(done, Math.max(300, minMs - (performance.now() - start)));
      return;
    }
    const u = new SpeechSynthesisUtterance(parts[i]);
    let moved = false;
    const go = () => { if (!moved && !stopped) { moved = true; clearTimeout(timer); next(i + 1); } };
    u.lang = "en";
    u.onend = u.onerror = go;
    timer = setTimeout(go, 3000 + parts[i].length * 100); // some browsers never report the end
    synth.speak(u);
  };
  synth?.cancel();
  next(0);
  return () => {
    stopped = true;
    clearTimeout(timer);
    if (mine === current) synth?.cancel();
  };
}
