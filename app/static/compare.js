const formEl = document.getElementById("compare-form");
const cityEl = document.getElementById("city");
const salaryEl = document.getElementById("salary");
const costsEl = document.getElementById("current-costs");
const newCostsEl = document.getElementById("new-costs");
const submitEl = document.getElementById("compare-submit");
const cancelEl = document.getElementById("compare-cancel");
const EMPTY = { state: "", place: "", local_rate: 0, city: "", salary: "", costs: [] };

// [label, field, row style]. The taxes and spending are subtracted from gross pay.
const ROWS = [
  ["Salary (a year)", "salary", "main"],
  ["Paycheck deposit", "paycheck", "main"],
  ["Gross pay", "gross", "main"],
  ["Federal income tax", "federal_tax", "item"],
  ["Social Security + Medicare", "fica", "item"],
  ["State income tax", "state_tax", "item"],
  ["Local income tax", "local_tax", "item"],
  ["Deductions", "deductions", "item"],
  ["Bills", "bills", "item"],
  ["Savings", "savings", "item"],
  ["Left over each month", "left_over", "total"],
];
const COST_GROUPS = [
  ["bill", "Bills & deductions"],
  ["moving", "Moving bills (monthly average)"],
  ["saving", "Savings"],
];

let data = null;
let editingId = null;
let costInputs = []; // { kind, name, input } for each cost in today's budget

const picker = setUpLocation({ placeholder: "Choose a city", onChange: showCityField });

// A city that isn't listed needs a name, so the table can say which one it is.
function showCityField({ place }) {
  const needed = place === "none" || place === "custom";
  document.getElementById("city-field").hidden = !needed;
  cityEl.required = needed;
}

// --- results ---

const dollarFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

// Whole dollars, so two columns fit on a phone.
function dollars(amount) {
  return dollarFormat.format(amount);
}

function cell(tag, text, className = "") {
  const node = el(tag, { text, className });
  if (tag === "th") node.scope = "col";
  return node;
}

function difference(amount) {
  if (Math.abs(amount) < 0.5) return "Same";
  return `${amount > 0 ? "+" : "−"}${dollars(Math.abs(amount))}`;
}

function renderResults() {
  const { today, comparisons } = data;
  document.getElementById("results").hidden = !comparisons.length;
  const columns = [today, ...comparisons];
  const row = (label, cells, style) => {
    const name = el("th", { text: label });
    name.scope = "row";
    return el("tr", { className: style }, [name, ...cells]);
  };
  document.getElementById("compare-table").replaceChildren(
    el("thead", {}, [
      el("tr", {}, [
        cell("th", ""),
        cell("th", `Now: ${today.title}`),
        ...comparisons.map((c) => cell("th", c.title)),
      ]),
    ]),
    el("tbody", {}, [
      ...ROWS.map(([label, field, style]) =>
        row(
          label,
          columns.map((c) => cell("td", dollars(c[field]), c[field] < 0 ? "negative" : "")),
          style
        )
      ),
      row(
        "Compared with now",
        [
          cell("td", "–"),
          ...comparisons.map((c) => {
            const change = c.left_over - today.left_over;
            return cell("td", difference(change), change <= -0.5 ? "negative" : "");
          }),
        ],
        "main"
      ),
      row(
        "Salary to match today",
        [
          cell("td", "–"),
          ...comparisons.map((c) =>
            cell("td", c.salary_to_match === null ? "–" : dollars(c.salary_to_match))
          ),
        ],
        "main"
      ),
    ])
  );
  document.getElementById("compare-list").replaceChildren(...comparisons.map(renderComparison));
}

function describeCost(cost) {
  if (cost.kind === "new") return `new: ${cost.name} ${money(cost.amount)}`;
  if (cost.amount === 0) return `no ${cost.name}`;
  const unit = data.current_costs.find((c) => c.kind === cost.kind && c.name === cost.name)?.unit;
  return `${cost.name} ${money(cost.amount)}${unit ? ` ${unit}` : ""}`;
}

function renderComparison(comparison) {
  const { title, costs, unused, notes } = comparison;
  const hints = [costs.length ? costs.map(describeCost).join(" · ") : "Same costs as now", ...notes];
  if (unused.length) hints.push(`Ignored, no longer in your budget: ${unused.join(", ")}.`);
  const edit = el("button", {
    text: "Edit",
    className: "small-btn",
    onClick: () => attempt(() => startEdit(comparison)),
  });
  const remove = el("button", {
    text: "Delete",
    className: "small-btn danger",
    onClick: () => deleteComparison(comparison),
  });
  edit.setAttribute("aria-label", `Edit ${title}`);
  remove.setAttribute("aria-label", `Delete ${title}`);
  return el("div", { className: "entry" }, [
    el("div", {}, [
      el("div", { text: title, className: "entry-name" }),
      ...hints.map((text) => el("p", { text, className: "hint" })),
    ]),
    el("div", { text: money(comparison.salary), className: "entry-amount" }),
    el("div", { className: "entry-actions" }, [edit, remove]),
  ]);
}

