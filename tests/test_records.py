import pytest


@pytest.mark.parametrize("page", ["", "incomes", "bills", "charges", "savings", "settings"])
def test_pages_load(client, page):
    assert client.get(f"/{page}").status_code == 200


@pytest.mark.parametrize("feature", ["incomes", "bills", "savings", "charges"])
def test_lifecycle(client, add, feature):
    name = "category" if feature == "charges" else "name"
    record = add(feature, **{name: "  First   one "})
    assert record[name] == "First one"
    url = f"/api/{feature}/{record['id']}"
    assert client.put(url, json={**record, name: "Renamed"}).json()[name] == "Renamed"
    assert [r[name] for r in client.get(f"/api/{feature}").json()] == ["Renamed"]
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    assert client.get(f"/api/{feature}").json() == []


BILL = {"name": "X", "kind": "deduction", "tax_type": "pre-tax", "mode": "fixed", "value": 10}


@pytest.mark.parametrize(
    "change",
    [
        {"name": "  "},
        {"value": 0},
        {"value": -5},
        {"kind": "bill"},  # a monthly bill can't be pre-tax
        {"mode": "percent"},  # a percentage of what?
        {"mode": "percent", "basis": "pre-tax", "value": 101},
        {"mode": "percent", "basis": "taxable"},  # circular
        {"mode": "percent", "basis": "after_federal_fica"},  # circular
        {"mode": "percent", "basis": "income", "basis_income_id": 99},
    ],
)
def test_invalid_bills_are_rejected(client, change):
    assert client.post("/api/bills", json={**BILL, **change}).status_code == 400
    assert client.get("/api/bills").json() == []


def test_percentage_follows_a_raise_and_survives_deleting_the_income(client, add):
    income = add("incomes", amount=78000)
    bill = add("bills", mode="percent", value=10, basis="income", basis_income_id=income["id"])
    assert bill["monthly_amount"] == pytest.approx(600)

    client.put(f"/api/incomes/{income['id']}", json={**income, "amount": 91000})
    assert client.get("/api/bills").json()[0]["monthly_amount"] == pytest.approx(700)
    assert client.get("/api/incomes").json()[0]["used_by"] == ["Rent"]

    client.delete(f"/api/incomes/{income['id']}")
    (bill,) = client.get("/api/bills").json()
    assert bill["monthly_amount"] == 0
    assert "removed income" in bill["details"]


@pytest.mark.parametrize(
    "change", [{"filing_status": "Nope"}, {"ohio_exemptions": 0}, {"avg_window": 13}]
)
def test_invalid_settings_are_rejected(client, change):
    before = client.get("/api/settings").json()
    assert client.put("/api/settings", json=change).status_code == 400
    assert client.get("/api/settings").json() == before
