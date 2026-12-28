import datetime as dt

import pandas as pd
import pytest

from src.data_loader import TEMPLATE, FileProblem, load_sample, load_saved, read_csv_bytes, records_to_csv, save_records
from src.data_validation import DUPLICATE_POLICIES, MISSING_POLICIES, ambiguous_dates, guess_date_format, validate_records
from src.utils import from_litres, to_litres

TODAY = dt.date(2026, 6, 30)
DMY = "Day-month-year (31-03-2026)"


def check(text, **kw):
    return validate_records(read_csv_bytes(text.encode()), today=TODAY, **kw)


def test_unit_conversion():
    assert to_litres(1.5, "kilolitres") == 1500
    assert to_litres(250, "L") == 250
    assert to_litres(2, " m³ ") == 2000
    assert from_litres(1500, "kL") == 1.5
    with pytest.raises(ValueError):
        to_litres(1, "gallons")


def test_template_is_valid():
    result = check(TEMPLATE)
    assert result.ok and result.count("error") == 0
    assert result.records["litres"].tolist() == [480, 510]


def test_missing_column_is_fatal_and_named():
    result = check("day,consumption\n2026-01-01,5\n")
    assert "date" in result.fatal and "day" in result.fatal


def test_headers_are_forgiving_about_case_and_spaces():
    assert check(" Date , Consumption ,Meter Reading\n2026-01-01,5,1.2\n").records["meter_reading_kl"].iloc[0] == 1.2


@pytest.mark.parametrize("cell, column", [
    ("2026-02-30,5,litres", "date"), ("2027-01-01,5,litres", "date"), (",5,litres", "date"),
    ("2026-01-02,-5,litres", "consumption"), ("2026-01-02,abc,litres", "consumption"),
    ("2026-01-02,inf,litres", "consumption"), ("2026-01-02,5,gallons", "unit"),
])
def test_bad_rows_are_left_out_and_reported(cell, column):
    result = check(f"date,consumption,unit\n2026-01-01,400,litres\n{cell}\n")
    assert len(result.records) == 1
    issue = next(i for i in result.issues if i.level == "error")
    assert (issue.row, issue.column) == (3, column)


def test_mixed_units_become_litres():
    result = check('date,consumption,unit\n2026-01-01,0.4,kL\n2026-01-02,"1,250",litres\n')
    assert result.records["litres"].tolist() == [400, 1250]


def test_missing_value_left_out_or_filled_and_marked():
    text = "date,consumption\n2026-01-01,300\n2026-01-02,\n2026-01-03,500\n"
    assert len(check(text).records) == 2
    filled = check(text, missing_policy=MISSING_POLICIES[1])
    row = filled.records.iloc[1]
    assert row["litres"] == 400 and "Estimated" in row["notes"]
    assert filled.count("warning") == 1


@pytest.mark.parametrize("policy, expected", list(zip(DUPLICATE_POLICIES, (300, 500, 800))))
def test_conflicting_duplicates_follow_the_choice(policy, expected):
    result = check("date,consumption\n2026-01-01,300\n2026-01-01,500\n", duplicate_policy=policy)
    assert result.records["litres"].tolist() == [expected]
    assert result.count("warning") == 1


def test_exact_duplicates_are_never_added_together():
    result = check("date,consumption\n2026-01-01,300\n2026-01-01,300\n", duplicate_policy=DUPLICATE_POLICIES[2])
    assert result.records["litres"].tolist() == [300]


def test_date_format_guess_and_ambiguity():
    assert guess_date_format(pd.Series(["31-03-2026", "01-04-2026"])) == DMY
    assert ambiguous_dates(pd.Series(["01-04-2026", "02-04-2026"]))
    assert not ambiguous_dates(pd.Series(["31-03-2026", "01-04-2026"]))
    assert check("date,consumption\n03/04/2026,5\n", date_format=DMY).records["date"].iloc[0] == pd.Timestamp("2026-04-03")


def test_possible_unit_mixup_and_falling_meter_are_flagged_but_kept():
    lines = "".join(f"2026-01-{d:02d},400,{10 + d}\n" for d in range(1, 8))
    result = check(f"date,consumption,meter_reading\n{lines}2026-01-08,400000,3\n")
    assert len(result.records) == 8
    problems = " ".join(i.problem for i in result.issues)
    assert "20 times" in problems and "lower than" in problems


@pytest.mark.parametrize("content", [b"", b"   \n", b"PK\x03\x04\x00\x00"])
def test_unreadable_files_give_a_clear_error(content):
    with pytest.raises(FileProblem):
        read_csv_bytes(content)


def test_semicolon_file_and_excel_byte_order_mark():
    frame = read_csv_bytes("\ufeffdate;consumption\n2026-01-01;5\n".encode("utf-8"))
    assert list(frame.columns) == ["date", "consumption"]


def test_export_can_be_imported_again():
    original = load_sample("synthetic")
    again = validate_records(read_csv_bytes(records_to_csv(original).encode()), today=dt.date(2027, 1, 1))
    pd.testing.assert_frame_equal(original, again.records)


def test_export_neutralises_spreadsheet_formulas(make_records):
    records = make_records([1])
    records.loc[0, "notes"] = "=HYPERLINK(1)"
    assert "'=HYPERLINK" in records_to_csv(records)


def test_local_storage_round_trip(tmp_path):
    path = tmp_path / "sub" / "records.db"
    assert load_saved(path).empty
    save_records(path, load_sample("naples"))
    pd.testing.assert_frame_equal(load_saved(path), load_sample("naples"))
    save_records(path, load_sample("naples").iloc[:0])
    assert load_saved(path).empty
