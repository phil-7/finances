const nameEl = document.getElementById("name");
const frequencyEl = document.getElementById("frequency");
const amountEl = document.getElementById("amount");
const taxTypeEl = document.getElementById("tax-type");

function updateLabel() {
  document.getElementById("amount-label").textContent =
    frequencyEl.value === "salary" ? "Annual salary ($)" : "Monthly amount ($)";
}

frequencyEl.addEventListener("change", updateLabel);
updateLabel();

setupRecords({
  path: "/incomes",
  read: () => ({
    name: nameEl.value,
    frequency: frequencyEl.value,
    tax_type: taxTypeEl.value,
    amount: readNumber(amountEl),
  }),
  fill: (income) => {
    nameEl.value = income.name;
    frequencyEl.value = income.frequency;
    taxTypeEl.value = income.tax_type;
    amountEl.value = income.amount;
    updateLabel();
  },
  describe: (income) => ({
    name: income.name,
    hint: [
      income.tax_type === "pre-tax" ? "Pre-tax" : "Post-tax",
      income.frequency === "salary" ? `${money(income.amount)} salary` : "monthly",
    ].join(" · "),
    amount: income.monthly_amount,
  }),
  total: (incomes) => `${money(incomes.reduce((sum, i) => sum + i.monthly_amount, 0))} a month`,
  warning: (income) =>
    income.used_by.length
      ? `These percentages are based on it and will drop to $0: ${income.used_by.join(", ")}.`
      : "",
});
