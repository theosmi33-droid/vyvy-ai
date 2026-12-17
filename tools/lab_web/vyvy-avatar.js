/* <vyvy-avatar>: the Vyvy figure as ONE component (figure, expressions, gaze, blinking, reactions) for every place that shows it.

   What it is: a custom element with a Shadow DOM around the brand SVG (the colours and the shapes of tools/lab_web/icon.svg are unchanged), one shared animation loop and one shared set of
   listeners for all instances. No framework, no network, no storage.

   Honesty (the user's rule 17.12.2026): the figure shows what the program REALLY does. Its states come only from the events the page passes in (`VyvyAvatar.mood`): sent, accepted, the steps the
   backend reports (laden, denken, recherche, dokumente, rechnen, pruefen), done, error, no sign of life. Nothing here counts up, fills a bar or pretends progress. Only two things are the
   component's own: the reactions to the person (gaze, typing) and sleeping after three quiet minutes.

   Privacy: no camera, no biometric eye tracking. The pointer position and the typing rhythm are read in the browser only, held in three numbers (position, time of the last key, rate), never stored, never
   sent, never logged; the content of the input is never read (the `input` event is used as a clock tick only). tests/test_lab_web.py checks the source for fetch, storage and reading of the value.

   Mapping of events to the face (the state names are the vocabulary of the page and of the lab protocol):
     sent (request leaves)        gesendet   attentive, small smile
     accepted (event start)       denken     looks up and to the side, thinks
     step laden/denken/…          the same   laden: waits, dilates slowly; recherche: scans sideways; dokumente: reads in lines; rechnen: squints, small vertical;
                                              pruefen: looks down and checks sideways
     done                         erfolg     smiles, a small hop (or frage: a question back, head tilted)
     error / no sign of life      fehler     grey, flat mouth, looks down
     person types                 schreibt   attentive, happy, slightly excited with the rhythm of the keys; focus alone: aufmerksam
     three quiet minutes          ruhe       eyes close slowly; never while a request runs, a model loads or a file is read
   Reduced motion: the pose follows the state at once; no blinking, no hop, no moving gaze.
   The element reads one custom property of the page: --vy-rim (a thin light rim for dark backgrounds; default none). */
