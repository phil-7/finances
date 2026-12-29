import pytest

TEXAS = {"state": "TX", "place": "austin", "salary": 78000}


@pytest.fixture
def budget(add):
    """A small budget with something of every kind."""
    job = add("incomes", name="Job")
    add("bills", name="Rent", value=1000)
    add("bills", name="Dental", kind="deduction", tax_type="pre-tax", value=20)
    percent = {"mode": "percent", "basis": "income", "basis_income_id": job["id"]}
    add("savings", name="Roth TSP", period="per_paycheck", value=10, **percent)
    add("charges", category="Gas", amount=30)


@pytest.fixture
def compare(client):
    def _compare(**changes):
        response = client.post("/api/comparisons", json={**TEXAS, **changes})
        assert response.status_code == 201, response.text
        return response.json()

    return _compare


def test_same_place_and_salary_gives_the_same_budget(client, budget, compare):
    home = compare(state="OH", place="centerville-greene-montgomery-county")
    summary = client.get("/api/summary").json()
    today = client.get("/api/comparisons").json()["today"]
    for field in today:
        assert home[field] == pytest.approx(today[field]) if field != "title" else True
    assert today["left_over"] == pytest.approx(summary["monthly"]["left_over"])
    assert today["paycheck"] == pytest.approx(summary["biweekly"]["net_pay"])
    assert home["salary_to_match"] == 78000


def test_amounts_add_up(budget, compare):
    result = compare(state="NY", place="new-york-city", salary=120000)
    spent = ("federal_tax", "fica", "state_tax", "local_tax", "deductions", "bills", "savings")
    assert result["gross"] - sum(result[field] for field in spent) == pytest.approx(
        result["left_over"]
    )
    assert result["title"] == "New York City, NY"
    assert min(result["state_tax"], result["local_tax"]) > 0


def test_new_salary_and_costs(budget, compare):
    before = compare()
    assert before["state_tax"] == before["local_tax"] == 0
    after = compare(
        salary=130000,
        costs=[
            {"kind": "bill", "name": "Rent", "amount": 1800},
            {"kind": "bill", "name": "Dental", "amount": 0},
            {"kind": "moving", "name": "Gas", "amount": 50},
            {"kind": "new", "name": "Parking", "amount": 100},
        ],
    )
    assert after["gross"] == pytest.approx(10000)
    assert after["bills"] == pytest.approx(1800 + 50 + 100)
    assert after["deductions"] == 0
    assert after["savings"] == pytest.approx(1000)  # still 10% of the salary


def test_real_budget_is_never_changed(client, budget, compare):
    pages = ("summary", "settings", "incomes", "bills", "savings", "charges")
    before = [client.get(f"/api/{page}").json() for page in pages]
    created = compare(salary=50000, costs=[{"kind": "bill", "name": "Rent", "amount": 0}])
    client.put(f"/api/comparisons/{created['id']}", json={**TEXAS, "salary": 60000})
    client.get("/api/comparisons")
    assert [client.get(f"/api/{page}").json() for page in pages] == before


def test_salary_to_match_leaves_as_much_as_today(client, budget, compare):
    costs = [{"kind": "bill", "name": "Rent", "amount": 1800}]
    needed = compare(costs=costs)["salary_to_match"]
    today = client.get("/api/comparisons").json()["today"]["left_over"]
    assert compare(costs=costs, salary=needed)["left_over"] >= today
    assert compare(costs=costs, salary=needed - 200)["left_over"] < today


@pytest.mark.parametrize(
    "bad",
    [
        {"state": ""},
        {"place": ""},
        {"place": "yonkers"},
        {"place": "none"},  # needs a city name
        {"place": "custom", "city": " ", "local_rate": 1},
        {"place": "custom", "city": "Somewhere", "local_rate": 50},
        {"salary": 0},
        {"costs": [{"kind": "bill", "name": "Not mine", "amount": 5}]},
        {"costs": [{"kind": "bill", "name": "Rent", "amount": -1}]},
        {"costs": [{"kind": "new", "name": "Parking", "amount": 0}]},
        {"costs": [{"kind": "new", "name": "State tax", "amount": 5}]},
        {"costs": [{"kind": "new", "name": "Parking", "amount": 5}] * 2},
    ],
)
def test_bad_comparisons_are_refused(client, budget, bad):
    assert client.post("/api/comparisons", json={**TEXAS, **bad}).status_code == 400
    assert client.get("/api/comparisons").json()["comparisons"] == []


@pytest.mark.parametrize("missing", TEXAS)
def test_state_city_and_salary_are_required(client, missing):
    body = {key: value for key, value in TEXAS.items() if key != missing}
    assert client.post("/api/comparisons", json=body).status_code == 422


def test_unlisted_city(budget, compare):
    result = compare(state="PA", place="custom", city="Smallville", local_rate=2)
    assert result["title"] == "Smallville, PA"
    assert result["local_tax"] == pytest.approx(78000 * 0.02 / 13)


def test_edit_and_delete(client, budget, compare):
    created = compare(costs=[{"kind": "new", "name": "Parking", "amount": 100}])
    path = f"/api/comparisons/{created['id']}"
    changed = client.put(path, json={**TEXAS, "place": "houston", "costs": []}).json()
    assert (changed["title"], changed["costs"]) == ("Houston, TX", [])
    assert client.delete(path).status_code == 204
    assert client.get("/api/comparisons").json()["comparisons"] == []
    assert client.delete(path).status_code == 404


def test_costs_that_left_the_budget_are_ignored(client, budget, compare):
    compare(costs=[{"kind": "bill", "name": "Rent", "amount": 1800}])
    rent = next(b for b in client.get("/api/bills").json() if b["name"] == "Rent")
    client.delete(f"/api/bills/{rent['id']}")
    (result,) = client.get("/api/comparisons").json()["comparisons"]
    assert result["unused"] == ["Rent"]
    assert result["bills"] == pytest.approx(30)


def test_works_without_any_income(client, compare):
    assert compare()["gross"] == pytest.approx(6000)
    assert client.get("/api/comparisons").json()["job"] is None
