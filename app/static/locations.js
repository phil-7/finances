// The state and city pickers on the Summary page. A choice is saved as soon as it is made.
const SEARCH_FROM = 30; // Show the search box once a state has more places than this.
const stateEl = document.getElementById("state");
const placeEl = document.getElementById("place");
const searchEl = document.getElementById("place-search");
const rateEl = document.getElementById("local-rate");
let places = [];
let savedPlace = "none";

function option(value, text) {
  const node = el("option", { text });
  node.value = value;
  return node;
}

function renderPlaces() {
  const words = searchEl.value.trim().toLowerCase();
  // The saved city stays listed, so searching never changes the choice by itself.
  const shown = places.filter((p) => p.name.toLowerCase().includes(words) || p.id === savedPlace);
  placeEl.replaceChildren(
    option("none", "No local income tax"),
    ...shown.map((p) => option(p.id, `${p.name}: ${p.rate}`)),
    option("custom", "Not listed: enter the rate")
  );
  placeEl.value = savedPlace;
  document.getElementById("local-rate-field").hidden = savedPlace !== "custom";
}

async function loadPlaces(state) {
  places = await api(`/locations/${state}`);
  searchEl.value = "";
  document.getElementById("place-search-field").hidden = places.length <= SEARCH_FROM;
}

async function setUpLocation(onChange) {
  const [states, settings] = await Promise.all([api("/locations"), api("/settings")]);
  stateEl.replaceChildren(...states.map((s) => option(s.code, s.name)));

  function show(saved) {
    stateEl.value = saved.state;
    savedPlace = saved.place;
    rateEl.value = saved.local_rate;
    renderPlaces();
  }

  async function save(changes) {
    await attempt(async () => {
      const saved = await api("/settings", { method: "PUT", body: changes });
      if (changes.state) await loadPlaces(saved.state);
      show(saved);
      await onChange();
    });
  }

  await loadPlaces(settings.state);
  show(settings);
  stateEl.addEventListener("change", () => save({ state: stateEl.value }));
  placeEl.addEventListener("change", () => save({ place: placeEl.value }));
  searchEl.addEventListener("input", renderPlaces);
  rateEl.addEventListener("change", () =>
    attempt(async () => save({ local_rate: readNumber(rateEl) }))
  );
}
