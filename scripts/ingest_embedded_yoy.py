import os
import sys
import re
import argparse
import openpyxl
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

sys.path.insert(0, BASE_DIR)
from config import supabase
from ingest_scorecard import normalize_store_name, extract_store_num, clean_num, find_header_row

DEFAULT_EXCEL_PATH = os.path.join(BASE_DIR, "Franchise Scorecard - Week ending EOD 12-06-26.xlsx")

# Map 2026 scorecard sheet prefixes -> target 2025 prior-year period label in Supabase
SHEET_TO_PRIOR_PERIOD = [
    ("Sept 26", "Sept 2025"),
    ("Oct 26", "Oct 2025"),
    ("Nov 26", "Nov 25"),
    ("Dec 26", "Dec 2025"),
]


def find_yoy_columns(ws, header_r):
    """Dynamically locate store ID/name columns and all embedded YoY baseline columns."""
    h_row = next(ws.iter_rows(min_row=header_r, max_row=header_r, values_only=True), ())

    def find_col(*patterns, min_col=0, max_col=999):
        for pat in patterns:
            rx = re.compile(pat, re.I)
            for idx, val in enumerate(h_row):
                if idx < min_col or idx > max_col or val is None:
                    continue
                if rx.search(str(val).strip()):
                    return idx
        return None

    store_num_idx = find_col(r'^mk store #$', r'store #')
    store_name_idx = find_col(r'^location$', r'location')
    if store_num_idx is None:
        store_num_idx = 0
    if store_name_idx is None:
        store_name_idx = store_num_idx + 1

    cols = {
        "rev": find_col(r'^yoy total gro?rev$', r'^yoy total gross revenue$'),
        "sales": find_col(r'^yoy sales vol$', r'^yoy total sales$'),
        "traffic": find_col(r'^traffic( vol)? yoy$', r'^total traffic yoy$'),
        "act_new": find_col(r'^new act yoy$', r'^total new activation$'),
        "act_mig": find_col(r'^total mig yoy$', r'^migrations$', min_col=45),
        "cpo_u": find_col(r'^yoy cpo units$'),
        "cpo_r": find_col(r'^yoy cpo rev$'),
        "acc_u": find_col(r'^yoy acc(essory)? vol(ume)?$'),
        "acc_r": find_col(r'^yoy acc(essory)? rev(enue)?$'),
        "bundle": find_col(r'^yoy protection bundle$'),
        "rep_oow_u": find_col(r'^yoy (wi|oow) # repairs$'),
        "rep_oow_r": find_col(r'^yoy (wi|oow) revenue$'),
        "rep_ins_u": find_col(r'^part/ins vol yoy$', r'^yoy insurance volume$'),
        "rep_ins_r": find_col(r'^part/ins rev yoy$', r'^yoy insurance revenue$'),
    }
    return store_num_idx, store_name_idx, cols


