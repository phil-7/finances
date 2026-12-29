// The form and list every entry page shares: add, edit, delete and show the saved records.
//   path     API path, such as "/bills"
//   read     () => the request body, from the form
//   fill     (record) => put a record into the form
//   describe (record) => { name, hint, amount }
//   total    (records) => text shown beside the list heading
//   warning  (record) => extra text for the delete confirmation (optional)
//   onLoad   (records) => runs after every load (optional)
function setupRecords({ path, read, fill, describe, total, warning, onLoad }) {
  const form = document.getElementById("record-form");
  const list = document.getElementById("record-list");
  const submit = document.getElementById("submit-btn");
  const cancel = document.getElementById("cancel-btn");
  const addLabel = submit.textContent;
  let editingId = null;
  let records = [];

  function render() {
    list.replaceChildren(
      ...(records.length
        ? records.map(renderRecord)
        : [el("p", { text: "Nothing here yet.", className: "empty-state" })])
    );
    document.getElementById("record-total").textContent = total(records);
  }

  function renderRecord(record) {
    const { name, hint, amount } = describe(record);
    const edit = el("button", { text: "Edit", className: "small-btn", onClick: () => startEdit(record) });
    const remove = el("button", {
      text: "Delete",
      className: "small-btn danger",
      onClick: () => deleteRecord(record, name),
    });
    edit.setAttribute("aria-label", `Edit ${name}`);
    remove.setAttribute("aria-label", `Delete ${name}`);
    return el("div", { className: record.id === editingId ? "entry editing" : "entry" }, [
      el("div", {}, [
        el("div", { text: name, className: "entry-name" }),
        el("p", { text: hint, className: "hint" }),
      ]),
      el("div", { text: money(amount), className: "entry-amount" }),
      el("div", { className: "entry-actions" }, [edit, remove]),
    ]);
  }

  function setEditing(id) {
    editingId = id;
    submit.textContent = id === null ? addLabel : "Save changes";
    cancel.hidden = id === null;
    render();
  }

  function startEdit(record) {
    fill(record);
    setEditing(record.id);
    form.scrollIntoView({ block: "center" });
    form.querySelector("input").focus({ preventScroll: true });
  }

  function clearText() {
    form.querySelectorAll('input[type="text"]').forEach((input) => (input.value = ""));
  }

  function deleteRecord(record, name) {
    const extra = warning?.(record);
    if (!confirm(`Delete "${name}"?${extra ? `\n\n${extra}` : ""}`)) return;
    attempt(async () => {
      await api(`${path}/${record.id}`, { method: "DELETE" });
      if (record.id === editingId) {
        clearText();
        setEditing(null);
      }
      showMessage(`Deleted "${name}".`);
      await load();
    });
  }

  async function load() {
    records = await api(path);
    render();
    await onLoad?.(records);
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(async () => {
      const body = read();
      submit.disabled = true;
      try {
        const saved = await api(editingId === null ? path : `${path}/${editingId}`, {
          method: editingId === null ? "POST" : "PUT",
          body,
        });
        clearText();
        setEditing(null);
        showMessage(`Saved "${describe(saved).name}".`);
      } finally {
        submit.disabled = false;
      }
      await load();
    });
  });

  cancel.addEventListener("click", () => {
    clearText();
    setEditing(null);
  });

  attempt(load);
}
