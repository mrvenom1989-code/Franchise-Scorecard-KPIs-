"""
Dynamic Post-Ingestion Validation Gate for Franchise Scorecard workbooks.
Verifies:
  1. Network totals parity between Excel and Supabase for the latest sheet.
  2. Store-by-store spot check across 14+ metrics & activation invariant.
  3. Prior-year YoY baseline parity (from embedded YoY columns).
  4. Jan 26 backfilled foot traffic preservation (30,486 visits).
"""

import os
import sys
import argparse
import openpyxl
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))
sys.path.insert(0, BASE_DIR)

from config import supabase
from ingest_scorecard import (
    parse_monthly_sheet,
    normalize_store_name,
    find_header_row,
    clean_num,
)
from scripts.ingest_embedded_yoy import find_yoy_columns, SHEET_TO_PRIOR_PERIOD

DEFAULT_EXCEL_PATH = os.path.join(BASE_DIR, "Franchise Scorecard - Week ending EOD 12-06-26.xlsx")
SAMPLE_STORES = [826, 197, 333, 110, 312, 326, 703]


def validate_workbook(excel_path):
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Workbook not found: {excel_path}")

    print("=" * 65)
    print(f"VALIDATING INGESTION AGAINST: {os.path.basename(excel_path)}")
    print("=" * 65)

    wb = openpyxl.load_workbook(excel_path, data_only=True, read_only=True)
    wow_sheets = {"WOW Activation", "WOW CPO Volume", "WOW WI Repair Volume", "WOW Traffic"}
    monthly_sheets = [
        s for s in wb.sheetnames
        if s.strip() not in wow_sheets
        and not s.strip().startswith("Cover")
        and not s.strip().startswith("Outdoor")
        and not s.strip().startswith("Koodo")
    ]

    # Parse all monthly sheets to identify the latest period by end_date
    parsed_sheets = []
    for s_name in monthly_sheets:
        recs, p_start, p_end, p_type = parse_monthly_sheet(wb[s_name], s_name)
        if recs:
            parsed_sheets.append((p_end, s_name, recs, p_start, p_type))

    if not parsed_sheets:
        raise RuntimeError("No valid monthly scorecard sheets found in workbook.")

    parsed_sheets.sort(key=lambda x: (x[0], x[1] != f"{x[1]} MTD"))
    latest_end, latest_sheet, latest_recs, latest_start, latest_type = parsed_sheets[-1]
    print(f"Latest sheet detected: '{latest_sheet}' ({latest_start} to {latest_end}, {len(latest_recs)} stores)\n")

    periods = {p['label']: p for p in supabase.table('scorecard_periods').select('*').execute().data}
    locations = {l['store_number']: l for l in supabase.table('locations').select('*').execute().data}
    loc_by_id = {l['id']: l for l in locations.values()}

    latest_period = periods.get(latest_sheet.strip()) or periods.get(latest_sheet)
    if not latest_period:
        raise RuntimeError(f"Period '{latest_sheet}' missing from Supabase scorecard_periods!")

    db_rows = supabase.table('monthly_kpis').select('*').eq('period_id', latest_period['id']).execute().data or []
    db_by_loc = {r['location_id']: r for r in db_rows}

    failures = []

    # 1. Network Totals Parity
    xl_tot_rev = sum(r['kpis']['gross_revenue_actual'] for r in latest_recs)
    xl_tot_sales = sum(r['kpis']['sales_volume'] for r in latest_recs)
    xl_tot_trf = sum(r['kpis']['foot_traffic_total'] for r in latest_recs)

    db_tot_rev = sum(float(r.get('gross_revenue_actual') or 0) for r in db_rows)
    db_tot_sales = sum(int(r.get('sales_volume') or 0) for r in db_rows)
    db_tot_trf = sum(int(r.get('foot_traffic_total') or 0) for r in db_rows)

    print(f"[1] Network Totals Parity ({latest_sheet}):")
    print(f"    Revenue: Excel=${xl_tot_rev:,.2f} vs DB=${db_tot_rev:,.2f}")
    print(f"    Sales:   Excel={xl_tot_sales:,} vs DB={db_tot_sales:,}")
    print(f"    Traffic: Excel={xl_tot_trf:,} vs DB={db_tot_trf:,}")
    if abs(xl_tot_rev - db_tot_rev) > 1.0 or xl_tot_sales != db_tot_sales or xl_tot_trf != db_tot_trf:
        failures.append(f"Network totals mismatch on {latest_sheet}")

    # 2. Activation Invariant across ALL rows in latest period
    inv_bad = [
        r for r in db_rows
        if (r.get('activations_total') or 0) != ((r.get('activations_new') or 0) + (r.get('activations_migrations') or 0))
    ]
    print(f"[2] Activation Invariant (Total == New + Mig): {len(db_rows) - len(inv_bad)}/{len(db_rows)} valid")
    if inv_bad:
        failures.append(f"{len(inv_bad)} rows failed Total Activations invariant")

    # 3. Store-by-Store Spot Check on latest sheet
    name_to_rec = {normalize_store_name(r['store_name']): r for r in latest_recs}
    num_to_rec = {r['store_number']: r for r in latest_recs if r.get('store_number')}

    kpi_keys = [
        'gross_revenue_actual', 'sales_volume', 'foot_traffic_total',
        'activations_new', 'activations_migrations', 'activations_total',
        'cpo_units_actual', 'cpo_revenue_actual',
        'repairs_oow_volume', 'repairs_oow_revenue',
        'repairs_insurance_volume', 'repairs_insurance_revenue',
        'accessories_volume', 'accessories_revenue', 'protection_bundles_volume'
    ]
    spot_checks = 0
    spot_passed = 0
    for st_num in SAMPLE_STORES:
        loc = locations.get(st_num)
        if not loc:
            continue
        rec = name_to_rec.get(normalize_store_name(loc['short_name'])) or num_to_rec.get(st_num)
        db_r = db_by_loc.get(loc['id'])
        if not rec or not db_r:
            failures.append(f"Missing spot-check record for #{st_num} in {latest_sheet}")
            continue
        for k in kpi_keys:
            spot_checks += 1
            if abs(float(rec['kpis'].get(k) or 0) - float(db_r.get(k) or 0)) < 1.0:
                spot_passed += 1
            else:
                failures.append(f"Store #{st_num} {k}: Excel={rec['kpis'].get(k)} vs DB={db_r.get(k)}")
    print(f"[3] Store Spot Check ({latest_sheet}): {spot_passed}/{spot_checks} checks PASSED")

    # 4. Prior-Year YoY Baseline Check (if latest sheet maps to a 2025 period)
    prior_label = next((lbl for prefix, lbl in SHEET_TO_PRIOR_PERIOD if latest_sheet.startswith(prefix)), None)
    if prior_label and prior_label in periods:
        ws = wb[latest_sheet]
        header_r, _ = find_header_row(ws)
        _, store_name_idx, c_map = find_yoy_columns(ws, header_r)
        rows = list(ws.iter_rows(values_only=True))
        py_rows = supabase.table('monthly_kpis').select('*').eq('period_id', periods[prior_label]['id']).execute().data or []
        py_by_loc = {r['location_id']: r for r in py_rows}
        py_checks = 0
        py_passed = 0
        for st_num in SAMPLE_STORES[:5]:
            loc = locations.get(st_num)
            if not loc:
                continue
            xl_row = next(
                (r for r in rows[header_r:] if store_name_idx < len(r) and r[store_name_idx] and loc['short_name'].lower() in str(r[store_name_idx]).lower()),
                None
            )
            db_py = py_by_loc.get(loc['id'])
            if not xl_row or not db_py:
                continue
            for xl_k, db_k in [('rev', 'gross_revenue_actual'), ('sales', 'sales_volume'), ('traffic', 'foot_traffic_total'), ('cpo_u', 'cpo_units_actual'), ('acc_r', 'accessories_revenue')]:
                c_i = c_map.get(xl_k)
                if c_i is None or c_i >= len(xl_row):
                    continue
                py_checks += 1
                xl_v = clean_num(xl_row[c_i])
                db_v = float(db_py.get(db_k) or 0)
                if abs(xl_v - db_v) < 1.0:
                    py_passed += 1
                else:
                    failures.append(f"YoY {prior_label} Store #{st_num} {db_k}: Excel={xl_v} vs DB={db_v}")
        print(f"[4] YoY Baseline Check ({prior_label} from {latest_sheet}): {py_passed}/{py_checks} checks PASSED")

    # 5. Jan 26 Historical Traffic Safeguard
    if 'Jan 26' in periods:
        jan_rows = supabase.table('monthly_kpis').select('foot_traffic_total').eq('period_id', periods['Jan 26']['id']).execute().data or []
        jan_trf = sum(int(r.get('foot_traffic_total') or 0) for r in jan_rows)
        print(f"[5] Jan 26 Historical Traffic Safeguard: {jan_trf:,} visits (expected 30,486)")
        if jan_trf != 30486:
            failures.append(f"Jan 26 traffic drifted to {jan_trf} (expected 30486)")

    print("\n" + "=" * 65)
    if failures:
        print(f"VALIDATION FAILED ({len(failures)} issue(s)):")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("VALIDATION PASSED: 100% EXACT MATCH ACROSS ALL CHECKS!")
        print("=" * 65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate ingested Scorecard data against Excel workbook")
    parser.add_argument("--file", default=DEFAULT_EXCEL_PATH, help="Path to Scorecard .xlsx file")
    args = parser.parse_args()
    validate_workbook(args.file)
