import pytest


def test_empty_summary(client):
    summary = client.get("/api/summary").json()
    assert summary["monthly"]["left_over"] == 0
    assert summary["categories"] == []


def test_salary_budget_uses_two_of_26_paychecks(client, add):
    add("incomes", amount=78000)
    summary = client.get("/api/summary").json()
    assert summary["monthly"]["gross"] == pytest.approx(6000)
    assert summary["biweekly"]["gross"] == pytest.approx(3000)
    # Federal 8,049.50, FICA 5,967, Ohio 1,701.50, Centerville 1,755
    annual_tax = 8049.5 + 5967 + 1701.5 + 1755
    assert summary["monthly"]["total_tax"] == pytest.approx(annual_tax / 13)
    assert summary["biweekly"]["total_tax"] == pytest.approx(annual_tax / 26)


def test_lines_and_allocation_add_up(client, add):
    income = add("incomes")
    add("bills", name="Dental", kind="deduction", tax_type="pre-tax", value=20)
    add("bills")
    add("savings", mode="percent", value=5, basis="income", basis_income_id=income["id"])
    add("charges")
    for view in ("monthly", "biweekly"):
        data = client.get("/api/summary").json()[view]
        items = [line["amount"] for line in data["lines"] if line["style"] != "total"]
        assert sum(items) == pytest.approx(data["left_over"])
        assert sum(row["amount"] for row in data["allocation"]) == pytest.approx(data["gross"])


def test_pre_tax_retirement_lowers_income_tax_but_not_fica(client, add):
    def tax_lines():
        lines = client.get("/api/summary").json()["monthly"]["lines"]
        return {line["label"]: -line["amount"] for line in lines}

    add("incomes")
    before = tax_lines()
    add("savings", name="401k", tax_type="pre-tax", value=500)
    after = tax_lines()
    assert after["Federal income tax"] < before["Federal income tax"]
    assert after["Medicare"] == pytest.approx(before["Medicare"])


def test_typed_in_tax_is_replaced_by_the_estimate_and_not_counted_twice(client, add):
    add("incomes")
    before = client.get("/api/summary").json()["monthly"]["left_over"]
    bill = add("bills", name="Federal Tax", kind="deduction", value=1)
    assert bill["monthly_amount"] == pytest.approx(8049.5 / 13)
    assert client.get("/api/summary").json()["monthly"]["left_over"] == pytest.approx(before)


def test_categories_average_recent_months_with_entries(client, add):
    for day, amount in (("2026-01-05", 900), ("2026-03-05", 40), ("2026-03-20", 60),
                        ("2026-05-01", 200)):  # fmt: skip
        add("charges", date=day, amount=amount)
    assert client.put("/api/settings", json={"avg_window": 2}).status_code == 200
    (gas,) = client.get("/api/summary").json()["categories"]
    assert gas["average"] == pytest.approx(150)
    assert (gas["months_used"], gas["months_total"]) == (2, 3)


def test_choosing_a_state_and_city_changes_the_taxes(client, add):
    add("incomes")

    def choose(**location):
        assert client.put("/api/settings", json=location).status_code == 200
        summary = client.get("/api/summary").json()
        return {line["label"]: line["amount"] * 13 for line in summary["monthly"]["lines"]}

    chosen = choose(state="NY", place="new-york-city")
    assert chosen["New York income tax"] < 0
    assert chosen["New York City local tax"] < 0
    # Changing only the state clears a city that belonged to the old one.
    assert choose(state="TX")["Texas income tax"] == 0
    assert client.get("/api/settings").json()["place"] == "none"
    custom = choose(state="PA", place="custom", local_rate=1.5)
    assert custom["Local income tax"] == pytest.approx(-78000 * 0.015)


@pytest.mark.parametrize(
    "bad", [{"state": "ZZ"}, {"state": "TX", "place": "yonkers"}, {"local_rate": 11}]
)
def test_bad_locations_are_refused(client, bad):
    before = client.get("/api/settings").json()
    assert client.put("/api/settings", json=bad).status_code == 400
    assert client.get("/api/settings").json() == before


def test_locations_are_listed(client):
    assert len(client.get("/api/locations").json()) == 51
    assert client.get("/api/locations/OH").json()[0]["rate"]
    assert client.get("/api/locations/ZZ").status_code == 404


def test_paycheck_shows_only_what_happens_every_paycheck(client, add):
    add("incomes")
    add("incomes", name="Gift", tax_type="post-tax", frequency="monthly", amount=130)
    add("bills", name="Rent")
    add("charges")
    add("bills", name="Life insurance", kind="deduction", value=20)
    add("savings", name="Roth TSP", period="per_paycheck", value=200)
    add("savings", name="Travel", period="per_paycheck", value=100)
    add("savings", name="Emergency fund", period="monthly", value=500)
    data = client.get("/api/summary").json()["biweekly"]
    lines = {line["label"]: line["amount"] for line in data["lines"]}

    assert {"Rent", "Emergency fund", "Moving bills (average)"}.isdisjoint(lines)
    # Payroll takes the first two out before the deposit; Travel is moved afterwards.
    deposit = lines["Paycheck deposit (take-home)"]
    assert deposit == pytest.approx(3000 - data["total_tax"] - 20 - 200)
    assert data["net_pay"] == deposit
    assert data["left_over"] == pytest.approx(deposit + 60 - 100)
    assert list(lines).index("Roth TSP") < list(lines).index("Paycheck deposit (take-home)")
    assert list(lines).index("Travel") > list(lines).index("Paycheck deposit (take-home)")
