const filingEl = document.getElementById("filing-status");
const exemptionsEl = document.getElementById("ohio-exemptions");
const saveNameEl = document.getElementById("save-name");
const openNameEl = document.getElementById("open-name");
let fileNames = [];

async function loadSettings() {
  const settings = await api("/settings");
  filingEl.value = settings.filing_status;
  exemptionsEl.value = settings.ohio_exemptions;
}

async function loadFiles() {
  const files = await api("/csv");
  fileNames = files.map((file) => file.name);
  openNameEl.replaceChildren(
    ...files.map((file) => {
      const saved = new Date(file.modified).toLocaleDateString("en-US", { dateStyle: "medium" });
      const option = el("option", { text: `${file.name} (${saved})` });
      option.value = file.name;
      return option;
    })
  );
  if (!files.length) {
    const none = el("option", { text: "No files saved yet" });
    none.value = "";
    openNameEl.append(none);
  }
}

function suggestedName() {
  const now = new Date();
  const part = (number) => String(number).padStart(2, "0");
  return `finances_${now.getFullYear()}-${part(now.getMonth() + 1)}-${part(now.getDate())}`;
}

document.getElementById("settings-form").addEventListener("submit", (event) => {
  event.preventDefault();
  attempt(async () => {
    await api("/settings", {
      method: "PUT",
      body: { filing_status: filingEl.value, ohio_exemptions: Number(exemptionsEl.value) },
    });
    showMessage("Settings saved.");
  });
});

document.getElementById("save-form").addEventListener("submit", (event) => {
  event.preventDefault();
  attempt(async () => {
    await loadFiles();
    const name = `${saveNameEl.value.trim().replace(/\.csv$/i, "").trimEnd()}.csv`;
    const overwrite = fileNames.includes(name);
    if (overwrite && !confirm(`"${name}" is already on the Pi. Replace it?`)) return;
    const file = await api("/csv", { method: "POST", body: { name, overwrite } });
    await loadFiles();
    showMessage(`Saved ${file.name} on the Pi.`);
  });
});

document.getElementById("open-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const name = openNameEl.value;
  if (!confirm(`Replace everything in the app with "${name}"? This can't be undone.`)) return;
  attempt(async () => {
    const result = await api("/csv/load", { method: "POST", body: { name } });
    const skipped = result.skipped_lines;
    showMessage(
      `Opened ${name} with ${result.imported} entries.` +
        (skipped.length ? ` These lines couldn't be read and were left out: ${skipped.join(", ")}.` : ""),
      skipped.length ? "error" : "success"
    );
    await loadSettings();
  });
});

saveNameEl.value = suggestedName();
attempt(loadSettings);
attempt(loadFiles);
