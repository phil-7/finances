// The amount fields bills and savings share: fixed dollars, or a percentage of some income.
const taxTypeEl = document.getElementById("tax-type");
const modeEl = document.getElementById("mode");
const valueEl = document.getElementById("value");
const basisEl = document.getElementById("basis");
let incomeOptions = [];

function updateAmountFields(perPaycheck) {
  const percent = modeEl.value === "percent";
  document.getElementById("basis-field").hidden = !percent;
  document.getElementById("value-label").textContent = percent
    ? "Percent (%)"
    : perPaycheck
      ? "Per-paycheck amount ($)"
      : "Monthly amount ($)";

  const options = [
    ["pre-tax", "All pre-tax income (gross pay)"],
    ["post-tax", "All post-tax income"],
  ];
  // Taxable wages already depend on pre-tax entries, so those can't be a percentage of them.
  if (taxTypeEl.value === "post-tax") {
    options.push(
      ["taxable", "Taxable wages (after deductions)"],
      ["after_federal_fica", "After federal + FICA (before state/local)"]
    );
  }
  options.push(...incomeOptions);
  const chosen = basisEl.value;
  basisEl.replaceChildren(
    ...options.map(([value, text]) => {
      const option = el("option", { text });
      option.value = value;
      return option;
    })
  );
  if (options.some(([value]) => value === chosen)) basisEl.value = chosen;
}

async function loadIncomeOptions() {
  const incomes = await api("/incomes");
  incomeOptions = incomes.map((i) => [`income:${i.id}`, `${i.name} (${i.tax_type})`]);
}

function readAmountFields() {
  const percent = modeEl.value === "percent";
  const [basis, incomeId] = basisEl.value.split(":");
  return {
    tax_type: taxTypeEl.value,
    mode: modeEl.value,
    value: readNumber(valueEl),
    basis: percent ? basis || null : null,
    basis_income_id: percent && incomeId ? Number(incomeId) : null,
  };
}

function fillAmountFields(record, perPaycheck) {
  taxTypeEl.value = record.tax_type;
  modeEl.value = record.mode;
  valueEl.value = record.value;
  updateAmountFields(perPaycheck);
  if (record.mode === "percent") {
    // Left blank if the income was deleted, so a new one has to be picked.
    basisEl.value = record.basis === "income" ? `income:${record.basis_income_id}` : record.basis;
  }
}

function taxLabel(record) {
  return record.tax_type === "pre-tax" ? "Pre-tax" : "Post-tax";
}

function monthlyTotal(records) {
  return `${money(records.reduce((sum, r) => sum + r.monthly_amount, 0))} a month`;
}
