import pytest

from app import csv_files

CSV = """section,name,type,mode,value,basis,date,id,frequency,period,kind
setting,filing_status,,,Head of household,,,,,,
setting,avg_window,,,3,,,,,,
bill,FERS,post-tax,percent,10,income:abc,2026-01-01,b1,,per_paycheck,deduction
income,Job,pre-tax,fixed,78000,,2026-01-01,abc,salary,,
bill,Rent,post-tax,fixed,"$1,200.00",,2026-01-01,b2,,monthly,bill
savings,HSA,pre-tax,fixed,50,,2026-01-01,s1,,per_paycheck,
average_bill,Gas,,fixed,30,,2026-02-03,a1,,monthly,
bill,Broken,post-tax,fixed,abc,,2026-01-01,b3,,monthly,bill
"""


def load(client, text):
    csv_files.CSV_DIR.mkdir(exist_ok=True)
    (csv_files.CSV_DIR / "test.csv").write_text(text, encoding="utf-8")
    return client.post("/api/csv/load", json={"name": "test.csv"})


def test_import_replaces_everything_and_reports_bad_lines(client, add):
    add("bills", name="Old")
    assert load(client, CSV).json() == {"imported": 5, "skipped_lines": [9]}
    fers, rent = client.get("/api/bills").json()
    assert fers["monthly_amount"] == pytest.approx(600)
    assert (rent["name"], rent["value"]) == ("Rent", 1200)
    settings = client.get("/api/settings").json()
    assert settings["filing_status"] == "Head of household"
    assert settings["avg_window"] == 3


def test_saved_file_can_be_opened_again(client):
    load(client, CSV)
    client.put("/api/settings", json={"state": "MI", "place": "detroit"})
    before = client.get("/api/summary").json()
    assert client.post("/api/csv", json={"name": "My budget"}).json()["name"] == "My budget.csv"
    assert "My budget.csv" in [f["name"] for f in client.get("/api/csv").json()]

    client.put("/api/settings", json={"state": "TX"})
    result = client.post("/api/csv/load", json={"name": "My budget.csv"}).json()
    assert result == {"imported": 5, "skipped_lines": []}
    assert client.get("/api/summary").json() == before


def test_file_without_a_location_keeps_the_current_one(client):
    client.put("/api/settings", json={"state": "MI", "place": "detroit"})
    load(client, CSV)
    assert client.get("/api/settings").json()["place"] == "detroit"


def test_saving_over_a_file_has_to_be_asked_for(client, add):
    assert client.post("/api/csv", json={"name": "a.csv"}).status_code == 201
    add("incomes")
    assert client.post("/api/csv", json={"name": "a"}).status_code == 400
    assert "Job" not in (csv_files.CSV_DIR / "a.csv").read_text()
    assert client.post("/api/csv", json={"name": "a", "overwrite": True}).status_code == 201
    assert "Job" in (csv_files.CSV_DIR / "a.csv").read_text()
    assert [path.name for path in csv_files.CSV_DIR.iterdir()] == ["a.csv"]


@pytest.mark.parametrize(
    "name", ["", ".csv", "../a", "a/b", "/etc/a", "..", "a\\b", "a\nb", "x" * 81]
)
def test_names_cannot_leave_the_folder(client, name):
    assert client.post("/api/csv", json={"name": name}).status_code == 400


def test_only_listed_files_can_be_opened(client):
    csv_files.CSV_DIR.mkdir()
    outside = csv_files.CSV_DIR.parent / "outside.csv"
    outside.write_text(CSV)
    (csv_files.CSV_DIR / "link.csv").symlink_to(outside)
    assert client.get("/api/csv").json() == []
    for name in ("link.csv", "../outside.csv", str(outside)):
        assert client.post("/api/csv/load", json={"name": name}).status_code == 404


@pytest.mark.parametrize("text", ["", "a,b\n1,2\n", CSV.splitlines()[0]])
def test_unusable_file_changes_nothing(client, add, text):
    add("bills")
    assert load(client, text).status_code == 400
    assert len(client.get("/api/bills").json()) == 1


def test_older_files_without_periods(client):
    """They held monthly amounts and didn't separate deductions from bills."""
    load(
        client,
        "section,name,type,mode,value,basis,date,id\n"
        "bill,Dental,pre-tax,fixed,40,,2025-01-01,x\n"
        "bill,Rent,post-tax,fixed,900,,2025-01-01,y\n",
    )
    dental, rent = client.get("/api/bills").json()
    assert (dental["kind"], dental["value"], dental["monthly_amount"]) == ("deduction", 20, 40)
    assert (rent["kind"], rent["monthly_amount"]) == ("bill", 900)