// --- form ---

function amountInput(label) {
  const input = el("input");
  input.type = "text";
  input.inputMode = "decimal";
  input.autocomplete = "off";
  input.setAttribute("aria-label", label);
  return input;
}

function nowText({ details, amount }) {
  return details.includes("%") ? `Now ${details} (${money(amount)})` : `Now ${details}`;
}

function renderCosts(costs) {
  costInputs = [];
  costsEl.replaceChildren(
    ...COST_GROUPS.flatMap(([kind, label]) => {
      const group = data.current_costs.filter((c) => c.kind === kind);
      if (!group.length) return [];
      const rows = group.map((current) => {
        const input = amountInput(`${current.name} there, ${current.unit}`);
        input.placeholder = "Same";
        const changed = costs.find((c) => c.kind === kind && c.name === current.name);
        if (changed) input.value = changed.amount;
        costInputs.push({ kind, name: current.name, input });
        return el("div", { className: "cost-row" }, [
          el("div", {}, [
            el("div", { text: current.name, className: "entry-name" }),
            el("p", { text: nowText(current), className: "hint" }),
          ]),
          input,
        ]);
      });
      const section = el("details", {}, [el("summary", { text: label }), ...rows]);
      section.open = kind === "bill" || costs.some((c) => c.kind === kind);
      return [section];
    })
  );
  newCostsEl.replaceChildren();
  costs.filter((c) => c.kind === "new").forEach(addNewCost);
}

function addNewCost(cost = {}) {
  const name = el("input");
  name.type = "text";
  name.className = "new-cost-name";
  name.placeholder = "Description";
  name.maxLength = 60;
  name.value = cost.name ?? "";
  name.setAttribute("aria-label", "New cost description");
  const amount = amountInput("New cost, monthly amount");
  amount.placeholder = "Monthly $";
  amount.value = cost.amount ?? "";
  const row = el("div", { className: "cost-row new-cost" }, [
    name,
    amount,
    el("button", { text: "Remove", className: "small-btn danger", onClick: () => row.remove() }),
  ]);
  newCostsEl.append(row);
  return name;
}

function readCosts() {
  const changed = costInputs
    .filter(({ input }) => input.value.trim())
    .map(({ kind, name, input }) => ({ kind, name, amount: readNumber(input) }));
  const added = [...newCostsEl.children]
    .map((row) => row.querySelectorAll("input"))
    .filter(([name, amount]) => name.value.trim() || amount.value.trim())
    .map(([name, amount]) => ({ kind: "new", name: name.value, amount: readNumber(amount) }));
  return [...changed, ...added];
}

async function fillForm(comparison) {
  await picker.show(comparison);
  showCityField(comparison);
  cityEl.value = comparison.city ?? "";
  salaryEl.value = comparison.salary;
  renderCosts(comparison.costs);
  const editing = comparison.id !== undefined;
  editingId = editing ? comparison.id : null;
  document.getElementById("form-title").textContent = editing
    ? `Edit ${comparison.title}`
    : "Add a place";
  submitEl.textContent = editing ? "Save changes" : "Compare";
  cancelEl.hidden = !editing;
}

async function startEdit(comparison) {
  await fillForm(comparison);
  document.getElementById("form-title").scrollIntoView();
}

function deleteComparison({ id, title }) {
  if (!confirm(`Delete the comparison with ${title}?`)) return;
  attempt(async () => {
    await api(`/comparisons/${id}`, { method: "DELETE" });
    await load();
    if (id === editingId) await fillForm(EMPTY);
    showMessage(`Deleted ${title}.`);
  });
}

async function load() {
  data = await api("/comparisons");
  renderResults();
  document.getElementById("job-note").textContent = data.job
    ? `Replaces "${data.job}", which pays ${money(data.today.salary)} a year now.`
    : "";
}

formEl.addEventListener("submit", (event) => {
  event.preventDefault();
  attempt(async () => {
    const body = {
      ...picker.read(),
      city: cityEl.value,
      salary: readNumber(salaryEl),
      costs: readCosts(),
    };
    submitEl.disabled = true;
    try {
      const saved = await api(editingId === null ? "/comparisons" : `/comparisons/${editingId}`, {
        method: editingId === null ? "POST" : "PUT",
        body,
      });
      await load();
      await fillForm(EMPTY);
      showMessage(`Compared with ${saved.title}.`);
      document.getElementById("results").scrollIntoView();
    } finally {
      submitEl.disabled = false;
    }
  });
});

cancelEl.addEventListener("click", () => attempt(() => fillForm(EMPTY)));
document.getElementById("add-cost").addEventListener("click", () => addNewCost().focus());

attempt(async () => {
  await load();
  await fillForm(EMPTY);
});