def run_embedded_yoy_ingestion(excel_path=DEFAULT_EXCEL_PATH):
    print("=" * 65)
    print("INGESTING EMBEDDED 2025 YoY HISTORICAL BASELINE")
    print("=" * 65)

    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel file not found: {excel_path}")

    periods = {p['label']: p for p in supabase.table('scorecard_periods').select('*').execute().data}
    locations_list = supabase.table('locations').select('*').execute().data
    num_to_loc = {l['store_number']: l for l in locations_list if l.get('store_number')}
    name_to_loc = {}
    for l in locations_list:
        n1 = normalize_store_name(l.get('name'))
        n2 = normalize_store_name(l.get('short_name'))
        if n1:
            name_to_loc[n1] = l
        if n2:
            name_to_loc[n2] = l

    print(f"Loaded {len(locations_list)} locations and {len(periods)} periods from Supabase.\n")
    print(f"Loading workbook: {excel_path}...")
    wb = openpyxl.load_workbook(excel_path, data_only=True, read_only=True)

    total_upserted = 0

    for prefix, target_label in SHEET_TO_PRIOR_PERIOD:
        # Prefer finalized sheet (e.g. 'Nov 26') over MTD ('Nov 26 MTD') if both exist
        sheet_name = None
        if prefix in wb.sheetnames:
            sheet_name = prefix
        elif f"{prefix} MTD" in wb.sheetnames:
            sheet_name = f"{prefix} MTD"
        else:
            continue

        period = periods.get(target_label)
        if not period:
            print(f"[WARN] Target period '{target_label}' not found in database, skipping.")
            continue

        target_period_id = period['id']
        ws = wb[sheet_name]
        header_r, _ = find_header_row(ws)
        if not header_r:
            print(f"[WARN] Header row not found in '{sheet_name}', skipping.")
            continue

        store_num_idx, store_name_idx, c_map = find_yoy_columns(ws, header_r)
        if c_map.get("rev") is None:
            print(f"[WARN] YoY Revenue column not found in '{sheet_name}', skipping.")
            continue

        rows = list(ws.iter_rows(values_only=True))
        print(f"\nProcessing sheet '{sheet_name}' -> target period '{target_label}' ({target_period_id})...")

        records_to_upsert = []
        tot_rev = 0.0

        for r_idx in range(header_r, len(rows)):
            r = rows[r_idx]
            raw_s = r[store_num_idx] if store_num_idx < len(r) else None
            raw_n = r[store_name_idx] if store_name_idx < len(r) else None

            if raw_s is None and raw_n is None:
                continue
            if str(raw_s).strip().upper() in ['AVG', 'TOTAL', 'SUBTOTAL', 'NONE', '', 'DAY #', '# DAYS IN THE MONTH']:
                continue
            if str(raw_n).strip().upper() in ['AVG', 'TOTAL', 'SUBTOTAL', '']:
                continue

            st_num = extract_store_num(raw_s)
            st_name = str(raw_n or "").strip()
            norm_n = normalize_store_name(st_name)

            loc = None
            if norm_n and norm_n in name_to_loc:
                loc = name_to_loc[norm_n]
            elif st_num and st_num in num_to_loc:
                loc = num_to_loc[st_num]

            if not loc:
                continue

            def get_v(col_k, def_v=0.0):
                c_idx = c_map.get(col_k)
                if c_idx is None or c_idx >= len(r):
                    return def_v
                return clean_num(r[c_idx], default=def_v)

            rev = get_v("rev")
            sales = int(get_v("sales", 0))
            traffic = int(get_v("traffic", 0))
            act_new = int(get_v("act_new", 0))
            act_mig = int(get_v("act_mig", 0))
            act_tot = act_new + act_mig
            cpo_u = int(get_v("cpo_u", 0))
            cpo_r = get_v("cpo_r", 0.0)
            acc_u = int(get_v("acc_u", 0))
            acc_r = get_v("acc_r", 0.0)
            bundle = int(get_v("bundle", 0))
            oow_u = int(get_v("rep_oow_u", 0))
            oow_r = get_v("rep_oow_r", 0.0)
            ins_u = int(get_v("rep_ins_u", 0))
            ins_r = get_v("rep_ins_r", 0.0)

            if rev == 0 and sales == 0 and traffic == 0 and act_tot == 0 and cpo_u == 0:
                continue

            asp = round(rev / sales, 2) if sales > 0 else 0.0
            tot_rev += rev

            records_to_upsert.append({
                "location_id": loc["id"],
                "period_id": target_period_id,
                "gross_revenue_actual": round(rev, 2),
                "sales_volume": sales,
                "asp": asp,
                "activations_total": act_tot,
                "activations_new": act_new,
                "activations_migrations": act_mig,
                "activations_telus_post": 0,
                "activations_koodo_post": 0,
                "activations_koodo_pre": 0,
                "activations_renewals": 0,
                "cpo_units_actual": cpo_u,
                "cpo_revenue_actual": round(cpo_r, 2),
                "repairs_oow_volume": oow_u,
                "repairs_oow_revenue": round(oow_r, 2),
                "repairs_insurance_volume": ins_u,
                "repairs_insurance_revenue": round(ins_r, 2),
                "accessories_volume": acc_u,
                "accessories_revenue": round(acc_r, 2),
                "protection_bundles_volume": bundle,
                "foot_traffic_total": traffic,
                "conversion_rate_pct": round((sales / traffic * 100), 2) if traffic > 0 else 0.0
            })

        print(f"  Extracted {len(records_to_upsert)} valid store records for {target_label} | Total Revenue: ${tot_rev:,.2f}")

        BATCH_SIZE = 50
        for i in range(0, len(records_to_upsert), BATCH_SIZE):
            chunk = records_to_upsert[i:i + BATCH_SIZE]
            supabase.table("monthly_kpis").upsert(
                chunk,
                on_conflict="location_id,period_id"
            ).execute()
            total_upserted += len(chunk)

        print(f"  Successfully upserted {len(records_to_upsert)} records into {target_label}.")

    print("\n" + "=" * 65)
    print(f"ALL EMBEDDED YoY BASELINE DATA INGESTED ({total_upserted} records)")
    print("=" * 65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest embedded 2025 YoY baselines from Scorecard Excel")
    parser.add_argument("--file", default=DEFAULT_EXCEL_PATH, help="Path to Scorecard .xlsx file")
    args = parser.parse_args()
    run_embedded_yoy_ingestion(args.file)
