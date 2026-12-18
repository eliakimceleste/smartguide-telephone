// SmartGuide : la vision dans la page de guidage.
// Caméra arrière → modèle de segmentation (ResNet-18 + U-Net, 8 bits) → règle du
// couloir de marche → alertes. La vision ne tourne que pendant un trajet ; ses
// alertes ne coupent jamais les indications de direction (c'est la page qui les dit).
"use strict";
const Vision = (() => {
  const NOMS = ["autre", "chaussée", "zone piétonne", "personne", "véhicule", "obstacle fixe"];
  const COULEURS = [[70, 70, 70], [220, 40, 40], [40, 200, 80], [255, 210, 0], [40, 120, 255], [190, 90, 255]];
  const MOYENNE = [0.485, 0.456, 0.406], ECART = [0.229, 0.224, 0.225];
  const ALERTES = { 3: "Personne devant.", 4: "Véhicule devant.", 5: "Obstacle devant.", chaussee: "Attention, chaussée." };
  const CONFIANCE_MIN = 0.6;    // en dessous, le modèle n'est pas sûr : on ne dit rien
  const PART_OBSTACLE = 0.33;   // part du couloir occupée pour signaler un obstacle
  const VU_DE_SUITE = 3;        // images consécutives avant de signaler
  const PART_CHAUSSEE = 0.5;
  const REPETE_APRES = { obstacle: 10000, chaussee: 10000 };   // ms avant de redire la même alerte

  let session = null, enMarche = false, video = null, options = {}, boucleEnCours = false;
  let vu = { cle: null, fois: 0 }, dernier = { cle: null, quand: 0 };
  const temps = [];

  async function telecharge(url, essais = 5) {
    for (let k = 1; ; k++) {
      try {
        const r = await fetch(url, { cache: "no-store" });
        if (!r.ok) throw new Error("HTTP " + r.status);
        return await r.arrayBuffer();
      } catch (e) {
        if (k >= essais) throw new Error(url.split("/").pop() + " : " + e.message);
        await new Promise(ok => setTimeout(ok, 1500 * k));
      }
    }
  }
  // Fichier publié en morceaux de 2 Mo (nom.json, nom.000…), gardé sur le téléphone.
  async function octets(nom, quoi) {
    let cache = null;
    try { cache = await caches.open("smartguide-modeles-v1"); } catch (e) {}
    const cle = new URL(nom, location.href).href;
    if (cache) { const r = await cache.match(cle); if (r) return await r.arrayBuffer(); }
    const info = JSON.parse(new TextDecoder().decode(await telecharge(nom + ".json")));
    const morceaux = [];
    for (let i = 0; i < info.parties; i++) {
      morceaux.push(await telecharge(`${nom}.${String(i).padStart(3, "0")}`));
      options.etat(`${quoi} : ${Math.round(100 * (i + 1) / info.parties)} %`);
    }
    const tout = new Uint8Array(info.taille);
    let pos = 0;
    for (const m of morceaux) { tout.set(new Uint8Array(m), pos); pos += m.byteLength; }
    if (cache) { try { await cache.put(cle, new Response(tout)); } catch (e) {} }
    return tout.buffer;
  }

  async function charge(base) {
    ort.env.wasm.numThreads = window.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 2) : 1;
    if (!ort.env.wasm.wasmBinary) ort.env.wasm.wasmBinary = await octets(base + "ort/ort-wasm-simd-threaded.wasm", "Moteur de vision");
    const modele = await octets(base + "modele_int8.onnx", "Modèle de vision");
    session = await ort.InferenceSession.create(modele, { executionProviders: ["wasm"], graphOptimizationLevel: "all" });
  }

  // Couloir de marche : le bas de l'image, au centre (là où l'on va mettre les pieds).
  function analyse(scores, h, w) {
    const n = h * w, compte = new Array(6).fill(0);
    const y0 = Math.floor(h * 0.66), x0 = Math.floor(w * 0.3), x1 = Math.floor(w * 0.7);
    let confiance = 0, total = 0;
    for (let y = y0; y < h; y++) for (let x = x0; x < x1; x++) {
      const i = y * w + x;
      let c = 0, max = scores[i];
      for (let k = 1; k < 6; k++) if (scores[k * n + i] > max) { max = scores[k * n + i]; c = k; }
      let somme = 0;
      for (let k = 0; k < 6; k++) somme += Math.exp(scores[k * n + i] - max);
      confiance += 1 / somme;   // probabilité de la classe choisie (softmax)
      compte[c]++; total++;
    }
    confiance /= total;
    const part = c => compte[c] / total;
    const obstacles = [3, 4, 5].filter(c => part(c) > PART_OBSTACLE).sort((a, b) => part(b) - part(a));
    if (confiance < CONFIANCE_MIN) return { texte: "Incertain", niveau: "", confiance };
    if (obstacles.length) return { texte: NOMS[obstacles[0]] + " devant", niveau: "danger", cle: obstacles[0], confiance };
    if (part(1) > PART_CHAUSSEE) return { texte: "Sur la chaussée", niveau: "danger", cle: "chaussee", confiance };
    if (part(2) > PART_CHAUSSEE) return { texte: "Zone piétonne", niveau: "ok", confiance };
    return { texte: "—", niveau: "", confiance };
  }

  // Une alerte n'est signalée que si elle est vue sur 3 images de suite, et pas
  // plus d'une fois toutes les 10 s si rien ne change.
  function decide(r) {
    if (!r.cle) { vu = { cle: null, fois: 0 }; return; }
    vu = vu.cle === r.cle ? { cle: r.cle, fois: vu.fois + 1 } : { cle: r.cle, fois: 1 };
    if (vu.fois < VU_DE_SUITE) return;
    const delai = r.cle === "chaussee" ? REPETE_APRES.chaussee : REPETE_APRES.obstacle;
    const now = performance.now();
    if (dernier.cle === r.cle && now - dernier.quand < delai) return;
    dernier = { cle: r.cle, quand: now };
    options.alerte(ALERTES[r.cle], r);
  }

  async function boucle() {
    if (boucleEnCours) return;
    boucleEnCours = true;
    const ci = options.canvasImage, cm = options.canvasMasque;
    while (enMarche) {
      const [h, w] = options.taille();
      if (ci.width !== w || ci.height !== h) { ci.width = cm.width = w; ci.height = cm.height = h; }
      const ctx = ci.getContext("2d", { willReadFrequently: true }), ctxm = cm.getContext("2d");
      ctx.drawImage(video, 0, 0, w, h);
      const px = ctx.getImageData(0, 0, w, h).data, n = h * w, entree = new Float32Array(3 * n);
      for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) entree[c * n + i] = (px[4 * i + c] / 255 - MOYENNE[c]) / ECART[c];
      const t0 = performance.now();
      const sortie = await session.run({ image: new ort.Tensor("float32", entree, [1, 3, h, w]) });
      temps.push(performance.now() - t0); if (temps.length > 20) temps.shift();
      const s = sortie.scores.data, calque = ctxm.createImageData(w, h);
      for (let i = 0; i < n; i++) {
        let c = 0, max = s[i];
        for (let k = 1; k < 6; k++) if (s[k * n + i] > max) { max = s[k * n + i]; c = k; }
        const col = COULEURS[c];
        calque.data[4 * i] = col[0]; calque.data[4 * i + 1] = col[1]; calque.data[4 * i + 2] = col[2];
        calque.data[4 * i + 3] = c === 0 ? 0 : 110;
      }
      ctxm.putImageData(calque, 0, 0);
      const r = analyse(s, h, w);
      const tri = [...temps].sort((a, b) => a - b), ms = tri[tri.length >> 1];
      options.resultat(r, ms);
      if (enMarche) decide(r);
      await new Promise(ok => setTimeout(ok, 0));
    }
    boucleEnCours = false;
  }

  return {
    // options : base, taille(), canvasImage, canvasMasque, etat(texte), resultat(r, ms), alerte(texte, r)
    // Charge le modèle et ouvre la caméra sans analyser : le départ sera immédiat.
    async prepare(o) {
      options = o;
      if (!session) { options.etat("Chargement de la vision…"); await charge(o.base); }
      if (!video) {
        const flux = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: 640, height: 480 }, audio: false });
        video = document.createElement("video"); video.playsInline = true; video.muted = true; video.srcObject = flux;
        await video.play();
      }
      options.etat(`Vision prête (${ort.env.wasm.numThreads} cœur${ort.env.wasm.numThreads > 1 ? "s" : ""}), en attente d'un trajet`);
    },
    async demarre(o) {
      await this.prepare(o);
      if (enMarche) return;
      enMarche = true; vu = { cle: null, fois: 0 };
      boucle();
    },
    pause() { enMarche = false; },
    arrete() {
      enMarche = false;
      if (video) { video.srcObject.getTracks().forEach(t => t.stop()); video = null; }
    },
    get active() { return enMarche; },
  };
})();
