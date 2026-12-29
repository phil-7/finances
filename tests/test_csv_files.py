import pytest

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
    return client.post("/api/csv", json={"csv": text})


def test_import_replaces_everything_and_reports_bad_lines(client, add):
    add("bills", name="Old")
    assert load(client, CSV).json() == {"imported": 5, "skipped_lines": [9]}
    fers, rent = client.get("/api/bills").json()
    assert fers["monthly_amount"] == pytest.approx(600)
    assert (rent["name"], rent["value"]) == ("Rent", 1200)
    settings = client.get("/api/settings").json()
    assert settings["filing_status"] == "Head of household"
    assert settings["avg_window"] == 3


def test_export_can_be_imported_again(client):
    load(client, CSV)
    before = client.get("/api/summary").json()
    exported = client.get("/api/csv")
    assert "attachment" in exported.headers["content-disposition"]
    assert load(client, exported.text).json() == {"imported": 5, "skipped_lines": []}
    assert client.get("/api/summary").json() == before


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
