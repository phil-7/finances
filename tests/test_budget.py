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
    # Federal 8,330, FICA 5,967, Ohio 1,702.875, Centerville 1,755
    annual_tax = 8330 + 5967 + 1702.875 + 1755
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
    assert bill["monthly_amount"] == pytest.approx(8330 / 13)
    assert client.get("/api/summary").json()["monthly"]["left_over"] == pytest.approx(before)


def test_categories_average_recent_months_with_entries(client, add):
    for day, amount in (("2026-01-05", 900), ("2026-03-05", 40), ("2026-03-20", 60),
                        ("2026-05-01", 200)):  # fmt: skip
        add("charges", date=day, amount=amount)
    assert client.put("/api/settings", json={"avg_window": 2}).status_code == 200
    (gas,) = client.get("/api/summary").json()["categories"]
    assert gas["average"] == pytest.approx(150)
    assert (gas["months_used"], gas["months_total"]) == (2, 3)
