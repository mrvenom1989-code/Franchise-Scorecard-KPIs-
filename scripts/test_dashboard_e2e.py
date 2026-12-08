"""
Comprehensive End-to-End Test Suite for Mobile Klinik Franchise Scorecard Dashboard.
Covers:
  - Unauthenticated access & RBAC (Super Admin, Franchise Owner, Store Manager)
  - Single Month KPI & Growth Velocity (MoM / YoY) alignment
  - Edge cases: Jan 2025 (no prior baseline), Interim MTD fallback, Jan 26 traffic preservation
  - Custom Range aggregation (YTD 2026, Full 2025, All 23M, reversed start/end)
  - Re-weighted cumulative rate invariants (ASP, Conversion Rate, Total Activations = New + Mig)
  - Benchmarks (Regional, Global, Portfolio), 12-month YoY Calendar & Tab 5 Accessories/Bundles
  - Weekly trend endpoints & CSV export integrity (no MTD double-counting)
  - Invalid / empty location_id UUID safety & UI DOM element checks
"""

import os
import sys
import csv
import io

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from app import app
from config import supabase

periods = {p['label']: p for p in supabase.table('scorecard_periods').select('*').order('start_date').execute().data}
locs = {l['store_number']: l for l in supabase.table('locations').select('*').execute().data}

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name} -> {detail}")


