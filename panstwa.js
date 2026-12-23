// Wspólne dla index.html i panstwo.html: dane państw z data/panstwa/*.json.
// Strona składa elementy przez createElement, a tekst wstawia jako węzły tekstowe
// (append/textContent), więc nic z plików JSON nie jest czytane jako HTML.

const PANSTWA = ["ligoria", "autaria", "brld"]; // kolejność od zachodu na wschód
const KOLORY = {L: "var(--li)", A: "var(--au)", B: "var(--br)"};
const SKROTY = {L: "Ligoria", A: "Autaria", B: "BRLD", X: "Wspólne"};

// el("p", {class: "x"}, "tekst", innyElement) – tworzy element; napisy trafiają do środka jako zwykły tekst.
function el(tag, atrybuty = {}, ...dzieci) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(atrybuty)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else e.setAttribute(k, v);
  }
  for (const d of dzieci.flat()) if (d != null && d !== false) e.append(d);
  return e;
}

function kolor(k) {
  return Object.hasOwn(KOLORY, k) ? KOLORY[k] : "var(--gold)";
}

function wczytajPanstwo(id) {
  if (!PANSTWA.includes(id)) return Promise.reject(new Error("Nieznane państwo"));
  return fetch(`data/panstwa/${id}.json`, {cache: "no-cache"}).then(r => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  });
}

// {"Stolica": "Bierno", "Motto": null} -> <dl> z parami; null = szare „brak danych”
function listaDanych(dane, klasa = "kv") {
  const dl = el("dl", {class: klasa});
  for (const [pole, wartosc] of Object.entries(dane || {})) {
    const brak = wartosc == null || wartosc === "";
    dl.append(el("dt", {}, pole), el("dd", {class: brak ? "na" : null}, brak ? "brak danych" : String(wartosc)));
  }
  return dl;
}

function kartaPanstwa(id, p) {
  const link = `panstwo.html?p=${id}`;
  const wiecej = `Więcej o ${p.miejscownik || p.nazwa}`;
  return el("article", {class: "state", id, style: `--c:${kolor(p.k)}`},
    el("header", {style: "background:var(--c)"},
      el("a", {href: link}, el("div", {}, el("h3", {}, p.nazwa), el("p", {}, p.pelna_nazwa)))),
    el("img", {class: "flag", src: `flagi/${id}.png`, alt: p.flaga_alt || `Flaga: ${p.nazwa}`}),
    listaDanych(p.dane),
    el("a", {class: "more", href: link}, wiecej, el("span", {"aria-hidden": "true"}, "→")));
}

// Część treści dochodzi po wczytaniu strony (karty, kronika), więc przeglądarka mogła
// przewinąć do #kotwicy, zanim ta była na swoim miejscu. Poprawiamy, dopóki ktoś sam nie przewija.
let przewijalRecznie = false;
for (const t of ["wheel", "touchmove", "keydown"]) {
  addEventListener(t, () => { przewijalRecznie = true; }, {once: true, passive: true});
}
function doKotwicy() {
  if (przewijalRecznie || location.hash.length < 2) return;
  let id;
  try { id = decodeURIComponent(location.hash.slice(1)); } catch { return; }
  const cel = document.getElementById(id);
  if (cel) cel.scrollIntoView({behavior: "instant"});
}
// Fonty z Google i obrazki też potrafią zmienić wysokość strony po pierwszym przewinięciu.
addEventListener("load", doKotwicy);
if (document.fonts) document.fonts.ready.then(doKotwicy);

// Okienko ze zdjęciem (<dialog id="lb">), wspólne dla galerii i zdjęć w komunikatach.
// zdjecia: [{src, pod, data}], gdzie pod i data to gotowe napisy.
let lbZdjecia = [], lbNr = 0;
function pokazZdjecie(nr, zdjecia = lbZdjecia) {
  const $ = id => document.getElementById(id);
  const ile = zdjecia.length;
  lbZdjecia = zdjecia;
  lbNr = (nr + ile) % ile;
  const z = zdjecia[lbNr];
  Object.assign($("lb-img"), {src: z.src, alt: z.pod || "Zdjęcie"});
  $("lb").classList.remove("cale");
  // Od razu widać pomniejszone zdjęcie, a pełna wersja podmienia je po wczytaniu.
  // Gdy jej nie ma (małe albo stare zdjęcie), zostaje pomniejszone.
  const pelne = new Image();
  pelne.onload = () => { if (lbZdjecia[lbNr] === z) $("lb-img").src = pelne.src; };
  pelne.src = z.src.replace(/obrazy\/(?=[^/]+$)/, "obrazy/pelne/");
  $("lb-pod").replaceChildren(z.pod, el("small", {}, ile > 1 ? `${z.data} · ${lbNr + 1} z ${ile}` : z.data));
  $("lb-prev").hidden = $("lb-next").hidden = ile < 2;
  if (!$("lb").open) $("lb").showModal();
}
if (document.getElementById("lb")) {
  const $ = id => document.getElementById(id);
  $("lb-prev").addEventListener("click", () => pokazZdjecie(lbNr - 1));
  $("lb-next").addEventListener("click", () => pokazZdjecie(lbNr + 1));
  $("lb-close").addEventListener("click", () => $("lb").close());
  // Klik w zdjęcie: rozmiar 1:1 z przewijaniem, od razu w klikniętym miejscu. Drugi klik wraca do dopasowanego.
  $("lb-img").addEventListener("click", e => {
    const lb = $("lb"), img = $("lb-img"), r = img.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    if (lb.classList.toggle("cale"))
      lb.scrollTo(x * img.offsetWidth - lb.clientWidth / 2, y * img.offsetHeight - lb.clientHeight / 2);
  });
  $("lb").addEventListener("click", e => { if (e.target === $("lb")) $("lb").close(); });
  $("lb").addEventListener("keydown", e => {
    if (e.key === "ArrowLeft") pokazZdjecie(lbNr - 1);
    if (e.key === "ArrowRight") pokazZdjecie(lbNr + 1);
  });
  // Zdjęcia w komunikatach to zwykłe linki do plików. Kliknięcie otwiera okienko,
  // a Ctrl/Shift + klik i środkowy przycisk nadal otwierają plik w nowej karcie.
  document.addEventListener("click", e => {
    const link = e.target.closest(".pics a");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const wpis = link.closest(".ev");
    const pod = wpis.querySelector("h4")?.textContent || "";
    const data = new Date(wpis.querySelector("time").dateTime)
      .toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric", timeZone: "UTC"});
    const linki = [...link.closest(".pics").querySelectorAll("a")];
    pokazZdjecie(linki.indexOf(link), linki.map(a => ({src: a.href, pod, data})));
  });
}