(function (root) {
  "use strict";
  if (!root.customElements || root.customElements.get("vyvy-avatar")) return;

  const SVG = '<svg viewBox="0 0 96 96" aria-hidden="true" focusable="false">' +
    '<path fill="#1B4965" d="M 59.5,10.3 L 27,19.1 C 22,20.5 19.5,23.8 18.3,28.5 L 6.7,73.5 C 5.3,78.8 7.5,83.3 12.5,85.1 C 15.5,86.1 18.5,86.1 22,86.1 L 64.5,86.1 C 70.5,86.1 75.5,82.3 77.7,75.8 L 88.3,41.3 C 88.3,37.3 87.5,33.8 85.7,31.8 C 83.5,29.3 80.5,28.8 77,28.8 C 75,22.8 73,16.3 70.5,12.3 C 69,10.1 67,9.5 65.5,9.5 C 63.5,9.5 61.5,9.7 59.5,10.3 Z"/>' +
    '<path fill="#C8920A" stroke="#C8920A" stroke-width="0.5" stroke-linejoin="round" d="M 59.5,10.3 C 61.5,9.7 63.5,9.5 65.5,9.5 C 67,9.5 69,10.1 70.5,12.3 C 73,16.3 75,22.8 77,28.8 C 80.5,28.8 83.5,29.3 85.7,31.8 C 87.5,33.8 88.3,37.3 88.3,41.1 C 86.5,38.3 84,36.3 79.5,36 L 63,35.6 C 59.5,35.3 57.1,32.8 57.2,29.5 C 57.5,25.8 58.5,17.3 59.5,10.3 Z"/>' +
    '<g class="auge" data-e="l"><ellipse cx="33.5" cy="48.6" rx="9" ry="11" fill="#fff"/><g class="blick"><ellipse class="pupille" cx="35.5" cy="48.6" rx="3.8" ry="6" fill="#1B4965"/></g></g>' +
    '<g class="auge" data-e="r"><ellipse cx="59.3" cy="48.6" rx="9" ry="11" fill="#fff"/><g class="blick"><ellipse class="pupille" cx="61.3" cy="48.6" rx="3.8" ry="6" fill="#1B4965"/></g></g>' +
    '<path class="mund" d="M 40.5,64.8 Q 47,72.3 54.3,64.5" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/>' +
    '<path class="mund-strahlt" d="M 38.5,63.5 Q 47,75 56.3,63.2" fill="none" stroke="#fff" stroke-width="3.4" stroke-linecap="round"/>' +
    '<path class="mund-flach" d="M 41,67 L 54,67" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/></svg>';

  const STYLE = ':host{display:inline-block;width:28px;height:28px;flex:none;contain:layout style}' +
    ':host([size="gross"]){width:88px;height:88px}' +
    'svg{width:100%;height:100%;display:block;overflow:visible;transform-origin:50% 62%;transform:translateY(calc(var(--lift,0)*1px)) rotate(calc(var(--tilt,0)*1deg));filter:drop-shadow(0 0 .7px var(--vy-rim,transparent))}' +
    '.auge,.blick,.pupille{transform-box:fill-box;transform-origin:center}' +
    '.auge{transform:scaleY(var(--lid,1))}' +
    '.auge[data-e="l"] .blick{transform:translate(calc(var(--glx,0)*1px),calc(var(--gly,0)*1px))}' +
    '.auge[data-e="r"] .blick{transform:translate(calc(var(--grx,0)*1px),calc(var(--gry,0)*1px))}' +
    '.pupille{transform:scale(var(--pupil,1))}' +
    '.mund{opacity:calc(1 - var(--smile,0) - var(--flat,0))}.mund-strahlt{opacity:var(--smile,0)}.mund-flach{opacity:var(--flat,0)}' +
    ':host([data-s="fehler"]) svg{filter:grayscale(.75) drop-shadow(0 0 .7px var(--vy-rim,transparent));opacity:.8}';

  const LABEL = { bereit: "Vyvy ist bereit", aufmerksam: "Vyvy ist aufmerksam", schreibt: "Vyvy sieht dir beim Schreiben zu", gesendet: "Vyvy hat die Nachricht", hoert: "Vyvy hört zu", laden: "Vyvy lädt das Sprachmodell",
    denken: "Vyvy denkt nach", recherche: "Vyvy recherchiert", dokumente: "Vyvy liest Dokumente", rechnen: "Vyvy rechnet", pruefen: "Vyvy prüft die Antwort", frage: "Vyvy hat eine Rückfrage",
    erfolg: "Vyvy ist fertig", fehler: "Vyvy ist nicht erreichbar", ruhe: "Vyvy ruht" };

  // Pupil positions are ABSOLUTE offsets from the eye centre in figure units; [2, 0] is where the brand drawing puts them (slightly to the right), the rest pose.
  const REST = [2, 0];
  const sin = Math.sin, PI = Math.PI;
  const MUSTER = {
    denken: (t) => [0.25 + 1.25 * sin(t * 0.98), -2.75 + 0.25 * sin(t * 0.98)],
    laden: (t) => [0.6 + 0.9 * sin(t * 0.7), -2.9 + 0.2 * sin(t * 0.7)],
    recherche: (t) => [2.6 * sin(t * 2.09), 0],
    dokumente: (t) => { const u = (t / 2.6) % 2, z = Math.floor(u), p = u - z; return [-2.6 + 5.2 * p * p * (3 - 2 * p), z ? 2.6 : 1]; },
    rechnen: (t) => [0.4, sin(t * 2.6)],
    pruefen: (t) => [1.8 * sin(t * 1.57), 2.5],
    frage: () => [-1, -2.5],
    fehler: () => [REST[0], 2.5],
    gesendet: () => [REST[0], 1.2]
  };
  // lid: eye opening (1 = drawn), pupil: size, smile/flat: mouth, tilt: degrees, zeiger: how much the pointer matters (0 = looks at its work), sakkaden: tiny gaze jumps when resting
  const ZUSTAND = {
    bereit: { lid: 1, pupil: 1, smile: 0, zeiger: 1, sakkaden: true },
    aufmerksam: { lid: 1.04, pupil: 1.06, smile: 0.08, zeiger: 0.35, sakkaden: true },
    schreibt: { lid: 1.07, pupil: 1.12, smile: 0.55, zeiger: 0.2, sakkaden: true },
    hoert: { lid: 1.08, pupil: 1.2, smile: 0.15, zeiger: 0.3 },
    gesendet: { lid: 1.04, pupil: 1.1, smile: 0.3, zeiger: 0 },
    laden: { lid: 0.95, pupil: 1, smile: 0, zeiger: 0, atmen: 1.6 },
    denken: { lid: 0.92, pupil: 0.96, smile: 0, zeiger: 0 },
    recherche: { lid: 1.02, pupil: 1, smile: 0.1, zeiger: 0 },
    dokumente: { lid: 0.95, pupil: 1, smile: 0, zeiger: 0 },
    rechnen: { lid: 0.82, pupil: 0.98, smile: 0, zeiger: 0 },
    pruefen: { lid: 0.9, pupil: 0.98, smile: 0, zeiger: 0 },
    frage: { lid: 1.05, pupil: 1.04, smile: 0.1, tilt: -6, zeiger: 0.6 },
    erfolg: { lid: 0.86, pupil: 1.05, smile: 1, zeiger: 0.8, sakkaden: true },
    fehler: { lid: 0.95, pupil: 0.95, smile: 0, flat: 1, zeiger: 0 },
    ruhe: { lid: 0.22, pupil: 1, smile: 0, zeiger: 0, atmen: 0 }
  };
  const BESCHAEFTIGT = { laden: 1, denken: 1, recherche: 1, dokumente: 1, rechnen: 1, pruefen: 1, gesendet: 1 };
  const SCHLAF_NACH_MS = 180000, ZEIGER_HALTEN_MS = 3500, ZEIGER_AUSBLENDEN_MS = 1500, TIPPEN_MS = 1600;

  const reduce = root.matchMedia ? root.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  const PS = { still: null, frames: 0 };  // the test stand (VyvyAvatar._pruefstand): an override of reduced motion and a frame counter
  const still = () => (PS.still === null ? reduce.matches : PS.still);
  const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
  const rnd = (a, b) => a + Math.random() * (b - a);

  // ---- the shared state of the page: three numbers of the pointer, the typing clock, the mood, busy, sleep -------------------------------------------------------------------------------
  const V = { instanzen: new Set(), stimmung: "bereit", beschaeftigt: false, ruhe: false, aktiv: root.performance.now(), zeiger: { x: 0, y: 0, t: -1e9, unten: false, art: "mouse" },
    tippen: { zuletzt: -1e9, rate: 0, el: null, fokus: false }, laeuft: false, ruheTimer: 0, stimmungTimer: 0 };

  function jetzt() { return root.performance.now(); }
  function regung() { V.aktiv = jetzt(); if (V.ruhe) { V.ruhe = false; anstossen(); } }

  function wirksam(inst) {  // what the face shows: the page's state, refined by the person's own doings and by sleep, never over a running request
    let s = inst.live ? V.stimmung : inst.zustand;
    if (!inst.live) return s;
    const t = jetzt();
    if (s === "bereit" || s === "erfolg" || s === "frage") {
      if (!V.beschaeftigt && s === "bereit" && V.ruhe && !BESCHAEFTIGT[V.stimmung]) return "ruhe";
      if (!V.beschaeftigt && V.tippen.fokus && t - V.tippen.zuletzt < TIPPEN_MS) return "schreibt";
      if (!V.beschaeftigt && V.tippen.fokus && s === "bereit") return "aufmerksam";
    }
    return s;
  }

  // ---- gaze -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  const AUGEN = { l: [33.5, 48.6], r: [59.3, 48.6] }, MAXX = 4.4, MAXY = 4.0;
  function blickZu(inst, e, px, py) {  // a point on the page -> the absolute offset of the pupil of eye e: its own direction (the eyes converge a little), saturating with distance
    const r = inst.rect, k = 96 / (r.width || 28), ex = AUGEN[e][0], ey = AUGEN[e][1];
    const dx = (px - r.left) * k - ex, dy = (py - r.top) * k - ey, d = Math.hypot(dx, dy) || 1, m = Math.tanh(d / 34);
    return [dx / d * MAXX * m, dy / d * MAXY * m];
  }
  function zeigerGewicht(t) {
    const p = V.zeiger, alter = p.unten ? 0 : t - p.t;
    return alter < ZEIGER_HALTEN_MS ? 1 : clamp(1 - (alter - ZEIGER_HALTEN_MS) / ZEIGER_AUSBLENDEN_MS, 0, 1);
  }

  // ---- one instance -------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  class VyvyAvatar extends root.HTMLElement {
    static get observedAttributes() { return ["state"]; }
    constructor() {
      super();
      this.zustand = "bereit"; this.live = false; this.sichtbar = true; this.rect = { left: 0, top: 0, width: 28, height: 28 }; this.rectAlt = true;
      this.v = { lid: 1, pupil: 1, smile: 0, flat: 0, tilt: 0, lift: 0, glx: 0, gly: 0, grx: 0, gry: 0 };
      this.vlift = 0; this.blinkStart = -1; this.blinkDoppelt = false; this.blinkTimer = 0; this.sakkade = [0, 0]; this.sakkadeTimer = 0; this.zuletzt = ""; this.gezeichnet = {};
      this.letzterZustand = ""; this.eintritt = 0;
    }
    connectedCallback() {
      if (!this.shadowRoot) { const s = this.attachShadow({ mode: "open" }); s.innerHTML = "<style>" + STYLE + "</style>" + SVG; this.svg = s.querySelector("svg"); }
      this.live = this.hasAttribute("live");
      if (!this.live) this.zustand = this.getAttribute("state") || "bereit";
      V.instanzen.add(this); beobachten(this); this.messen(); this.planeBlinzeln(); this.planeSakkade(); this.setAttribute("data-s", wirksam(this)); anstossen();
    }
    disconnectedCallback() { V.instanzen.delete(this); clearTimeout(this.blinkTimer); clearTimeout(this.sakkadeTimer); if (this.io) this.io.disconnect(); if (this.ro) this.ro.disconnect(); }
    attributeChangedCallback(name, alt, neu) { if (name === "state" && !this.live) { this.zustand = neu || "bereit"; anstossen(); } }
    messen() { const r = this.getBoundingClientRect(); this.rect = { left: r.left, top: r.top, width: r.width || 28, height: r.height || 28 }; this.rectAlt = false; }
    planeBlinzeln() {
      clearTimeout(this.blinkTimer);
      if (still()) return;
      this.blinkTimer = setTimeout(() => { if (this.isConnected && this.sichtbar && !root.document.hidden && wirksam(this) !== "ruhe") { this.blinkStart = jetzt(); this.blinkDoppelt = Math.random() < 0.15; anstossen(); } this.planeBlinzeln(); }, rnd(2400, 6200));
    }
    planeSakkade() {
      clearTimeout(this.sakkadeTimer);
      if (still()) { this.sakkade = [0, 0]; return; }
      this.sakkadeTimer = setTimeout(() => { if (this.isConnected && this.sichtbar && !root.document.hidden) { this.sakkade = [rnd(-0.55, 0.55), rnd(-0.35, 0.35)]; anstossen(); } this.planeSakkade(); }, rnd(1100, 3200));
    }
    // the blink: 55 ms closing, 90 ms opening, sometimes twice
    blinzeln(t) {
      if (this.blinkStart < 0) return 0;
      const a = t - this.blinkStart, f = (x) => (x < 55 ? x / 55 : x < 145 ? 1 - (x - 55) / 90 : 0);
      let w = f(a);
      if (this.blinkDoppelt && a > 200) w = f(a - 200);
      if (a > (this.blinkDoppelt ? 360 : 160)) { this.blinkStart = -1; return 0; }
      return w;
    }
    // one frame: the target of every value from the state, the person and the clock; the values glide towards it (exponential, per value its own time constant)
    schritt(t, dt) {
      const s = wirksam(this), z = ZUSTAND[s] || ZUSTAND.bereit, v = this.v, stumm = still();
      if (s !== this.letzterZustand) { this.eintritt = t; if (!stumm && (s === "erfolg" || s === "gesendet") && this.letzterZustand) this.vlift = -115; this.letzterZustand = s; this.setAttribute("data-s", s); }
      const sek = t / 1000, tipp = s === "schreibt" ? clamp((V.tippen.rate - 1.2) / 4, 0, 1) : 0;
      let ziel = { lid: z.lid + 0.03 * tipp, pupil: z.pupil + 0.08 * tipp, smile: clamp(z.smile + 0.4 * tipp, 0, 1), flat: z.flat || 0, tilt: (z.tilt || 0) + (still ? 0 : 1.1 * tipp * sin(sek * 6.9)) };
      if (!stumm && z.atmen) { ziel.pupil *= 1 + 0.05 * sin(sek * 2 * PI / z.atmen); }
      if (!stumm && s === "ruhe") { ziel.lid = 0.2 + 0.03 * sin(sek * 1.3); }
      // gaze: the pattern of the state, or the rest pose; the pointer and the input field pull it by their weight
      if (this.rectAlt) this.messen();
      const muster = MUSTER[s], basis = muster ? muster(stumm ? 0 : sek) : REST;
      let gl = basis, gr = basis;
      const zg = stumm ? 0 : zeigerGewicht(t) * z.zeiger, tippt = !stumm && V.tippen.fokus && V.tippen.el && (s === "schreibt" || s === "aufmerksam");
      if (tippt && this.rect) {
        const T = V.tippen; if (!T.rect || t - T.rectT > 250) { T.rect = T.el.getBoundingClientRect(); T.rectT = t; }  // one layout read in a quarter second, never one per frame
        const pr = T.rect, px = pr.left + pr.width * 0.5, py = pr.top + pr.height * 0.5, w = s === "schreibt" ? 0.9 : 0.7;
        const a = blickZu(this, "l", px, py), b = blickZu(this, "r", px, py);
        gl = [gl[0] + (a[0] - gl[0]) * w, gl[1] + (a[1] - gl[1]) * w]; gr = [gr[0] + (b[0] - gr[0]) * w, gr[1] + (b[1] - gr[1]) * w];
      } else if (zg > 0.001) {
        const p = V.zeiger, a = blickZu(this, "l", p.x, p.y), b = blickZu(this, "r", p.x, p.y);
        gl = [gl[0] + (a[0] - gl[0]) * zg, gl[1] + (a[1] - gl[1]) * zg]; gr = [gr[0] + (b[0] - gr[0]) * zg, gr[1] + (b[1] - gr[1]) * zg];
      }
      if (!stumm && z.sakkaden && zg < 0.05) {  // a resting eye is never perfectly still: a tiny jump every one to three seconds (a timer decides, the loop only glides)
        gl = [gl[0] + this.sakkade[0], gl[1] + this.sakkade[1]]; gr = [gr[0] + this.sakkade[0], gr[1] + this.sakkade[1]];
      }
      const kz = (T) => 1 - Math.exp(-dt / T), muster2 = !!muster, tg = muster2 && !zg ? 0.22 : 0.085;  // gaze: quick when it follows a person, calmer when it follows its own work
      const blink = stumm ? 0 : this.blinzeln(t);
      if (stumm) { Object.assign(v, ziel, { glx: gl[0] - REST[0], gly: gl[1], grx: gr[0] - REST[0], gry: gr[1], lift: 0 }); }
      else {
        v.lid += (ziel.lid - v.lid) * kz(s === "ruhe" ? 0.45 : 0.11); v.pupil += (ziel.pupil - v.pupil) * kz(0.2); v.smile += (ziel.smile - v.smile) * kz(0.22); v.flat += (ziel.flat - v.flat) * kz(0.22);
        v.tilt += (ziel.tilt - v.tilt) * kz(0.28);
        v.glx += (gl[0] - REST[0] - v.glx) * kz(tg); v.gly += (gl[1] - v.gly) * kz(tg); v.grx += (gr[0] - REST[0] - v.grx) * kz(tg); v.gry += (gr[1] - v.gry) * kz(tg);
        const n = Math.ceil(dt / 0.008), h = dt / n;  // a soft spring (px) in small steps: a keystroke or a hop is a small impulse that settles in a quarter of a second
        for (let i = 0; i < n; i++) { this.vlift += (-380 * v.lift - 31 * this.vlift) * h; v.lift += this.vlift * h; }
      }
      const lidFrame = v.lid * (1 - 0.92 * blink);
      this.zeichne({ "--lid": lidFrame, "--pupil": v.pupil, "--smile": v.smile, "--flat": v.flat, "--tilt": v.tilt, "--lift": v.lift * (this.rect.width / 28), "--glx": v.glx, "--gly": v.gly, "--grx": v.grx, "--gry": v.gry });
      // does the next frame change anything? (a pattern, a blink, a gliding value, a spring, the pointer)
      const ruhig = stumm || !muster && blink === 0 && this.blinkStart < 0 && zg <= 0.001 && !tippt && Math.abs(this.vlift) < 0.5 && Math.abs(v.lift) < 0.01 && !(z.atmen && !stumm)
        && Math.abs(ziel.lid - v.lid) < 0.002 && Math.abs(ziel.pupil - v.pupil) < 0.002 && Math.abs(ziel.smile - v.smile) < 0.002 && Math.abs(ziel.tilt - v.tilt) < 0.02 && Math.abs(gl[0] - REST[0] - v.glx) < 0.01 && Math.abs(gl[1] - v.gly) < 0.01;
      return !ruhig;
    }
    zeichne(w) {
      const g = this.gezeichnet, st = this.svg.style;
      for (const k in w) { const x = Math.round(w[k] * 1000) / 1000; if (g[k] !== x) { g[k] = x; st.setProperty(k, x); } }
    }
  }

  // ---- the shared loop: runs only while something moves ------------------------------------------------------------------------------------------------------------------------------
  let letzte = 0, frame = 0;
  function tick(t) {
    frame = 0; PS.frames++;
    const dt = clamp((t - (letzte || t)) / 1000, 0.001, 0.25); letzte = t;  // real time: at a low frame rate the face still arrives on time
    let weiter = false;
    V.instanzen.forEach((i) => { if (i.sichtbar && i.schritt(t, dt)) weiter = true; });
    if (weiter && !root.document.hidden) frame = root.requestAnimationFrame(tick); else letzte = 0;
  }
  function anstossen() { if (!frame && !root.document.hidden) frame = root.requestAnimationFrame(tick); }

  function beobachten(inst) {
    if (root.IntersectionObserver) { inst.io = new root.IntersectionObserver((e) => { inst.sichtbar = e[e.length - 1].isIntersecting; if (inst.sichtbar) { inst.messen(); anstossen(); } }); inst.io.observe(inst); }
    if (root.ResizeObserver) { inst.ro = new root.ResizeObserver(() => { inst.rectAlt = true; }); inst.ro.observe(inst); }
  }

  // ---- listeners (one set for the page): pointer, touch (pointer events), focus, typing clock, visibility, sleep ---------------------------------------------------------------------
  const Z = V.zeiger;
  root.addEventListener("pointermove", (e) => { Z.x = e.clientX; Z.y = e.clientY; Z.t = jetzt(); Z.art = e.pointerType; if (V.ruhe) regung(); V.aktiv = Z.t; anstossen(); }, { passive: true });
  root.addEventListener("pointerdown", (e) => { Z.x = e.clientX; Z.y = e.clientY; Z.t = jetzt(); Z.unten = true; Z.art = e.pointerType; regung(); anstossen(); }, { passive: true });
  const los = () => { Z.unten = false; Z.t = jetzt() + (Z.art === "touch" ? 600 : 0); anstossen(); };  // a finger leaves: the gaze stays a moment where it was touched
  root.addEventListener("pointerup", los, { passive: true }); root.addEventListener("pointercancel", los, { passive: true });
  root.addEventListener("keydown", regung, { passive: true });
  root.addEventListener("scroll", () => V.instanzen.forEach((i) => { i.rectAlt = true; }), { passive: true, capture: true });
  root.addEventListener("resize", () => V.instanzen.forEach((i) => { i.rectAlt = true; }), { passive: true });
  root.document.addEventListener("visibilitychange", () => { if (!root.document.hidden) { letzte = 0; V.instanzen.forEach((i) => { i.rectAlt = true; i.planeBlinzeln(); i.planeSakkade(); }); anstossen(); } });
  const bewegt = () => anstossen();
  if (reduce.addEventListener) reduce.addEventListener("change", bewegt); else if (reduce.addListener) reduce.addListener(bewegt);

  function ruheBeobachter() {
    clearInterval(V.ruheTimer);
    V.ruheTimer = setInterval(() => {
      if (V.beschaeftigt || root.document.hidden || V.ruhe || V.stimmung !== "bereit" || V.tippen.fokus) return;
      if (jetzt() - V.aktiv > SCHLAF_NACH_MS) { V.ruhe = true; anstossen(); }
    }, 15000);
  }
  ruheBeobachter();

  // ---- the page's API -----------------------------------------------------------------------------------------------------------------------------------------------------------------------
  const API = {
    states: Object.keys(ZUSTAND),
    label: (m) => LABEL[m] || LABEL.bereit,
    // the page reports what happens; erfolg and frage fall back to bereit by themselves
    mood(m) {
      if (!ZUSTAND[m] || m === "ruhe") m = "bereit";  // sleeping is the component's own decision, never a state the page can set
      clearTimeout(V.stimmungTimer); V.stimmung = m;
      if (BESCHAEFTIGT[m]) V.ruhe = false;
      if (m === "erfolg" || m === "frage") V.stimmungTimer = setTimeout(() => API.mood("bereit"), 2600);
      V.aktiv = jetzt(); anstossen();
    },
    busy(b) { V.beschaeftigt = !!b; if (b) { V.ruhe = false; V.aktiv = jetzt(); } anstossen(); },
    nicken() { V.instanzen.forEach((i) => { if (i.live && !still()) i.vlift = -115; }); V.aktiv = jetzt(); anstossen(); },
    // the typing clock of ONE input: focus, the time of every input event and the rate of the keys; the text itself is never read
    // for the check page (avatar-demo.html): reduced motion on/off, the frame count, forced sleep. Nothing here is used by a page.
    _pruefstand: { reduziert(an) { PS.still = an === null ? null : !!an; V.instanzen.forEach((i) => { i.planeBlinzeln(); i.planeSakkade(); }); anstossen(); }, frames: () => PS.frames, schleife: () => !!frame, erzwingeRuhe() { V.ruhe = true; anstossen(); }, ruhe: () => V.ruhe },
    watchInput(el) {
      el.addEventListener("focus", () => { V.tippen.el = el; V.tippen.fokus = true; V.ruhe = false; V.aktiv = jetzt(); anstossen(); }, { passive: true });
      el.addEventListener("blur", () => { V.tippen.fokus = false; anstossen(); }, { passive: true });
      el.addEventListener("input", () => {
        const t = jetzt(), d = t - V.tippen.zuletzt, T = V.tippen;
        T.rate = d < 2500 ? 0.7 * T.rate + 0.3 * (1000 / Math.max(d, 60)) : 1; T.zuletzt = t; V.aktiv = t;
        if (!still()) V.instanzen.forEach((i) => { if (i.live) i.vlift -= 11 + 8 * clamp((T.rate - 1.2) / 4, 0, 1); });
        anstossen();
      }, { passive: true });
    }
  };
  root.customElements.define("vyvy-avatar", VyvyAvatar);
  root.VyvyAvatar = API;
})(typeof self !== "undefined" ? self : this);
