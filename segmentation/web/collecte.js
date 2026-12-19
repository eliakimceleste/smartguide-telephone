// SmartGuide : collecte de photos de rue pour entraîner le modèle sur Cotonou.
// Une photo 640 × 480 toutes les 2 s pendant que la caméra de la page tourne,
// avec l'heure et la position GPS, gardée dans le téléphone (IndexedDB) puis
// téléchargée en un fichier zip (images/*.jpg + photos.csv).
"use strict";
(() => {
  const $ = id => document.getElementById(id);

  function basePhotos() {
    return new Promise((ok, ko) => {
      const r = indexedDB.open("smartguide-photos", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("photos", { autoIncrement: true });
      r.onsuccess = () => ok(r.result); r.onerror = () => ko(r.error);
    });
  }
  async function magasin(mode, fn) {
    const b = await basePhotos();
    return new Promise((ok, ko) => {
      const t = b.transaction("photos", mode), r = fn(t.objectStore("photos"));
      t.oncomplete = () => ok(r && r.result); t.onerror = () => ko(t.error);
    });
  }
  async function compte() {
    const n = await magasin("readonly", s => s.count());
    $("compte-photos").textContent = `${n} photo${n > 1 ? "s" : ""} sur le téléphone`;
    return n;
  }

  let minuteur = null, position = null;
  if ("geolocation" in navigator)
    navigator.geolocation.watchPosition(p => { position = p.coords; }, () => {}, { enableHighAccuracy: true });

  async function prendPhoto() {
    const v = $("video");
    if (!v.videoWidth) return;
    const c = document.createElement("canvas"); c.width = 640; c.height = 480;
    c.getContext("2d").drawImage(v, 0, 0, 640, 480);
    const blob = await new Promise(ok => c.toBlob(ok, "image/jpeg", 0.9));
    const p = position;
    await magasin("readwrite", s => s.add({ blob, quand: new Date().toISOString(),
      lat: p ? p.latitude : null, lon: p ? p.longitude : null, precision: p ? p.accuracy : null }));
    compte();
  }

  // Zip sans compression (les JPEG le sont déjà) : en-têtes locaux, CRC32, répertoire central.
  const TABLE = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  function crc32(o) { let c = 0xFFFFFFFF; for (let i = 0; i < o.length; i++) c = TABLE[(c ^ o[i]) & 0xFF] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; }
  function ecrit(vue, champs) { for (const [o, v, t] of champs) t === 4 ? vue.setUint32(o, v, true) : vue.setUint16(o, v, true); }
  function zip(fichiers) {
    const parties = [], central = []; let pos = 0;
    for (const f of fichiers) {
      const nom = new TextEncoder().encode(f.nom), c = crc32(f.octets), n = f.octets.length;
      const h = new DataView(new ArrayBuffer(30));
      ecrit(h, [[0, 0x04034b50, 4], [4, 20, 2], [8, 0, 2], [14, c, 4], [18, n, 4], [22, n, 4], [26, nom.length, 2]]);
      parties.push(new Uint8Array(h.buffer), nom, f.octets);
      const e = new DataView(new ArrayBuffer(46));
      ecrit(e, [[0, 0x02014b50, 4], [4, 20, 2], [6, 20, 2], [16, c, 4], [20, n, 4], [24, n, 4], [28, nom.length, 2], [42, pos, 4]]);
      central.push(new Uint8Array(e.buffer), nom);
      pos += 30 + nom.length + n;
    }
    const taille = central.reduce((a, b) => a + b.length, 0), fin = new DataView(new ArrayBuffer(22));
    ecrit(fin, [[0, 0x06054b50, 4], [8, fichiers.length, 2], [10, fichiers.length, 2], [12, taille, 4], [16, pos, 4]]);
    return new Blob([...parties, ...central, new Uint8Array(fin.buffer)], { type: "application/zip" });
  }

  // La collecte ouvre la caméra elle-même, sans le modèle (rien à charger, moins de
  // batterie). Si la caméra tourne déjà avec le modèle, elle l'utilise telle quelle.
  let cameraPropre = false, apercu = null;
  function montreApercu() {
    const v = $("video"), c = $("image"), m = $("masque");
    c.width = 320; c.height = 240;
    m.getContext("2d").clearRect(0, 0, m.width, m.height);
    apercu = setInterval(() => c.getContext("2d").drawImage(v, 0, 0, 320, 240), 250);
  }
  async function arreteCollecte() {
    clearInterval(minuteur); minuteur = null;
    clearInterval(apercu); apercu = null;
    if (cameraPropre) { $("video").srcObject.getTracks().forEach(t => t.stop()); $("video").srcObject = null; cameraPropre = false; }
    $("collecte").textContent = "Collecte : arrêtée";
  }
  $("collecte").onclick = async () => {
    if (minuteur) return arreteCollecte();
    const v = $("video");
    if (!v.srcObject) {
      try {
        v.srcObject = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: 640, height: 480 }, audio: false });
        await v.play();
        cameraPropre = true;
        montreApercu();
        try { if ("wakeLock" in navigator) await navigator.wakeLock.request("screen"); } catch (e) {}
      } catch (e) { $("chargement").textContent = "Caméra refusée ou absente : " + e.message; return; }
    }
    minuteur = setInterval(prendPhoto, 2000);
    $("collecte").textContent = "Collecte : en cours (appuyez pour arrêter)";
  };
  $("telecharger-photos").onclick = async () => {
    const b = await basePhotos();
    const photos = await new Promise(ok => { const r = b.transaction("photos").objectStore("photos").getAll(); r.onsuccess = () => ok(r.result); });
    if (!photos.length) { $("chargement").textContent = "Aucune photo à télécharger."; return; }
    const fichiers = [], lignes = ["fichier;heure_utc;latitude;longitude;precision_m"];
    for (const [i, p] of photos.entries()) {
      const nom = `cotonou_${p.quand.slice(0, 19).replace(/[-:]/g, "").replace("T", "_")}_${String(i).padStart(4, "0")}.jpg`;
      fichiers.push({ nom: "images/" + nom, octets: new Uint8Array(await p.blob.arrayBuffer()) });
      lignes.push([nom, p.quand, p.lat ?? "", p.lon ?? "", p.precision == null ? "" : Math.round(p.precision)].join(";"));
    }
    fichiers.push({ nom: "photos.csv", octets: new TextEncoder().encode(lignes.join("\n") + "\n") });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(zip(fichiers));
    a.download = `photos_cotonou_${new Date().toISOString().slice(0, 10)}.zip`;
    a.click();
  };
  $("effacer-photos").onclick = async () => {
    if (!confirm("Effacer toutes les photos de ce téléphone ? Téléchargez-les d'abord.")) return;
    await magasin("readwrite", s => s.clear());
    compte();
  };
  compte();
})();
