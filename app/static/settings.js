const filingEl = document.getElementById("filing-status");
const exemptionsEl = document.getElementById("ohio-exemptions");
const fileEl = document.getElementById("csv-file");

attempt(async () => {
  const settings = await api("/settings");
  filingEl.value = settings.filing_status;
  exemptionsEl.value = settings.ohio_exemptions;
});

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

document.getElementById("import-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const file = fileEl.files[0];
  if (!confirm(`Replace everything in the app with "${file.name}"? This can't be undone.`)) return;
  attempt(async () => {
    const result = await api("/csv", { method: "POST", body: { csv: await file.text() } });
    const skipped = result.skipped_lines;
    showMessage(
      `Imported ${result.imported} entries.` +
        (skipped.length ? ` These lines couldn't be read and were left out: ${skipped.join(", ")}.` : ""),
      skipped.length ? "error" : "success"
    );
    fileEl.value = "";
    const settings = await api("/settings");
    filingEl.value = settings.filing_status;
    exemptionsEl.value = settings.ohio_exemptions;
  });
});
