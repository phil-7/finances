# /// script
# requires-python = ">=3.9"
# dependencies = ["matplotlib"]
# ///
"""
Finance Tracker
---------------
Track incomes, bills/deductions, savings and "moving" (average) bills.

Run with uv:   uv run finance_tracker.py     (matplotlib is installed automatically)

Saving
  * Everything auto-saves to a CSV file in the same folder as this script.
  * On startup the most recently modified Finance Tracker CSV in that folder is
    loaded (other CSVs in the folder are ignored). If there isn't one, you start
    blank and finance_data.csv is created when you add your first entry.
  * "Save As..." writes a new CSV (handy for monthly snapshots); "Open..." loads
    another one.

All amounts are treated as MONTHLY figures.
"""

import copy
import csv
import os
import uuid
from datetime import date
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

FOLDER = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILENAME = "finance_data.csv"

CSV_FIELDS = ["section", "name", "type", "mode", "value", "basis", "date", "id"]
SECTION_KEYS = ("incomes", "bills", "savings", "average_bills")
CSV_SECTION_TO_KEY = {
    "income": "incomes", "bill": "bills", "savings": "savings", "average_bill": "average_bills",
}
TAX_TYPES = ["pre-tax", "post-tax"]
MODE_FIXED = "Fixed amount"
MODE_PERCENT = "Percentage of income"

# Tax treatment of a bill / deduction / saving. Stored in the CSV as "pre-tax" / "post-tax".
#   pre-tax  = NON-TAXABLE: comes out of gross pay BEFORE tax, so it lowers taxable wages
#   post-tax = comes out of take-home pay AFTER tax is calculated
TYPE_LABELS = {"pre-tax": "Non-taxable (pre-tax)", "post-tax": "Post-tax"}
LABEL_TO_TYPE = {v: k for k, v in TYPE_LABELS.items()}
TYPE_SHORT = {"pre-tax": "Non-taxable", "post-tax": "Post-tax"}

# What a percentage can be based on
BASIS_GROSS = "All pre-tax income (gross pay)"
BASIS_POST = "All post-tax income"
BASIS_TAXABLE = "Taxable wages (after deductions)"


def money(x):
    return f"-${abs(x):,.2f}" if x < 0 else f"${x:,.2f}"


def new_id():
    return uuid.uuid4().hex[:8]


def blank_data():
    return {
        "settings": {"tax_rate": 20.0, "avg_window": 6},
        "incomes": [], "bills": [], "savings": [], "average_bills": [],
    }


# --------------------------------------------------------------------------
# CSV reading
# --------------------------------------------------------------------------
def _parse_row(data, row):
    def g(key):
        return (row.get(key) or "").strip()

    if not any(g(k) for k in CSV_FIELDS):
        return  # completely blank line

    section = g("section").lower()
    if section == "setting":
        key = g("name")
        if key == "tax_rate":
            rate = float(g("value"))
            if not 0 <= rate <= 100:
                raise ValueError("bad tax rate")
            data["settings"]["tax_rate"] = rate
        elif key == "avg_window":
            data["settings"]["avg_window"] = max(1, int(float(g("value"))))
        return

    if section not in CSV_SECTION_TO_KEY:
        raise ValueError("unknown section")
    name = g("name")
    if not name:
        raise ValueError("missing name")
    value = float(g("value").replace("$", "").replace(",", ""))
    if value <= 0:
        raise ValueError("value must be positive")

    when = g("date")
    try:
        date.fromisoformat(when)
    except ValueError:
        when = date.today().isoformat()
    rid = g("id") or new_id()

    if section == "average_bill":
        rec = {"id": rid, "category": name, "amount": value, "date": when}
    else:
        kind = g("type").lower()
        if kind not in TAX_TYPES:
            raise ValueError("type must be pre-tax or post-tax")
        if section == "income":
            rec = {"id": rid, "source": name, "type": kind, "amount": value, "date": when}
        else:
            mode = g("mode").lower() or "fixed"
            rec = {"id": rid, "description": name, "type": kind, "mode": mode, "date": when}
            if mode == "percent":
                if value > 100:
                    raise ValueError("percent over 100")
                rec["percent"] = value
                rec["basis"] = g("basis") or "pre-tax"
                if rec["basis"] == "taxable" and kind == "pre-tax":
                    raise ValueError("non-taxable item can't be based on taxable wages")
            elif mode == "fixed":
                rec["amount"] = value
            else:
                raise ValueError("unknown mode")
    data[CSV_SECTION_TO_KEY[section]].append(rec)


def parse_csv(path):
    """Read a Finance Tracker CSV. Raises ValueError if it isn't one.
    Returns (data, number_of_unreadable_rows_skipped)."""
    data = blank_data()
    skipped = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not set(CSV_FIELDS) <= set(reader.fieldnames):
            raise ValueError("Not a Finance Tracker file")
        for row in reader:
            try:
                _parse_row(data, row)
            except (ValueError, KeyError, TypeError):
                skipped += 1
    seen = set()
    for key in SECTION_KEYS:  # make sure every id is unique
        for rec in data[key]:
            while rec["id"] in seen:
                rec["id"] = new_id()
            seen.add(rec["id"])
    return data, skipped


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


