const nameEl = document.getElementById("name");
const periodEl = document.getElementById("period");

function updateFields() {
  updateAmountFields(periodEl.value === "per_paycheck");
}

[periodEl, taxTypeEl, modeEl].forEach((field) => field.addEventListener("change", updateFields));

attempt(async () => {
  updateFields();
  await loadIncomeOptions();
  updateFields();
});

setupRecords({
  path: "/savings",
  read: () => ({ name: nameEl.value, period: periodEl.value, ...readAmountFields() }),
  fill: (saving) => {
    nameEl.value = saving.name;
    periodEl.value = saving.period;
    fillAmountFields(saving, saving.period === "per_paycheck");
  },
  describe: (saving) => ({
    name: saving.name,
    hint: [taxLabel(saving), saving.details].join(" · "),
    amount: saving.monthly_amount,
  }),
  total: monthlyTotal,
});
