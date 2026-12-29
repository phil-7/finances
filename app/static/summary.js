const MONTHS_SHOWN = 12;
const viewButtons = document.querySelectorAll("#view-toggle button");
const tooltipEl = document.getElementById("tooltip");
let summary = null;

function stat(label, amount, className = "") {
  return el("div", { className: `stat ${className}` }, [
    el("div", { text: label, className: "stat-label" }),
    el("div", { text: money(amount), className: "stat-value" }),
  ]);
}

function emptyState(text) {
  return el("p", { text, className: "empty-state" });
}

function renderLine({ label, amount, style }) {
  const name = el("th", { text: label });
  name.scope = "row";
  const negativeTotal = style === "total" && amount < 0;
  return el("tr", { className: style }, [
    name,
    el("td", { text: money(amount), className: negativeTotal ? "negative" : "" }),
  ]);
}

function renderBars(container, rows) {
  const largest = Math.max(...rows.map((r) => r.amount));
  container.replaceChildren(
    ...(rows.length
      ? rows.map((row) => {
          const bar = el("div", { className: "bar" });
          bar.style.width = `${(row.amount / largest) * 100}%`;
          return el("div", { className: "bar-row" }, [
            el("span", { text: row.label }),
            el("div", {}, [bar]),
            el("span", { text: money(row.amount), className: "bar-value" }),
            el("span", { text: `${Math.round(row.share * 100)}%`, className: "bar-share" }),
          ]);
        })
      : [emptyState("Nothing to show yet.")])
  );
}

function renderView(view) {
  viewButtons.forEach((button) => {
    const active = button.dataset.view === view;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active);
  });
  const data = summary[view];
  const over = data.left_over < 0;
  document.getElementById("stats").replaceChildren(
    stat("Gross income", data.gross),
    stat("Taxes", data.total_tax),
    stat("Take-home pay", data.net_pay),
    stat(over ? "Over budget by" : "Left over", Math.abs(data.left_over), over ? "over-budget" : "")
  );
  document.getElementById("lines").replaceChildren(...data.lines.map(renderLine));
  renderBars(document.getElementById("allocation"), data.allocation);
  renderBars(document.getElementById("items"), data.items);

  const monthly = view === "monthly";
  document.getElementById("items-title").textContent = monthly
    ? "Monthly bills by item"
    : "Paycheck deductions & savings";
  document.getElementById("history-section").hidden = !monthly;
  document.getElementById("view-note").textContent = monthly
    ? "Uses two paychecks a month. On a salary, the two extra checks a year are left out."
    : "One of 26 paychecks. Shows payroll deductions, then savings set to per paycheck. " +
      "Monthly bills and monthly savings are not in this view.";
}

// Every month from the first entry to the last, so a month without entries shows as a gap.
function monthRange(categories) {
  const used = categories.flatMap((c) => c.history.map((h) => h.month)).sort();
  const months = [];
  let [year, month] = used[0].split("-").map(Number);
  let current = used[0];
  while (current <= used.at(-1)) {
    months.push(current);
    month += 1;
    if (month > 12) [year, month] = [year + 1, 1];
    current = `${year}-${String(month).padStart(2, "0")}`;
  }
  return months;
}

function showTooltip(target, value, label) {
  tooltipEl.replaceChildren(el("strong", { text: value }), label);
  tooltipEl.hidden = false;
  const box = target.getBoundingClientRect();
  const left = box.left + box.width / 2 - tooltipEl.offsetWidth / 2;
  tooltipEl.style.left = `${Math.max(8, Math.min(left, innerWidth - tooltipEl.offsetWidth - 8))}px`;
  tooltipEl.style.top = `${Math.max(8, box.top - tooltipEl.offsetHeight - 6)}px`;
}

function hideTooltip() {
  tooltipEl.hidden = true;
}

function renderCategory(category, months, largest) {
  const amounts = new Map(category.history.map((h) => [h.month, h.amount]));
  const columns = months.map((month) => {
    const amount = amounts.get(month);
    const column = el("div", { className: "month" });
    if (amount === undefined) return column;
    const bar = el("div", { className: "month-bar" });
    bar.style.height = `${(amount / largest) * 100}%`;
    column.append(bar);
    column.tabIndex = 0;
    column.setAttribute("role", "img");
    column.setAttribute("aria-label", `${formatMonth(month)}: ${money(amount)}`);
    const show = () => showTooltip(column, money(amount), formatMonth(month));
    column.addEventListener("pointerenter", show);
    column.addEventListener("focus", show);
    column.addEventListener("pointerleave", hideTooltip);
    column.addEventListener("blur", hideTooltip);
    return column;
  });
  const average = el("div", { className: "average-line" });
  average.style.bottom = `${(category.average / largest) * 100}%`;
  return el("div", { className: "category-chart" }, [
    el("h3", { text: category.category }),
    el("p", { text: `Dashed line: ${money(category.average)} average`, className: "hint" }),
    el("div", { className: "plot" }, [...columns, average]),
    el(
      "div",
      { className: "month-labels" },
      months.map((month) => el("span", { text: formatMonth(month, { month: "short" }) }))
    ),
  ]);
}

function renderHistory(categories) {
  const charts = document.getElementById("history");
  const table = document.getElementById("history-table");
  if (!categories.length) {
    charts.replaceChildren(emptyState("No moving bills yet."));
    table.closest("details").hidden = true;
    return;
  }
  const months = monthRange(categories);
  const shown = months.slice(-MONTHS_SHOWN);
  // One scale for every chart, so their heights can be compared.
  const largest = Math.max(
    ...categories.flatMap((c) => [
      c.average,
      ...c.history.filter((h) => shown.includes(h.month)).map((h) => h.amount),
    ])
  );
  charts.replaceChildren(...categories.map((c) => renderCategory(c, shown, largest)));

  const header = (text) => {
    const cell = el("th", { text });
    cell.scope = "col";
    return cell;
  };
  table.replaceChildren(
    el("thead", {}, [
      el("tr", {}, [header("Month"), ...categories.map((c) => header(c.category))]),
    ]),
    el("tbody", {}, [
      ...months.map((month) =>
        el("tr", {}, [
          el("th", { text: formatMonth(month) }),
          ...categories.map((c) => {
            const entry = c.history.find((h) => h.month === month);
            return el("td", { text: entry ? money(entry.amount) : "–" });
          }),
        ])
      ),
      el("tr", { className: "total" }, [
        el("th", { text: "Average used" }),
        ...categories.map((c) => el("td", { text: money(c.average) })),
      ]),
    ])
  );
}

viewButtons.forEach((button) =>
  button.addEventListener("click", () => summary && renderView(button.dataset.view))
);

async function loadSummary() {
  summary = await api("/summary");
  document.getElementById("filing").textContent = summary.filing_status;
  document
    .getElementById("tax-notes")
    .replaceChildren(...summary.tax_notes.map((text) => el("p", { text, className: "hint" })));
  renderHistory(summary.categories);
  renderView(document.querySelector("#view-toggle .active").dataset.view);
}

attempt(loadSummary);

// A choice here is saved as soon as it is made.
const picker = setUpLocation({
  onChange: (choice) =>
    attempt(async () => {
      picker.show(await api("/settings", { method: "PUT", body: choice }));
      await loadSummary();
    }),
});
attempt(async () => picker.show(await api("/settings")));