# --------------------------------------------------------------------------
# Data layer: loading, saving, calculations
# --------------------------------------------------------------------------
class Store:
    def __init__(self, folder):
        self.folder = folder
        self.path = None          # CSV currently in use (None = nothing saved yet)
        self.skipped = 0          # rows that couldn't be read on load
        self.on_error = None      # callback(exc) used when saving fails
        self.data = blank_data()
        self._load_most_recent()

    # ---- files --------------------------------------------------------------
    def _load_most_recent(self):
        try:
            names = [n for n in os.listdir(self.folder) if n.lower().endswith(".csv")]
        except OSError:
            return
        paths = sorted((os.path.join(self.folder, n) for n in names), key=_mtime, reverse=True)
        for p in paths:
            try:
                self.open(p)
                return
            except (OSError, ValueError, csv.Error):
                continue  # not one of ours - try the next most recent

    def open(self, path):
        data, skipped = parse_csv(path)
        self.data, self.skipped, self.path = data, skipped, path

    def _new_path(self):
        stem, ext = os.path.splitext(DEFAULT_FILENAME)
        path, n = os.path.join(self.folder, DEFAULT_FILENAME), 1
        while os.path.exists(path):  # never overwrite an unrelated file
            n += 1
            path = os.path.join(self.folder, f"{stem}_{n}{ext}")
        return path

    def _rows(self):
        d, s = self.data, self.data["settings"]
        yield ["setting", "tax_rate", "", "", s["tax_rate"], "", "", ""]
        yield ["setting", "avg_window", "", "", s["avg_window"], "", "", ""]
        for r in d["incomes"]:
            yield ["income", r["source"], r["type"], "fixed", r["amount"], "", r["date"], r["id"]]
        for section, label in (("bills", "bill"), ("savings", "savings")):
            for r in d[section]:
                if r.get("mode", "fixed") == "percent":
                    yield [label, r["description"], r["type"], "percent", r["percent"],
                           r["basis"], r["date"], r["id"]]
                else:
                    yield [label, r["description"], r["type"], "fixed", r["amount"],
                           "", r["date"], r["id"]]
        for r in d["average_bills"]:
            yield ["average_bill", r["category"], "", "fixed", r["amount"], "", r["date"], r["id"]]

    def save(self):
        if self.path is None:
            self.path = self._new_path()
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(CSV_FIELDS)
                writer.writerows(self._rows())
            os.replace(tmp, self.path)  # atomic: never leaves a half-written file
        except OSError as exc:
            if self.on_error:
                self.on_error(exc)
            else:
                raise

    def save_as(self, path):
        self.path = path
        self.save()

    # ---- editing ------------------------------------------------------------
    def add(self, section, record):
        record["id"] = new_id()
        record.setdefault("date", date.today().isoformat())
        self.data[section].append(record)
        self.save()

    def update(self, section, rid, record):
        for i, old in enumerate(self.data[section]):
            if old["id"] == rid:
                new = dict(record)
                new["id"] = rid
                new.setdefault("date", old.get("date", date.today().isoformat()))
                self.data[section][i] = new
                break
        self.save()

    def delete(self, section, ids):
        ids = set(ids)
        self.data[section] = [r for r in self.data[section] if r["id"] not in ids]
        self.save()

    def delete_category(self, category):
        self.data["average_bills"] = [
            r for r in self.data["average_bills"] if r["category"] != category]
        self.save()

    def set_settings(self, tax_rate=None, avg_window=None):
        if tax_rate is not None:
            self.data["settings"]["tax_rate"] = tax_rate
        if avg_window is not None:
            self.data["settings"]["avg_window"] = avg_window
        self.save()

    # ---- percentage-based amounts ----------------------------------------------
    def income_base(self, basis):
        """Current total of the income a percentage is based on."""
        incomes = self.data["incomes"]
        if basis == "taxable":
            return self.taxable_wages()
        if basis in TAX_TYPES:
            return sum(i["amount"] for i in incomes if i["type"] == basis)
        if basis.startswith("income:"):
            rid = basis.split(":", 1)[1]
            for i in incomes:
                if i["id"] == rid:
                    return i["amount"]
        return 0.0

    def basis_text(self, basis):
        if basis == "pre-tax":
            return "all pre-tax income"
        if basis == "post-tax":
            return "all post-tax income"
        if basis == "taxable":
            return "taxable wages"
        if basis.startswith("income:"):
            rid = basis.split(":", 1)[1]
            for i in self.data["incomes"]:
                if i["id"] == rid:
                    return i["source"]
            return "(removed income)"
        return basis

    def amount_of(self, rec):
        """Dollar amount of a record. Percentage items are recalculated from the
        CURRENT income every time, so they follow raises/changes automatically."""
        if rec.get("mode", "fixed") == "percent":
            basis = rec.get("basis", "pre-tax")
            if basis == "taxable" and rec.get("type") == "pre-tax":
                return 0.0  # would be circular (taxable wages depend on this item)
            return self.income_base(basis) * rec.get("percent", 0) / 100.0
        return rec.get("amount", 0.0)

    def taxable_wages(self):
        """Gross pay minus everything non-taxable (pre-tax bills, deductions and savings).
        This is the amount the estimated tax rate is applied to."""
        d = self.data
        gross = sum(i["amount"] for i in d["incomes"] if i["type"] == "pre-tax")
        non_taxable = sum(self.amount_of(r) for sec in ("bills", "savings")
                          for r in d[sec] if r.get("type") == "pre-tax")
        return max(gross - non_taxable, 0.0)

    def dependents_of_income(self, income_ids):
        wanted = {f"income:{i}" for i in income_ids}
        return [r["description"] for sec in ("bills", "savings") for r in self.data[sec]
                if r.get("mode") == "percent" and r.get("basis") in wanted]

    # ---- moving / average bills -------------------------------------------
    def category_stats(self):
        """For each average-bill category, average the most recent N readings."""
        n = max(1, int(self.data["settings"]["avg_window"]))
        groups = {}
        for e in self.data["average_bills"]:
            groups.setdefault(e["category"], []).append(e)
        stats = {}
        for cat, entries in groups.items():
            entries = sorted(entries, key=lambda e: e["date"])  # stable sort
            recent = entries[-n:]
            stats[cat] = {
                "avg": sum(e["amount"] for e in recent) / len(recent),
                "used": len(recent),
                "total": len(entries),
                "last": entries[-1]["amount"],
                "entries": entries,
            }
        return stats

    # ---- the big calculation ----------------------------------------------
    def summary(self):
        d = self.data
        rate = d["settings"]["tax_rate"] / 100.0

        def total(section, kind):
            return sum(self.amount_of(r) for r in d[section] if r.get("type") == kind)

        pre_inc, post_inc = total("incomes", "pre-tax"), total("incomes", "post-tax")
        pre_sav, post_sav = total("savings", "pre-tax"), total("savings", "post-tax")
        pre_bills, post_bills = total("bills", "pre-tax"), total("bills", "post-tax")
        avg_bills = sum(s["avg"] for s in self.category_stats().values())

        taxable = self.taxable_wages()
        tax = taxable * rate
        net_pay = taxable - tax + post_inc
        left_over = net_pay - post_bills - avg_bills - post_sav

        return {
            "pre_inc": pre_inc, "post_inc": post_inc, "gross": pre_inc + post_inc,
            "pre_sav": pre_sav, "post_sav": post_sav,
            "pre_bills": pre_bills, "post_bills": post_bills, "avg_bills": avg_bills,
            "taxable": taxable, "tax": tax, "rate": rate * 100,
            "net_pay": net_pay, "left_over": left_over,
        }


