const categoryEl = document.getElementById("category");
const amountEl = document.getElementById("amount");
const dateEl = document.getElementById("date");
const windowEl = document.getElementById("avg-window");
const averagesEl = document.getElementById("averages");

function today() {
  const now = new Date();
  const pad = (number) => String(number).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function formatDate(date) {
  const [year, month, day] = date.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

async function loadAverages() {
  const { categories } = await api("/summary");
  averagesEl.replaceChildren(
    ...(categories.length
      ? categories.map((c) =>
          el("div", { className: "entry" }, [
            el("div", {}, [
              el("div", { text: c.category, className: "entry-name" }),
              el("p", {
                text: `Average of ${c.months_used} of ${c.months_total} months with entries`,
                className: "hint",
              }),
            ]),
            el("div", { text: money(c.average), className: "entry-amount" }),
          ])
        )
      : [el("p", { text: "Nothing here yet.", className: "empty-state" })])
  );
  document.getElementById("averages-total").textContent =
    `${money(categories.reduce((sum, c) => sum + c.average, 0))} a month`;
  document.getElementById("categories").replaceChildren(
    ...categories.map((c) => {
      const option = el("option");
      option.value = c.category;
      return option;
    })
  );
}

windowEl.addEventListener("change", () =>
  attempt(async () => {
    await api("/settings", { method: "PUT", body: { avg_window: Number(windowEl.value) } });
    await loadAverages();
  })
);

attempt(async () => {
  windowEl.value = (await api("/settings")).avg_window;
});

dateEl.value = today();

setupRecords({
  path: "/charges",
  read: () => ({ category: categoryEl.value, amount: readNumber(amountEl), date: dateEl.value }),
  fill: (charge) => {
    categoryEl.value = charge.category;
    amountEl.value = charge.amount;
    dateEl.value = charge.date;
  },
  describe: (charge) => ({
    name: charge.category,
    hint: formatDate(charge.date),
    amount: charge.amount,
  }),
  total: (charges) => `${charges.length} ${charges.length === 1 ? "charge" : "charges"}`,
  onLoad: loadAverages,
});
