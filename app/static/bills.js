const nameEl = document.getElementById("name");
const kindEl = document.getElementById("kind");

function updateFields() {
  const deduction = kindEl.value === "deduction";
  // Only something taken out of a paycheck can come out before tax.
  taxTypeEl.querySelector('[value="pre-tax"]').disabled = !deduction;
  if (!deduction) taxTypeEl.value = "post-tax";
  updateAmountFields(deduction);
}

[kindEl, taxTypeEl, modeEl].forEach((field) => field.addEventListener("change", updateFields));

attempt(async () => {
  updateFields();
  await loadIncomeOptions();
  updateFields();
});

setupRecords({
  path: "/bills",
  read: () => ({ name: nameEl.value, kind: kindEl.value, ...readAmountFields() }),
  fill: (bill) => {
    nameEl.value = bill.name;
    kindEl.value = bill.kind;
    updateFields();
    fillAmountFields(bill, bill.kind === "deduction");
  },
  describe: (bill) => ({
    name: bill.name,
    hint: [bill.kind === "deduction" ? "Deduction" : "Bill", taxLabel(bill), bill.details].join(" · "),
    amount: bill.monthly_amount,
  }),
  total: monthlyTotal,
});