# --------------------------------------------------------------------------
# Reusable tab: a form on top, a table of saved records below
# --------------------------------------------------------------------------
class RecordTab(ttk.Frame):
    def __init__(self, parent, app, section, fields, columns, row_fn, total_fn,
                 hint="", delete_warning=None):
        super().__init__(parent, padding=6)
        self.app, self.section, self.fields = app, section, fields
        self.row_fn, self.total_fn = row_fn, total_fn
        self.delete_warning = delete_warning
        self.widgets, self.label_widgets = {}, {}
        self.editing_id = None

        self.form = ttk.LabelFrame(self, text="Add new", padding=8)
        self.form.pack(fill="x")
        row = 0
        if hint:
            ttk.Label(self.form, text=hint, foreground="#666", wraplength=380,
                      justify="left").grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 6))
            row += 1
        for f in fields:
            lbl = ttk.Label(self.form, text=f["label"])
            lbl.grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
            w = self._make_widget(f)
            w.grid(row=row, column=1, sticky="w", pady=2)
            w.bind("<Return>", lambda _e: self.submit())
            self.label_widgets[f["key"]] = lbl
            self.widgets[f["key"]] = w
            row += 1

        btns = ttk.Frame(self.form)
        btns.grid(row=row, column=0, columnspan=2, pady=(8, 0))
        self.add_btn = ttk.Button(btns, text="Add", command=self.submit)
        self.add_btn.pack(side="left")
        self.cancel_btn = ttk.Button(btns, text="Cancel edit", command=self.end_edit)

        # Table of saved records
        self.list_frame = ttk.Frame(self)
        self.list_frame.pack(fill="both", expand=True, pady=(10, 0))
        names = [c[0] for c in columns]
        self.tree = ttk.Treeview(self.list_frame, columns=names, show="headings",
                                 selectmode="extended", height=8)
        for name, width, anchor in columns:
            self.tree.heading(name, text=name)
            self.tree.column(name, width=width, anchor=anchor)
        sb = ttk.Scrollbar(self.list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Delete>", lambda _e: self.delete_selected())
        self.tree.bind("<Double-1>", self._on_double_click)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(6, 0))
        ttk.Button(bottom, text="Edit selected", command=self.start_edit).pack(side="left")
        ttk.Button(bottom, text="Delete selected", command=self.delete_selected).pack(side="left", padx=6)
        self.total_label = ttk.Label(bottom, font=("TkDefaultFont", 10, "bold"))
        self.total_label.pack(side="right")

    # ---- building the form ------------------------------------------------
    def _make_widget(self, f):
        kind = f["kind"]
        if kind == "choice":
            w = ttk.Combobox(self.form, values=f["values"], state="readonly", width=f.get("width", 26))
            w.set(f["values"][0])
        elif kind == "combo":
            w = ttk.Combobox(self.form, values=[], width=26)
        else:
            w = ttk.Entry(self.form, width=28)
            if kind == "date":
                w.insert(0, date.today().isoformat())
        return w

    def _set_entry(self, key, text):
        w = self.widgets[key]
        w.delete(0, "end")
        w.insert(0, text)

    def _error(self, key, msg):
        label = self.label_widgets[key].cget("text").rstrip(":")
        messagebox.showerror("Check your entry", f"{label}: {msg}")
        self.widgets[key].focus_set()
        return None

    # ---- form <-> record ----------------------------------------------------
    def collect(self):
        """Validate the form and return a record dict, or None if invalid."""
        rec = {}
        for f in self.fields:
            key, kind = f["key"], f["kind"]
            raw = self.widgets[key].get().strip()
            if kind == "money":
                try:
                    val = float(raw.replace("$", "").replace(",", ""))
                except ValueError:
                    return self._error(key, "Please enter a valid number.")
                if val <= 0:
                    return self._error(key, "Amount must be greater than zero.")
            elif kind == "date":
                try:
                    date.fromisoformat(raw)
                except ValueError:
                    return self._error(key, "Use the date format YYYY-MM-DD.")
                val = raw
            else:
                if f.get("required") and not raw:
                    return self._error(key, "This field is required.")
                val = raw
            rec[key] = val
        return rec

    def fill_form(self, rec):
        for f in self.fields:
            key, kind = f["key"], f["kind"]
            val = rec.get(key, "")
            if kind in ("choice", "combo"):
                self.widgets[key].set(val)
            elif kind == "money":
                self._set_entry(key, f"{val:.2f}")
            else:
                self._set_entry(key, str(val))

    def reset_form(self, full=False):
        for f in self.fields:
            w, kind = self.widgets[f["key"]], f["kind"]
            if kind == "date":
                self._set_entry(f["key"], date.today().isoformat())
            elif kind in ("money", "text"):
                w.delete(0, "end")
            elif kind == "combo" and (full or not f.get("keep")):
                w.set("")

    def focus_first(self):
        for f in self.fields:
            if f["kind"] == "money":
                self.widgets[f["key"]].focus_set()
                return

    # ---- add / edit / delete --------------------------------------------------
    def submit(self):
        rec = self.collect()
        if rec is None:
            return
        if self.editing_id:
            self.app.store.update(self.section, self.editing_id, rec)
            self.end_edit()
        else:
            self.app.store.add(self.section, rec)
            self.reset_form()
        self.app.refresh_all()
        self.focus_first()

    def start_edit(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            messagebox.showinfo("Edit", "Select exactly one row to edit.")
            return
        rec = next((r for r in self.app.store.data[self.section] if r["id"] == sel[0]), None)
        if rec is None:
            return
        self.editing_id = rec["id"]
        self.fill_form(rec)
        self.form.config(text="Editing entry")
        self.add_btn.config(text="Save changes")
        self.cancel_btn.pack(side="left", padx=6)

    def end_edit(self):
        was_editing = self.editing_id is not None
        self.editing_id = None
        self.form.config(text="Add new")
        self.add_btn.config(text="Add")
        self.cancel_btn.pack_forget()
        self.reset_form(full=was_editing)

    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            self.start_edit()

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Delete", "Select one or more rows first.")
            return
        msg = f"Delete {len(sel)} selected item(s)?"
        if self.delete_warning:
            extra = self.delete_warning(sel)
            if extra:
                msg += "\n\n" + extra
        if messagebox.askyesno("Delete", msg):
            self.app.store.delete(self.section, sel)
            self.app.refresh_all()

    def refresh(self):
        store = self.app.store
        if self.editing_id and not any(r["id"] == self.editing_id for r in store.data[self.section]):
            self.end_edit()  # the entry being edited was deleted / file changed
        self.tree.delete(*self.tree.get_children())
        for rec in store.data[self.section]:
            self.tree.insert("", "end", iid=rec["id"], values=self.row_fn(rec))
        self.total_label.config(text=self.total_fn(store))


class AmountModeTab(RecordTab):
    """Bills/deductions and savings. Each entry has:
      * a tax treatment - non-taxable (comes out of gross pay, lowers taxable wages) or post-tax
      * an amount - fixed dollars, or a percentage of an income / of taxable wages
        (recalculated from your CURRENT income, so raises flow through automatically)."""

    def __init__(self, parent, app, section, type_order, columns, row_fn, total_fn, hint=""):
        fields = [
            {"key": "description", "label": "Description:", "kind": "text"},
            {"key": "type", "label": "Tax treatment:", "kind": "choice",
             "values": [TYPE_LABELS[t] for t in type_order]},
            {"key": "mode", "label": "Amount is:", "kind": "choice", "values": [MODE_FIXED, MODE_PERCENT]},
            {"key": "value", "label": "Amount ($):", "kind": "text"},
            {"key": "basis", "label": "Percent of:", "kind": "choice", "width": 32,
             "values": [BASIS_GROSS, BASIS_POST]},
        ]
        self.basis_map = {BASIS_GROSS: "pre-tax", BASIS_POST: "post-tax"}
        super().__init__(parent, app, section, fields, columns, row_fn, total_fn, hint=hint)
        self.widgets["mode"].bind("<<ComboboxSelected>>", lambda _e: self.on_mode_change())
        self.widgets["type"].bind("<<ComboboxSelected>>", lambda _e: self._update_basis_choices())
        self.on_mode_change()

    def current_type(self):
        return LABEL_TO_TYPE[self.widgets["type"].get()]

    def on_mode_change(self):
        percent = self.widgets["mode"].get() == MODE_PERCENT
        self.label_widgets["value"].config(text="Percent (%):" if percent else "Amount ($):")
        self.widgets["basis"].config(state="readonly" if percent else "disabled")

    def _update_basis_choices(self):
        choices = [(BASIS_GROSS, "pre-tax"), (BASIS_POST, "post-tax")]
        # Taxable wages already depend on the non-taxable items, so a non-taxable item
        # can't be a percentage of them (that would be circular).
        if self.current_type() == "post-tax":
            choices.append((BASIS_TAXABLE, "taxable"))
        for inc in self.app.store.data["incomes"]:
            choices.append((f"{inc['source']} ({inc['type']})", f"income:{inc['id']}"))
        self.basis_map = {}
        for label, value in choices:
            if label in self.basis_map:  # two incomes with the same name
                label = f"{label} [{value.split(':')[-1]}]"
            self.basis_map[label] = value
        labels = list(self.basis_map)
        w = self.widgets["basis"]
        w["values"] = labels
        if w.get() not in self.basis_map:
            w.set(labels[0])

    def collect(self):
        desc = self.widgets["description"].get().strip()
        if not desc:
            return self._error("description", "This field is required.")
        percent = self.widgets["mode"].get() == MODE_PERCENT
        raw = self.widgets["value"].get().strip()
        try:
            val = float(raw.replace("$", "").replace(",", "").replace("%", ""))
        except ValueError:
            return self._error("value", "Please enter a valid number.")
        if val <= 0:
            return self._error("value", "Must be greater than zero.")

        rec = {"description": desc, "type": self.current_type()}
        if percent:
            if val > 100:
                return self._error("value", "A percentage can't be more than 100.")
            basis = self.basis_map.get(self.widgets["basis"].get())
            if basis is None:
                return self._error("basis", "Pick what this is a percentage of.")
            if basis == "taxable" and rec["type"] == "pre-tax":
                return self._error(
                    "basis", "A non-taxable item can't be a percentage of taxable wages "
                             "(taxable wages already depend on it). Pick gross pay or a specific income.")
            rec.update(mode="percent", percent=val, basis=basis)
        else:
            rec.update(mode="fixed", amount=val)
        return rec

    def fill_form(self, rec):
        percent = rec.get("mode", "fixed") == "percent"
        self._set_entry("description", rec.get("description", ""))
        self.widgets["type"].set(TYPE_LABELS.get(rec.get("type"), self.widgets["type"].get()))
        self._update_basis_choices()
        self.widgets["mode"].set(MODE_PERCENT if percent else MODE_FIXED)
        self.on_mode_change()
        self._set_entry("value", f"{rec['percent']:g}" if percent else f"{rec['amount']:.2f}")
        if percent:
            for label, value in self.basis_map.items():
                if value == rec.get("basis"):
                    self.widgets["basis"].set(label)
                    break

    def reset_form(self, full=False):
        self.widgets["description"].delete(0, "end")
        self.widgets["value"].delete(0, "end")

    def focus_first(self):
        self.widgets["description"].focus_set()

    def refresh(self):
        self._update_basis_choices()
        super().refresh()


class AverageBillsTab(RecordTab):
    """Moving bills: add each new bill under a category; the average updates itself."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        box = ttk.LabelFrame(self, text="Current averages (count toward your budget)", padding=6)
        box.pack(fill="x", pady=(10, 0), before=self.list_frame)
        cols = ("Category", "Average", "Readings", "Latest")
        self.stats_tree = ttk.Treeview(box, columns=cols, show="headings", height=5, selectmode="browse")
        for c, w in zip(cols, (130, 90, 80, 90)):
            self.stats_tree.heading(c, text=c)
            self.stats_tree.column(c, width=w, anchor="w" if c == "Category" else "e")
        self.stats_tree.pack(fill="x")

        opts = ttk.Frame(box)
        opts.pack(fill="x", pady=(6, 0))
        ttk.Label(opts, text="Average the last").pack(side="left")
        self.window_var = tk.StringVar(value=str(self.app.store.data["settings"]["avg_window"]))
        self.spin = ttk.Spinbox(opts, from_=1, to=60, width=4, textvariable=self.window_var,
                                command=self.window_changed)
        self.spin.pack(side="left", padx=4)
        ttk.Label(opts, text="readings").pack(side="left")
        self.spin.bind("<Return>", lambda _e: self.window_changed())
        self.spin.bind("<FocusOut>", lambda _e: self.window_changed())
        ttk.Button(opts, text="Delete category", command=self.delete_category).pack(side="right")
        self._cat_by_iid = {}

    def window_changed(self):
        current = int(self.app.store.data["settings"]["avg_window"])
        try:
            n = int(float(self.window_var.get()))
        except ValueError:
            n = 0
        if n < 1:
            self.window_var.set(str(current))
            return
        if n != current:
            self.app.store.set_settings(avg_window=n)
            self.app.refresh_all()

    def delete_category(self):
        sel = self.stats_tree.selection()
        if not sel:
            messagebox.showinfo("Delete", "Select a category in the averages table first.")
            return
        cat = self._cat_by_iid[sel[0]]
        if messagebox.askyesno("Delete", f"Delete '{cat}' and all of its readings?"):
            self.app.store.delete_category(cat)
            self.app.refresh_all()

    def refresh(self):
        super().refresh()
        stats = self.app.store.category_stats()
        self.widgets["category"]["values"] = sorted(stats)
        self.window_var.set(str(self.app.store.data["settings"]["avg_window"]))
        self.stats_tree.delete(*self.stats_tree.get_children())
        self._cat_by_iid = {}
        for i, (cat, s) in enumerate(sorted(stats.items())):
            iid = str(i)
            self._cat_by_iid[iid] = cat
            self.stats_tree.insert("", "end", iid=iid, values=(
                cat, money(s["avg"]), f"{s['used']} of {s['total']}", money(s["last"])))


# --------------------------------------------------------------------------
# Summary tab: net pay breakdown + charts
# --------------------------------------------------------------------------
class SummaryTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        self.app = app
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=(4, 10))
        self.text = tk.Label(left, justify="left", anchor="nw", font="TkFixedFont")
        self.text.pack(anchor="nw")

        self.fig = Figure(figsize=(9, 7), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().pack(side="right", fill="both", expand=True)

    def refresh(self):
        store = self.app.store
        s = store.summary()
        stats = store.category_stats()
        self._write_text(s)
        self._draw_charts(s, stats)

    def _write_text(self, s):
        def line(label, value):
            return f"{label:<30}{money(value):>14}"

        rule = "-" * 44
        lines = [
            "PAY (monthly)",
            line("  Gross pay (taxed income)", s["pre_inc"]),
            line("  Non-taxable deductions", -s["pre_bills"]),
            line("  Non-taxable savings", -s["pre_sav"]),
            rule,
            line("  TAXABLE WAGES", s["taxable"]),
            line(f"  Est. tax ({s['rate']:g}%)", -s["tax"]),
            line("  Post-tax income", s["post_inc"]),
            rule,
            line("NET PAY (take-home)", s["net_pay"]),
            "",
            "AFTER TAKE-HOME",
            line("  Post-tax bills", -s["post_bills"]),
            line("  Average bills", -s["avg_bills"]),
            line("  Post-tax savings", -s["post_sav"]),
            rule,
            line("LEFT OVER", s["left_over"]),
        ]
        self.text.config(text="\n".join(lines))

    @staticmethod
    def _pie(ax, labels, values, title):
        pairs = [(l, v) for l, v in zip(labels, values) if v > 0.005]
        ax.set_title(title, fontsize=10)
        if not pairs:
            ax.text(0.5, 0.5, "No data yet", ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
            return
        ax.pie([v for _, v in pairs], labels=[l for l, _ in pairs],
               autopct="%1.0f%%", startangle=90, textprops={"fontsize": 8})

    def _draw_charts(self, s, stats):
        fig = self.fig
        fig.clear()
        ax1, ax2, ax3, ax4 = fig.subplots(2, 2).flatten()
        store = self.app.store

        # 1) Where gross income goes
        all_bills = s["pre_bills"] + s["post_bills"]
        title1 = "Where your income goes"
        if s["left_over"] < 0:
            title1 += f"\n(over budget by {money(-s['left_over'])})"
        self._pie(ax1,
                  ["Taxes", "Bills", "Average bills", "Savings", "Left over"],
                  [s["tax"], all_bills, s["avg_bills"], s["pre_sav"] + s["post_sav"],
                   max(s["left_over"], 0)],
                  title1)

        # 2) Bar overview
        labels = ["Gross", "Taxable", "Net pay", "Bills", "Savings", "Left over"]
        values = [s["gross"], s["taxable"], s["net_pay"], all_bills + s["avg_bills"],
                  s["pre_sav"] + s["post_sav"], s["left_over"]]
        colors = ["#4C78A8", "#72B7B2", "#54A24B", "#E45756", "#F2B134",
                  "#54A24B" if s["left_over"] >= 0 else "#B22222"]
        bars = ax2.bar(labels, values, color=colors)
        ax2.bar_label(bars, labels=[money(v) for v in values], fontsize=7, padding=2)
        ax2.set_title("Monthly overview", fontsize=10)
        ax2.tick_params(axis="x", labelsize=8)
        ax2.tick_params(axis="y", labelsize=8)
        ax2.axhline(0, color="#888", linewidth=0.8)

        # 3) Bills by item (fixed/percentage bills + average-bill categories)
        by_item = {}
        for b in store.data["bills"]:
            by_item[b["description"]] = by_item.get(b["description"], 0) + store.amount_of(b)
        for cat, st in stats.items():
            by_item[f"{cat} (avg)"] = st["avg"]
        self._pie(ax3, list(by_item.keys()), list(by_item.values()), "Bills by item")

        # 4) Average-bill history
        ax4.set_title("Average bill history", fontsize=10)
        if stats:
            for cat, st in sorted(stats.items()):
                ys = [e["amount"] for e in st["entries"]]
                line, = ax4.plot(range(1, len(ys) + 1), ys, marker="o", label=cat)
                ax4.axhline(st["avg"], color=line.get_color(), linestyle="--", alpha=0.5)
            ax4.xaxis.set_major_locator(MaxNLocator(integer=True))
            ax4.set_xlabel("Reading #  (dashed = current average)", fontsize=8)
            ax4.tick_params(labelsize=8)
            ax4.legend(fontsize=8)
        else:
            ax4.text(0.5, 0.5, "No average bills yet", ha="center", va="center", transform=ax4.transAxes)
            ax4.set_axis_off()

        fig.tight_layout()
        self.canvas.draw_idle()


# --------------------------------------------------------------------------
# Main application window
# --------------------------------------------------------------------------
class FinanceApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Finance Tracker")
        self.root.geometry("1250x800")
        self.store = Store(FOLDER)
        self.store.on_error = self._save_failed

        self._build_top_bar()
        self._build_tabs()
        self.refresh_all()
        self._warn_if_rows_skipped()

    # ---- layout ---------------------------------------------------------------
    def _build_top_bar(self):
        bar = ttk.Frame(self.root, padding=(10, 8))
        bar.pack(fill="x")

        ttk.Label(bar, text="Estimated tax rate (%):").pack(side="left")
        self.tax_var = tk.StringVar()
        tax = ttk.Entry(bar, textvariable=self.tax_var, width=6)
        tax.pack(side="left", padx=(4, 8))
        ttk.Button(bar, text="Apply", command=self.apply_tax).pack(side="left")
        tax.bind("<Return>", lambda _e: self.apply_tax())
        tax.bind("<FocusOut>", lambda _e: self.apply_tax())

        ttk.Button(bar, text="Save As…", command=self.save_as).pack(side="right")
        ttk.Button(bar, text="Open…", command=self.open_file).pack(side="right", padx=6)
        self.file_label = ttk.Label(bar, foreground="#666")
        self.file_label.pack(side="right", padx=12)

    def _build_tabs(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        right = "e"

        # Income
        self.income_tab = RecordTab(
            self.nb, self, "incomes",
            fields=[
                {"key": "amount", "label": "Amount:", "kind": "money"},
                {"key": "source", "label": "Source:", "kind": "text", "required": True},
                {"key": "type", "label": "Type:", "kind": "choice", "values": TAX_TYPES},
            ],
            columns=[("Source", 260, "w"), ("Type", 90, "w"), ("Amount", 110, right)],
            row_fn=lambda r: (r["source"], r["type"], money(r["amount"])),
            total_fn=lambda st: "Total: " + money(sum(r["amount"] for r in st.data["incomes"])),
            hint="Enter your job's gross pay as 'pre-tax' (tax is estimated on it, after non-taxable "
                 "deductions are removed); 'post-tax' income isn't taxed again. "
                 "Got a raise? Select the income and click Edit selected - every percentage-based "
                 "deduction and saving tied to it updates automatically.",
            delete_warning=self._income_delete_warning,
        )

        # Bills / deductions (left) + moving bills (right), together on one tab
        bills_page = ttk.Frame(self.nb, padding=4)
        left = ttk.LabelFrame(bills_page, text="Bills & deductions", padding=4)
        right_box = ttk.LabelFrame(bills_page, text="Moving bills (averages)", padding=4)
        left.pack(side="left", fill="both", expand=True, padx=(0, 4))
        right_box.pack(side="left", fill="both", expand=True, padx=(4, 0))

        self.bill_tab = AmountModeTab(
            left, self, "bills", ["post-tax", "pre-tax"],
            columns=[("Description", 130, "w"), ("Tax treatment", 95, "w"), ("Details", 160, "w"),
                     ("Amount", 90, right)],
            row_fn=self._amount_row,
            total_fn=lambda st: "Total: " + money(sum(st.amount_of(r) for r in st.data["bills"])),
            hint="Non-taxable items (health insurance, HSA, dental...) come out of your gross pay and "
                 "LOWER your taxable wages. Post-tax items come out of take-home pay. "
                 "Amounts can be fixed or a percentage of an income.",
        )
        self.bill_tab.pack(fill="both", expand=True)

        self.avg_tab = AverageBillsTab(
            right_box, self, "average_bills",
            fields=[
                {"key": "category", "label": "Category:", "kind": "combo", "required": True, "keep": True},
                {"key": "amount", "label": "Bill amount:", "kind": "money"},
                {"key": "date", "label": "Date (YYYY-MM-DD):", "kind": "date"},
            ],
            columns=[("Category", 130, "w"), ("Date", 100, "w"), ("Amount", 90, right)],
            row_fn=lambda r: (r["category"], r["date"], money(r["amount"])),
            total_fn=lambda st: "Budgeted (sum of averages): "
            + money(sum(s["avg"] for s in st.category_stats().values())),
            hint="For bills that change (electric, groceries...). Add each new bill under the "
                 "same category and the average updates automatically.",
        )
        self.avg_tab.pack(fill="both", expand=True)

        # Savings
        self.savings_tab = AmountModeTab(
            self.nb, self, "savings", ["pre-tax", "post-tax"],
            columns=[("Description", 200, "w"), ("Tax treatment", 110, "w"), ("Details", 220, "w"),
                     ("Amount", 110, right)],
            row_fn=self._amount_row,
            total_fn=lambda st: "Total: " + money(sum(st.amount_of(r) for r in st.data["savings"])),
            hint="Non-taxable savings (401k, HSA...) lower your taxable wages; post-tax savings "
                 "(Roth, emergency fund...) come out of take-home. Fixed amount or a percentage "
                 "of an income.",
        )

        self.summary_tab = SummaryTab(self.nb, self)

        self.tabs = [self.income_tab, self.bill_tab, self.avg_tab, self.savings_tab, self.summary_tab]
        self.nb.add(self.income_tab, text="  Income  ")
        self.nb.add(bills_page, text="  Bills / Deductions  ")
        self.nb.add(self.savings_tab, text="  Savings  ")
        self.nb.add(self.summary_tab, text="  Net Pay & Charts  ")

    # ---- helpers for the tabs ---------------------------------------------------
    def _amount_row(self, r):
        st = self.store
        if r.get("mode", "fixed") == "percent":
            details = f"{r['percent']:g}% of {st.basis_text(r['basis'])}"
        else:
            details = "Fixed"
        return (r["description"], TYPE_SHORT[r["type"]], details, money(st.amount_of(r)))

    def _income_delete_warning(self, ids):
        names = self.store.dependents_of_income(ids)
        if not names:
            return ""
        return ("These percentage-based items use it and will drop to $0:\n  • "
                + "\n  • ".join(names))

    # ---- refresh / settings -----------------------------------------------------
    def refresh_all(self):
        self.tax_var.set(f"{self.store.data['settings']['tax_rate']:g}")
        path = self.store.path
        self.file_label.config(
            text=f"File: {os.path.basename(path)}" if path
            else "File: (none yet - finance_data.csv is created on your first entry)")
        for tab in self.tabs:
            tab.refresh()

    def apply_tax(self):
        current = self.store.data["settings"]["tax_rate"]
        try:
            rate = float(self.tax_var.get())
            if not 0 <= rate <= 100:
                raise ValueError
        except ValueError:
            messagebox.showerror("Tax rate", "Tax rate must be a number from 0 to 100.")
            self.tax_var.set(f"{current:g}")
            return
        if rate != current:
            self.store.set_settings(tax_rate=rate)
            self.refresh_all()

    # ---- files ----------------------------------------------------------------------
    def _save_failed(self, exc):
        messagebox.showerror(
            "Couldn't save",
            f"Your latest change was NOT saved:\n{exc}\n\n"
            "If the CSV is open in Excel or another program, close it and make the change again.")

    def _warn_if_rows_skipped(self):
        if self.store.skipped:
            messagebox.showwarning(
                "Some rows were skipped",
                f"{self.store.skipped} row(s) in {os.path.basename(self.store.path)} couldn't be read "
                "and were skipped. They will be dropped the next time the file is saved.")

    def open_file(self):
        path = filedialog.askopenfilename(
            initialdir=self.store.folder, title="Open a Finance Tracker CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.store.open(path)
        except (OSError, ValueError, csv.Error):
            messagebox.showerror(
                "Open", "That file isn't a Finance Tracker CSV.\nIt needs these columns: "
                + ", ".join(CSV_FIELDS))
            return
        self.refresh_all()
        self._warn_if_rows_skipped()

    def save_as(self):
        path = filedialog.asksaveasfilename(
            initialdir=self.store.folder, title="Save a copy as",
            initialfile=f"finance_{date.today().isoformat()}.csv",
            defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        self.store.save_as(path)
        self.refresh_all()


def main():
    root = tk.Tk()
    FinanceApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()