def run_suite():
    admin_u = supabase.table('user_profiles').select('id, role, email').eq('email', 'admin@mobileklinik.ca').execute().data[0]
    leth_id = locs[326]['id']
    bay_id = locs[110]['id']
    p_nov26 = periods['Nov 26']['id']
    p_oct26 = periods['Oct 26']['id']
    p_sept26 = periods['Sept 26']['id']
    p_oct_mtd = periods['Oct 26 MTD']['id']
    p_jan26 = periods['Jan 26']['id']
    p_jan25 = periods['Jan 2025']['id']
    p_dec25 = periods['Dec 2025 ']['id'] if 'Dec 2025 ' in periods else periods['Dec 2025']['id']

    with app.test_client() as client:
        # 1. Unauthenticated access protection
        r_unauth_dash = client.get('/')
        r_unauth_api = client.get('/api/scorecard-data')
        check(
            "Unauthenticated requests redirected to /login",
            r_unauth_dash.status_code == 302 and '/login' in r_unauth_dash.location
            and r_unauth_api.status_code in (302, 401),
            (r_unauth_dash.status_code, r_unauth_api.status_code)
        )

        # Login as Super Admin
        with client.session_transaction() as sess:
            sess['user'] = {'id': admin_u['id'], 'role': admin_u['role'], 'email': admin_u['email'], 'location_ids': []}

        # 2. Dashboard HTML & UI controls check
        r_dash = client.get('/')
        html = r_dash.get_data(as_text=True)
        check(
            "Dashboard / renders 200 with sorting & Tab 5 chart controls",
            r_dash.status_code == 200
            and 'btn-sort-store-num' in html
            and 'btn-sort-store-name' in html
            and 'chart-monthly-accessories-trend' in html
            and 'chart-monthly-bundles-trend' in html,
            f"status={r_dash.status_code}"
        )

        # 3. Single Month: Nov 26 (all stores) + Benchmarks
        r_sc = client.get(f'/api/scorecard-data?location_id=all&period_id={p_nov26}')
        d_sc = r_sc.get_json()
        reg_bm = d_sc.get('regional_benchmark', {})
        glob_bm = d_sc.get('global_benchmark', {})
        check(
            "Scorecard Nov 26 (all) revenue & tri-level benchmarks populated",
            r_sc.status_code == 200
            and abs(d_sc['summary']['gross_revenue_actual'] - 6162472.87) < 1.0
            and d_sc['summary'].get('projected') is None
            and reg_bm.get('avg_revenue', 0) > 0
            and glob_bm.get('avg_revenue', 0) > 0,
            (d_sc.get('summary', {}).get('gross_revenue_actual'), d_sc.get('summary', {}).get('projected'), reg_bm.keys(), glob_bm.keys())
        )

        # 4. Trend Nov 26 (all) MoM, YoY, & 12-Month Calendar Completeness
        r_tr = client.get(f'/api/monthly-trend?location_id=all&period_id={p_nov26}')
        d_tr = r_tr.get_json()
        nov_gm = d_tr.get('growth_matrix', [])
        nov_gm_rev = next((m for m in nov_gm if m.get('name') == 'Gross Revenue'), {})
        check(
            "Nov 26 (FULL_MONTH) Growth Matrix uses actuals with no projected override",
            nov_gm_rev.get('projected_current') is None and abs((nov_gm_rev.get('current') or 0) - 6162472.87) < 1.0,
            nov_gm_rev
        )
        yoy_cal = d_tr.get('yoy_by_month', [])
        p25_filled = sum(1 for m in yoy_cal if m.get('p2025') is not None)
        p26_filled = sum(1 for m in yoy_cal if m.get('p2026') is not None)
        acc_25_filled = sum(1 for m in yoy_cal if m.get('p2025') and (m['p2025'].get('accessories_revenue') or 0) > 0)
        check(
            "12-Month YoY Calendar complete (12x 2025 w/ Accessories, 12x 2026)",
            len(yoy_cal) == 12 and p25_filled == 12 and p26_filled == 12 and acc_25_filled == 12,
            (len(yoy_cal), p25_filled, p26_filled, acc_25_filled)
        )

        # 5. Single Month: Oct 26 (Lethbridge #326) KPI == Growth Matrix
        r_sc_oct = client.get(f'/api/scorecard-data?location_id={leth_id}&period_id={p_oct26}')
        r_tr_oct = client.get(f'/api/monthly-trend?location_id={leth_id}&period_id={p_oct26}')
        d_sc_oct = r_sc_oct.get_json()
        d_tr_oct = r_tr_oct.get_json()
        check(
            "Oct 26 Lethbridge KPI == Growth Matrix current (no Nov 26 bleed)",
            abs(d_sc_oct['summary']['gross_revenue_actual'] - d_tr_oct['mom']['revenue']['current']) < 0.01
            and d_tr_oct['mom']['current_period'] == 'Oct 26'
            and d_tr_oct['mom']['previous_period'] == 'Sept 26'
            and d_tr_oct['yoy']['prior_year_period'] == 'Oct 2025',
            (d_sc_oct['summary']['gross_revenue_actual'], d_tr_oct.get('mom'))
        )

        # 6. Earliest boundary: Jan 2025 (no MoM, no YoY)
        r_tr_jan25 = client.get(f'/api/monthly-trend?location_id=all&period_id={p_jan25}')
        d_tr_jan25 = r_tr_jan25.get_json()
        check(
            "Jan 2025 edge case (no MoM/YoY, 200 OK)",
            r_tr_jan25.status_code == 200 and d_tr_jan25['mom'] == {} and d_tr_jan25['yoy'] == {}
            and d_tr_jan25['growth_matrix'][0]['current_period'] == 'Jan 2025',
            d_tr_jan25.get('growth_matrix', [{}])[0]
        )

        # 7. Interim MTD fallback: Oct 26 MTD -> Growth Velocity maps to Oct 26
        r_tr_mtd = client.get(f'/api/monthly-trend?location_id={leth_id}&period_id={p_oct_mtd}')
        d_tr_mtd = r_tr_mtd.get_json()
        check(
            "Interim Oct 26 MTD maps Growth Velocity to Oct 26",
            r_tr_mtd.status_code == 200 and d_tr_mtd['mom']['current_period'] == 'Oct 26',
            d_tr_mtd.get('mom', {}).get('current_period')
        )

        # 8. Jan 26 backfilled foot traffic preserved
        r_sc_jan26 = client.get(f'/api/scorecard-data?location_id=all&period_id={p_jan26}')
        check(
            "Jan 26 backfilled traffic == 30486",
            r_sc_jan26.get_json()['summary']['foot_traffic_total'] == 30486,
            r_sc_jan26.get_json()['summary']['foot_traffic_total']
        )

        # 9. Custom Range: YTD 2026 (11 months), Full 2025 (12 months), L3M (3 months)
        r_ytd = client.get(f'/api/scorecard-data?location_id=all&start_period_id={p_jan26}&end_period_id={p_nov26}')
        d_ytd = r_ytd.get_json()
        r_2025 = client.get(f'/api/scorecard-data?location_id=all&start_period_id={p_jan25}&end_period_id={p_dec25}')
        d_2025 = r_2025.get_json()
        r_l3m = client.get(f'/api/scorecard-data?location_id=all&start_period_id={p_sept26}&end_period_id={p_nov26}')
        d_l3m = r_l3m.get_json()
        check(
            "Custom Ranges: YTD 2026 (11M), Full 2025 (12M), L3M (3M) w/o MTD double-count",
            d_ytd['month_count'] == 11 and d_2025['month_count'] == 12 and d_l3m['month_count'] == 3,
            (d_ytd.get('month_count'), d_2025.get('month_count'), d_l3m.get('month_count'))
        )

        # 10. Reversed Custom Range (start > end) & All (23M) + Cumulative Rate Invariants
        r_rev = client.get(f'/api/scorecard-data?location_id=all&start_period_id={p_nov26}&end_period_id={p_jan26}')
        r_all = client.get(f'/api/scorecard-data?location_id=all&start_period_id={p_jan25}&end_period_id={p_nov26}')
        d_all = r_all.get_json()
        s_all = d_all['summary']
        exp_asp = s_all['gross_revenue_actual'] / s_all['sales_volume']
        exp_conv = (s_all['activations_total'] + s_all['cpo_units_actual'] + s_all['repairs_oow_volume']) / s_all['foot_traffic_total'] * 100.0
        check(
            "Reversed range (11M) & All (23M) re-weighted ASP, Conversion, Activation invariants",
            r_rev.get_json()['month_count'] == 11
            and d_all['month_count'] == 23
            and abs(s_all['asp'] - exp_asp) < 0.05
            and abs(s_all['conversion_rate_pct'] - exp_conv) < 0.05
            and s_all['activations_total'] == s_all['activations_new'] + s_all['activations_migrations'],
            (r_rev.get_json().get('month_count'), d_all.get('month_count'), s_all['asp'], round(exp_asp, 2))
        )

        # 11. Multi-store & New Store (#110 Bayshore)
        r_multi = client.get(f'/api/scorecard-data?location_id={leth_id},{bay_id}&period_id={p_nov26}')
        r_bay_tr = client.get(f'/api/monthly-trend?location_id={bay_id}&period_id={p_nov26}')
        d_bay_tr = r_bay_tr.get_json()
        check(
            "Multi-store (2 stores) & New store #110 Bayshore YoY (Nov 26 vs Nov 25)",
            r_multi.status_code == 200 and r_multi.get_json()['count'] == 2
            and d_bay_tr['yoy']['current_period'] == 'Nov 26' and d_bay_tr['yoy']['prior_year_period'] == 'Nov 25',
            (r_multi.get_json().get('count'), d_bay_tr.get('yoy'))
        )

        # 12. Empty & Invalid UUID safety
        r_none_sc = client.get(f'/api/scorecard-data?location_id=none&period_id={p_nov26}')
        r_none_tr = client.get(f'/api/monthly-trend?location_id=none&period_id={p_nov26}')
        r_bad_uuid = client.get(f'/api/scorecard-data?location_id=not-a-valid-uuid&period_id={p_nov26}')
        check(
            "Empty & malformed UUID location_id handled safely (no 500)",
            r_none_sc.status_code == 200 and r_none_sc.get_json()['count'] == 0
            and r_none_tr.status_code == 200
            and r_bad_uuid.status_code != 500,
            (r_none_sc.status_code, r_none_tr.status_code, r_bad_uuid.status_code)
        )

        # 13. Weekly Trend endpoint
        r_wk = client.get('/api/weekly-trend?metric_type=traffic&location_id=all')
        check("Weekly trend endpoint returns 200", r_wk.status_code == 200 and 'trend' in r_wk.get_json(), r_wk.status_code)

        # 14. CSV Export Integrity (Single & Range without MTD double-counting)
        r_csv1 = client.get(f'/api/export-csv?location_id=all&period_id={p_nov26}')
        r_csv2 = client.get(f'/api/export-csv?location_id=all&start_period_id={p_jan26}&end_period_id={p_nov26}')
        csv_rows = list(csv.DictReader(io.StringIO(r_csv2.get_data(as_text=True))))
        csv_ytd_rev = sum(float(row['Gross Revenue ($)']) for row in csv_rows)
        check(
            "CSV export YTD revenue matches /api/scorecard-data YTD (no MTD double count)",
            r_csv1.status_code == 200 and r_csv2.status_code == 200
            and abs(csv_ytd_rev - d_ytd['summary']['gross_revenue_actual']) < 1.0,
            (csv_ytd_rev, d_ytd['summary']['gross_revenue_actual'])
        )

        # 15. RBAC: Store Manager (#333 Country Hills)
        ch_user = supabase.table('user_profiles').select('id, role, email').eq('email', 'manager.countryhills@mobileklinik.ca').execute().data
        if ch_user:
            u = ch_user[0]
            acc = supabase.table('user_location_access').select('location_id').eq('user_id', u['id']).execute().data or []
            loc_ids = [r['location_id'] for r in acc]
            with client.session_transaction() as sess:
                sess['user'] = {'id': u['id'], 'role': u['role'], 'email': u['email'], 'location_ids': loc_ids}
            r_rbac_ok = client.get(f'/api/scorecard-data?location_id={locs[333]["id"]}&period_id={p_nov26}')
            r_rbac_deny = client.get(f'/api/scorecard-data?location_id={leth_id}&period_id={p_nov26}')
            r_rbac_admin = client.get('/admin/users')
            check(
                "RBAC Store Manager: allowed #333 (200), denied #326 (403), denied /admin/users",
                r_rbac_ok.status_code == 200 and r_rbac_deny.status_code == 403 and r_rbac_admin.status_code != 200,
                (r_rbac_ok.status_code, r_rbac_deny.status_code, r_rbac_admin.status_code)
            )

        # 16. RBAC: Franchise Owner (franchise.west@mobileklinik.ca) scoped 'all'
        fo_user = supabase.table('user_profiles').select('id, role, email').eq('email', 'franchise.west@mobileklinik.ca').execute().data
        if fo_user:
            u = fo_user[0]
            acc = supabase.table('user_location_access').select('location_id').eq('user_id', u['id']).execute().data or []
            loc_ids = [r['location_id'] for r in acc]
            with client.session_transaction() as sess:
                sess['user'] = {'id': u['id'], 'role': u['role'], 'email': u['email'], 'location_ids': loc_ids}
            r_fo_all = client.get(f'/api/scorecard-data?location_id=all&period_id={p_nov26}')
            r_fo_deny = client.get(f'/api/scorecard-data?location_id={bay_id}&period_id={p_nov26}')
            check(
                "RBAC Franchise Owner: 'all' scoped to assigned stores (<=8) & denied #110 (403)",
                r_fo_all.status_code == 200 and r_fo_all.get_json()['count'] <= len(loc_ids) and r_fo_deny.status_code == 403,
                (r_fo_all.get_json().get('count'), len(loc_ids), r_fo_deny.status_code)
            )

    print(f"\nSUMMARY: {passed} passed, {failed} failed.")
    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    run_suite()
