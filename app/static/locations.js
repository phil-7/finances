// The state and city pickers, used by the Summary and Compare pages.
const SEARCH_FROM = 30; // Show the search box once a state has more places than this.

function option(value, text) {
  const node = el("option", { text });
  node.value = value;
  return node;
}

//   onChange    ({ state, place, local_rate }) => runs after each choice
//   placeholder text shown until a state and city are chosen (optional; without it, a new state
//               starts with no local income tax)
// Returns show(choice), to display a saved choice, and read(), for the current one.
function setUpLocation({ onChange, placeholder }) {
  const stateEl = document.getElementById("state");
  const placeEl = document.getElementById("place");
  const searchEl = document.getElementById("place-search");
  const rateEl = document.getElementById("local-rate");
  const unchosen = placeholder ? "" : "none";
  let places = [];
  let chosen = unchosen;

  function renderPlaces() {
    const words = searchEl.value.trim().toLowerCase();
    // The chosen city stays listed, so searching never changes the choice by itself.
    const shown = places.filter((p) => p.name.toLowerCase().includes(words) || p.id === chosen);
    placeEl.replaceChildren(
      ...(placeholder ? [option("", placeholder)] : []),
      ...(stateEl.value
        ? [
            option("none", placeholder ? "Not listed: no local income tax" : "No local income tax"),
            ...shown.map((p) => option(p.id, `${p.name}: ${p.rate}`)),
            option("custom", "Not listed: enter the rate"),
          ]
        : [])
    );
    placeEl.value = chosen;
    document.getElementById("local-rate-field").hidden = chosen !== "custom";
  }

  async function loadPlaces() {
    places = stateEl.value ? await api(`/locations/${stateEl.value}`) : [];
    searchEl.value = "";
    document.getElementById("place-search-field").hidden = places.length <= SEARCH_FROM;
  }

  const states = api("/locations").then((list) =>
    stateEl.replaceChildren(
      ...(placeholder ? [option("", "Choose a state")] : []),
      ...list.map((s) => option(s.code, s.name))
    )
  );

  function read() {
    return {
      state: stateEl.value,
      place: chosen,
      local_rate: chosen === "custom" ? readNumber(rateEl) : 0,
    };
  }

  async function show(choice) {
    await states;
    const newState = stateEl.value !== choice.state || !places.length;
    stateEl.value = choice.state;
    if (newState) await loadPlaces();
    chosen = choice.place;
    rateEl.value = choice.local_rate;
    renderPlaces();
  }

  stateEl.addEventListener("change", () =>
    attempt(async () => {
      chosen = unchosen;
      await loadPlaces();
      renderPlaces();
      await onChange(read());
    })
  );
  placeEl.addEventListener("change", () =>
    attempt(async () => {
      chosen = placeEl.value;
      if (!rateEl.value) rateEl.value = 0;
      renderPlaces();
      await onChange(read());
    })
  );
  searchEl.addEventListener("input", renderPlaces);
  rateEl.addEventListener("change", () => attempt(async () => onChange(read())));
  return { show, read };
}
