# Franchise Scorecard & KPIs — Session Handoff

**Project**: Mobile Klinik Franchise Scorecard & Multi-Tenant Operations Dashboard  
**Repository**: [https://github.com/mrvenom1989-code/Franchise-Scorecard-KPIs-.git](https://github.com/mrvenom1989-code/Franchise-Scorecard-KPIs-.git)  
**Database**: Dedicated Supabase PostgreSQL Instance: `https://amjzomlovbuwjneqnumv.supabase.co`  
**Local Port**: `5001`  
**Date**: December 9, 2026  

---

## 1. Project Overview & Objectives

The **Franchise Scorecard & KPIs** platform transitions Mobile Klinik's legacy, static Excel-based reporting (`directives/dashboard_generator.md`) into a production-grade, multi-tenant web application.

Key capabilities delivered:
*   **Role-Based Access Control (RBAC)**: Enforces strict data isolation between Super Administrators (corporate oversight), Franchise Owners (multi-store regional view), Store Managers (single or assigned store operations), and Staff/Accountants.
*   **Automated Ingestion (ETL Engine)**: Dynamic extraction, normalization, deduplication, and upserting of multi-sheet Excel scorecards (`.xlsx`) into Supabase PostgreSQL with Name-First location resolution.
*   **Interactive Operations Dashboard**: High-density 7-tab interface featuring real-time KPI summaries, monthly historical trend charts, YoY and MoM comparative analytics, multi-benchmark selectors, top-performer leaderboard decorations, clickable navigation cards, dynamic metric visibility toggles, and CSV data export.
*   **Team & Store Administration Portal**: Comprehensive user provisioning, role editing, account suspension/activation, password resets, and search-filterable store location assignment.

---

## 2. System Architecture & Components

The application adheres strictly to the **3-Layer Architecture** defined in `AGENTS.md`:

```
               [ Layer 1: Directives (SOPs) ]
            directives/dashboard_generator.md
                          │
                          ▼
            [ Layer 2: Orchestration & Web API ]
     app.py ── routes/auth.py ── routes/dashboard.py
     routes/api.py ── routes/admin.py ── config.py
                          │
                          ▼
             [ Layer 3: Deterministic Execution ]
     ingest_scorecard.py ── create_user.py ── schema.sql
                          │
                          ▼
      [ Database: Supabase PostgreSQL (amjzomlovbuwjneqnumv) ]
```

### Components Breakdown:
*   **Layer 1 (Directives)**:
    *   [directives/dashboard_generator.md](file:///c:/Users/aquri/Antigravity/directives/dashboard_generator.md): Full standard operating procedure covering schema design, RBAC hierarchy, ETL rules, and reporting layout.
*   **Layer 2 (Flask Web App & REST API)**:
    *   `app.py`: WSGI entry point configured for local debugging and serverless Vercel deployment.
    *   `routes/auth.py`: Session authentication, password verification via Supabase Auth, compact session serialization (<300 bytes), redirect sanitization, and `@roles_required` decorator.
    *   `routes/dashboard.py`: Dashboard layout controller passing session context, periods, and permitted stores.
    *   `routes/api.py`: Secured REST endpoints (`/api/scorecard-data`, `/api/monthly-trend`, `/api/weekly-trend`, `/api/export-csv`) with multi-store ID parsing, access validation, multi-benchmark calculations, and MoM/YoY growth delta analysis.
    *   `routes/admin.py`: Team member management, user editing (`/admin/users/edit`), scorecard uploads, and store reassignment.
*   **Layer 3 (Deterministic Execution Tools)**:
    *   `ingest_scorecard.py`: Openpyxl-based ETL engine. Handles weekly traffic fallbacks, Excel date typo corrections, Name-First location resolution, and the Total Activations = New + Migrations rule.
    *   `create_user.py`: CLI and helper module for creating, updating, and reassigning store permissions via Supabase Auth Admin API and `user_profiles`.
    *   `schema.sql`: Complete DDL and seed script containing table definitions, RLS policies, PostgreSQL triggers, and pre-seeded stores.

---

## 3. Database Schema & Supabase Setup

All tables are active and operational on Supabase (`https://amjzomlovbuwjneqnumv.supabase.co`):

1.  **`locations`**:
    *   **85 active stores** in the franchise network (expanded dynamically from 40).
    *   Columns: `id` (UUID), `store_number` (INT, Unique), `name`, `short_name`, `region` (`WEST`, `EAST`), `store_type` (`franchise`, `corporate`), `is_active`.
2.  **`user_profiles`**:
    *   Columns: `id` (UUID, references `auth.users`), `full_name`, `email`, `role` (`super_admin`, `admin`, `store_manager`, `accountant`, `staff`), `organization_name`, `created_by`, `is_active`.
3.  **`user_location_access`**:
    *   Many-to-many relationship linking `user_id` $\rightarrow$ `location_id`.
4.  **`scorecard_periods`**:
    *   **15 normalized accounting periods**: `Oct 26 MTD` (Oct 1–25, 2026), `Sept 26`, `Aug 26`, `July 26`, `June 26`, `May 26`, `April 26`, `Mar 26`, `Feb 26`, `Jan 26`, `Jan 26 MTD`, `Dec 2025`, `Nov 25`, `Oct 2025`, `Sept 2025`.
5.  **`monthly_kpis`**:
    *   **528 total monthly KPI records** loaded across all franchise network locations.
    *   Composite unique constraint: `(location_id, period_id)`.
    *   Total Activations rule strictly enforced: `activations_total = activations_new + activations_migrations`.
    *   Contains 30+ financial & operational metrics (Gross revenue, ASP, activations split, CPO sales & attach rates, repairs OOW/insurance, foot traffic, conversion rates).
6.  **`weekly_kpis`**:
    *   High-frequency time series with composite constraint: `(location_id, week_end_date, metric_type)`.
    *   Covers `activation`, `cpo`, `repair`, and `traffic` metrics with WoW delta tracking.

---

## 4. Test Credentials & Pre-Provisioned Accounts

Three pre-configured test accounts are active in Supabase Auth and ready for validation:

| Role | Email | Password | Access Scope |
| :--- | :--- | :--- | :--- |
| **Super Admin** | `admin@mobileklinik.ca` | `AdminPassword2026!` | All 85 Network Locations & Full Admin Portal |
| **Franchise Owner** | `franchise.west@mobileklinik.ca` | `OwnerPassword2026!` | 8 West Stores (`333, 334, 326, 824, 825, 336, 335, 328`) |
| **Store Manager** | `manager.countryhills@mobileklinik.ca` | `ManagerPassword2026!` | Store #333 (Mobile Klinik Country Hills) |

---

## 5. Summary of Recent Improvements & Hardening

*   **Total Activations Architecture Rule**: Codified `Total Activations = Total New Activations MTD + Migrations` across the entire application stack:
    *   Updated `ingest_scorecard.py` to calculate `activations_total` deterministically.
    *   Synchronized 110 legacy rows in PostgreSQL that suffered from corporate formula discrepancies.
    *   Enforced in `routes/api.py` summary, store rows, benchmarks, and monthly trend aggregations.
    *   Added dedicated architecture banner in the Activations tab and updated Executive card subtext (`New: X | Migrations: Y`).
*   **Activations Tab 6 Dedicated KPI Cards**: Replaced old cards with a 6-card grid for:
    1. Total New Activation MTD (`kpi-act-new`)
    2. Telus Postpaid (`kpi-act-telus-post`)
    3. Koodo Postpaid (`kpi-act-koodo-post`)
    4. Pre Paid (`kpi-act-koodo-pre`)
    5. Renuals (`kpi-act-renewals`)
    6. Migrations (`kpi-act-migrations`)
    Plus a contract distribution breakdown doughnut chart (New Starts vs Renewals vs Migrations).
*   **Elimination of Weekly Graphs & Addition of 14-Month Historical Monthly Trends with YoY & MoM Analytics**:
    *   Removed weekly graphs across all tabs (`chart-weekly-activations`, `chart-weekly-cpo`, `chart-weekly-repairs`, `chart-weekly-traffic`).
    *   Added `/api/monthly-trend` endpoint delivering 14 continuous chronological accounting periods (`Sept 2025` to `Oct 26 MTD`).
    *   Built automatic MoM (vs immediately preceding month) and YoY (vs same month last year) delta engine with percentage growth tags.
    *   Added 4 interactive historical charts: Monthly Activations Trend (stacked New + Migrations with Total line), CPO Units & Revenue Trend (dual-axis), Repairs Historical Trend (stacked OOW + Insurance with Revenue line), and Foot Traffic & Conversion Rate Trend (dual-axis).
*   **Executive Pulse Multi-Benchmark Selector**:
    *   Updated `routes/api.py` to calculate `regional_benchmark`, `global_benchmark`, and `portfolio_benchmark` in one unified payload.
    *   Added an interactive button group in the Benchmark card header allowing users to toggle between **Regional**, **Global Network**, **My Stores**, and **Compare All** (plots Selected Store vs Regional Average vs Global Network baseline simultaneously).
*   **Store Performance Leaderboard: Top 3 Highlighting**:
    *   Added dedicated `Rank` column.
    *   Rank 1: `🥇 #1` gold badge, ambient gold row gradient, and gold highlight border.
    *   Rank 2: `🥈 #2` silver badge, silver row gradient, and silver highlight border.
    *   Rank 3: `🥉 #3` bronze badge, bronze row gradient, and bronze highlight border.
*   **Clickable KPI Widgets with Redirection**:
    *   Converted Executive Pulse KPI cards into clickable navigation targets redirecting users to their respective detail tabs (`Gross Revenue` & `Volume` $\rightarrow$ Benchmarks, `Activations` $\rightarrow$ Activations, `CPO` $\rightarrow$ CPO, `Repairs` $\rightarrow$ Repairs, `Conversion` $\rightarrow$ Traffic).
    *   Added `.clickable-card` CSS with hover lift (`translateY(-4px)`), ambient glow matching card accent color, and an animated hover badge indicator (`View Details →`).
*   **Admin Login 4KB Cookie Overflow Fix**:
    *   Diagnosed and resolved the admin login redirect loop on Vercel caused by RFC 6265 4KB cookie limits when the store network expanded to 85 stores.
    *   Slimmed down `session['user']` from 5,511 bytes to 258 bytes by querying store metadata dynamically from PostgreSQL.
    *   Added open redirect prevention and `/login` loop protection in `routes/auth.py`.
*   **Navigation Tabs Streamlined**: Renamed core navigation tabs and KPI modal chips per operational standards:
    *   `Carrier Activations` $\rightarrow$ `Activations`
    *   `Hardware & CPO` $\rightarrow$ `CPO`
    *   `Technical & Repairs` $\rightarrow$ `Repairs`
*   **Forensic Data Ingestion & Name-First Resolution Architecture**: Resolved corporate's human data-entry error in `Sept 26` (where Column A store numbers were shifted down 1 row across 17 stores, causing Lethbridge to show Landsdowne's $75,035 revenue). Built `normalize_store_name()` and a Name-First Location Resolution engine that automatically detects and reconciles store code column misalignments in Excel files, restoring Lethbridge to its true $171,113 revenue and $63,616 OOW repair revenue.
*   **Comprehensive Year-on-Year (YoY) Visualizations & Interactive View Switcher**:
    *   **Executive Pulse Growth Velocity Matrix**: Added a dedicated 6-card comparative performance section to the Executive Pulse tab showing real-time MoM (vs `Sept 26`) and YoY (vs `Oct 2025`) growth deltas for Gross Revenue (+117.9% YoY), Total Activations (+319.1% YoY), CPO Units (+154.5% YoY), Total Repairs (+88.4% YoY), Foot Traffic (+209.0% YoY), and Conversion Rate.
    *   **Prior Year (YoY Baseline) Dataset**: Plotted an amber dashed baseline directly on all chronological monthly charts (Revenue, Activations, CPO, Repairs, Traffic), connecting matching historical periods from 2025.
    *   **Interactive View Switcher**: Added `[14-Mo Trend]` vs `[YoY (2025 vs 2026)]` toggle buttons on every historical chart. In YoY mode, the chart plots 2025 vs 2026 side-by-side across calendar months (Jan–Dec) with hover tooltips displaying seasonal growth percentages.
    *   **Executive Monthly Revenue Trend Chart**: Added an interactive 2025 vs 2026 historical revenue chart to the Executive Pulse dashboard.
*   **Asset Cache Busting**: Configured `?v=1.5` query versions on static CSS and JS assets in base and dashboard templates.
*   **High-Visibility Chart Engine & Clean 14-Mo Trend Architecture**:
    *   Removed disconnected 2-point floating prior-year line in 14-Mo view; corporate tracking began in Sept 2025.
    *   Implemented executive glassmorphic pill badge data labels (`backgroundColor: "rgba(15, 23, 42, 0.95)"`, `borderColor: "..."`, `font: { weight: "800", size: 11 }`) preventing numbers from washing out.
    *   Brightened X-axis ticks to `#e2e8f0` (font-weight 600) and card subtitles to `#cbd5e1`.
    *   Overhauled Activations color scheme to Indigo (`#6366f1`), Sky Cyan (`#0ea5e9`), and Glowing Amber Gold (`#f59e0b`, 3.5px line).

---

## 6. How to Run & Validate Locally

```powershell
# 1. Navigate to project directory
cd c:\Users\aquri\Antigravity\Franchise-Scorecard-KPIs

# 2. Verify environment configuration (.env)
# Ensure SUPABASE_URL and SUPABASE_KEY are present

# 3. Start local development server
python app.py
```
Server runs at `http://127.0.0.1:5001`.

### Comprehensive Verification Checklist:
1. **Authentication & Session**:
   * Log in as Super Admin (`admin@mobileklinik.ca` / `AdminPassword2026!`).
   * Verify session cookie remains compact (~258 bytes) and does not trigger RFC 6265 browser overflow.
   * Verify `/login?next=...` sanitization prevents redirect loops and open redirect vulnerabilities.
2. **Clickable KPI Widgets**:
   * Click on each top KPI card in Executive Pulse (Gross Revenue, Sales Volume, Activations, CPO, Repairs, Conversion Rate).
   * Verify smooth hover elevation (`translateY(-4px)`), ambient glow, animated `View Details →` badge, and immediate redirection to the corresponding operational tab.
3. **Total Activations Architecture Rule**:
   * Navigate to the **Activations** tab.
   * Verify the architecture banner: `Total Activations = Total New Activations MTD + Migrations`.
   * Verify that the 6 KPI cards accurately reflect the database:
     * `Total New Activation MTD` (`kpi-act-new`)
     * `Telus Postpaid` (`kpi-act-telus-post`)
     * `Koodo Postpaid` (`kpi-act-koodo-post`)
     * `Pre Paid` (`kpi-act-koodo-pre`)
     * `Renuals` (`kpi-act-renewals`)
     * `Migrations` (`kpi-act-migrations`)
   * Verify contract mix donut breakdown (New Starts vs Renewals vs Migrations).
4. **14-Month Continuous Historical Monthly Trends & MoM/YoY Deltas**:
   * Inspect the 4 historical monthly trend charts across Activations, CPO, Repairs, and Traffic.
   * Verify continuous chronological sequence across 14 accounting periods (`Sept 2025` to `Oct 26 MTD`) with interim snapshot pruning (`Jan 26 MTD` omitted).
   * Verify dynamic MoM (vs preceding month) and YoY (vs same month prior year) delta tags with colored micro-badges (`▲` green, `▼` red).
5. **Executive Pulse Multi-Benchmark Selector**:
   * On the Executive Pulse tab, toggle the Benchmark Selector between:
     * `Regional Benchmark`
     * `Global Network Benchmark` (all 78+ franchise stores)
     * `My Stores` (user-owned portfolio)
     * `Compare All` (simultaneous multi-overlay radar view)
6. **Store Performance Leaderboard**:
   * Verify the dedicated `Rank` column.
   * Verify gold podium styling for `🥇 #1` (ambient gold gradient and border).
   * Verify silver podium styling for `🥈 #2` (ambient silver gradient and border).
   * Verify bronze podium styling for `🥉 #3` (ambient bronze gradient and border).
7. **Team & Location Administration**:
   * Navigate to `/admin/users`.
   * Test provisioning a new user with store search filtering.
   * Test editing an existing user's display name, role, active status, or store mapping.
   * Test direct password reset via Supabase Admin API.

---

## 7. Production Deployment Checklist (Vercel)

1.  **Git Repository**: Connected to `https://github.com/mrvenom1989-code/Franchise-Scorecard-KPIs-.git` (branch: `main`).
2.  **Vercel Configuration**: Pre-configured with `vercel.json` routing all requests to `app.py`.
3.  **Environment Variables in Vercel Project Settings**:
    *   `SUPABASE_URL`: `https://amjzomlovbuwjneqnumv.supabase.co`
    *   `SUPABASE_KEY`: Service role secret key (from `.env`)
    *   `FLASK_SECRET_KEY`: `mk_scorecard_super_secret_2026_k9`
4.  **Application Isolation**: The dedicated Supabase instance guarantees 100% database isolation from Reputation Guardian.
5.  **Live Production URL**: `https://franchise-scorecard-kp-is-drab.vercel.app/`

---

## 8. Deployment & Synchronization Status

| Component | Status | Details |
| :--- | :--- | :--- |
| **Git Remote** | Synced | `https://github.com/mrvenom1989-code/Franchise-Scorecard-KPIs-.git` (`main` @ `e4b4943`) |
| **Vercel Production** | Live | `https://franchise-scorecard-kp-is-drab.vercel.app/` (HTTP 200 OK) |
| **Supabase PostgreSQL** | Active | `amjzomlovbuwjneqnumv.supabase.co` (94 locations, 1,328 monthly KPIs, 27 periods; latest: `Dec 26 MTD`) |
| **Total Activations Rule** | Active | Enforced in ETL, database (110 rows synced), REST API, and frontend |
| **Tab Nomenclature** | Active | `Activations`, `CPO`, `Repairs` deployed across templates and controllers |
| **Chart Visibility & Labels** | Active | Glassmorphic pill badge data labels, bright `#e2e8f0` ticks, tri-tone palettes |
| **YoY Timeline Architecture**| Active | Clean 22-Mo continuous trend + 100% complete YoY (2025 vs 2026) across all 12 calendar months |

---

## 9. Recent Enhancements: Full 2025 Historical Ingestion & 12-Month YoY Baselines (November 7, 2026)

1. **Recovery & Ingestion of Jan–Aug 2025 Historical Data**:
   * Identified that corporate's master workbook `Updated Franchise Scorecard - Oct MTD EOD - 10-25-26.xlsx` contains over 30 store-by-store YoY columns embedded inside the 2026 monthly sheets (`Jan 26` through `Aug 26`), capturing exact 2025 historical data for each month.
   * Created 8 new accounting periods in `scorecard_periods`: `Jan 2025` through `Aug 2025`.
   * Developed and executed `scripts/ingest_yoy_historical.py`, mapping each store's metrics via canonical location name/number indexing and upserting **260 store records** into `monthly_kpis`.
   * Verified network revenue totals against corporate sheet summary rows to the penny:
     - `Jan 2025`: $862,260.00 (28 stores)
     - `Feb 2025`: $796,150.00 (31 stores)
     - `Mar 2025`: $1,086,025.54 (32 stores)
     - `April 2025`: $1,016,790.05 (30 stores)
     - `May 2025`: $1,286,310.00 (30 stores)
     - `June 2025`: $1,403,200.52 (30 stores)
     - `July 2025`: $1,696,662.74 (30 stores)
     - `Aug 2025`: $3,314,799.00 (49 stores)
   * The database now holds a complete, unbroken **22-month continuous historical timeline** from January 2025 to October 2026 (788 monthly KPI records).

2. **100% Complete 12-Month Year-on-Year (YoY) Visualizations**:
   * Because `routes/api.py` automatically pairs months by calendar month number (`m_idx = 1..12`), the **Monthly Revenue Trend & YoY Overlay** chart (and detail charts for Activations, CPO, Repairs, and Traffic) now displays full, non-zero orange 2025 baseline bars across **all 12 calendar months**.
   * Updated dashboard info notes in `templates/dashboard.html` confirming full 12-month historical availability.

3. **High-Visibility Badge Pill Data Labels**:
   * Overhauled all data labels into executive pill badges with solid dark backdrops (`rgba(15, 23, 42, 0.95)`), 1.5px colored borders matching each metric, 11px bold typography, and padding.
   * Numbers never blend into dark backgrounds, lines, or bars.
   * Brightened all X-axis ticks to `#e2e8f0` (Slate 200, weight 600) and card subtitles to `#cbd5e1`.
   * Upgraded Activations color palette: New Activations (Indigo Blue `#6366f1`), Migrations (Sky Cyan `#0ea5e9`), Total Activations Line (Glowing Amber Gold `#f59e0b`, 3.5px line width with white/gold points).

---

## 10. Custom Month Range Filter & Cumulative Multi-Month Analytics (November 7, 2026)

1. **Dual-Mode Filtering Architecture**:
   * Introduced an executive filter switch in the header: **Single Month** vs **Custom Range**.
   * In **Single Month** mode, users inspect an individual accounting period with period-over-period delta indicators.
   * In **Custom Range** mode, users select arbitrary start and end months (e.g. `Jan 2025` to `Oct 2026`) or 1-click presets:
     - `YTD 2026` (Jan 2026 to Oct 2026 - 10 months)
     - `Full 2025` (Jan 2025 to Dec 2025 - 12 months)
     - `L6M` (May 2026 to Oct 2026 - 6 months)
     - `L3M` (Aug 2026 to Oct 2026 - 3 months)
     - `All (22M)` (Jan 2025 to Oct 2026 - 22 continuous months)

2. **Interim Period Exclusion Rule**:
   * Corporate files contain an interim snapshot `Jan 26 MTD` (Jan 1–18, 2026) alongside the full month `Jan 26` (Jan 1–31, 2026).
   * Range resolution queries in `routes/api.py` automatically prune `Jan 26 MTD` from multi-month intervals, eliminating double counting of January metrics.

3. **Cumulative Aggregation & Re-Weighted KPI Engine**:
   * Backend endpoint `/api/scorecard-data` accepts `start_period_id` and `end_period_id`.
   * Groups rows across the selected window by `location_id` into cumulative store summaries.
   * Rates and averages are properly re-weighted on cumulative totals rather than averaging monthly percentages:
     - Cumulative ASP = `total_revenue / total_sales_volume`
     - Cumulative Conversion Rate = `total_sales_volume / total_foot_traffic`
     - Cumulative CPO Attach Rate = `total_cpo_units / total_sales_volume`
     - Cumulative Repair Attach Rate = `(oow_repairs + insurance_repairs) / total_sales_volume`
   * Cumulative Network & Portfolio benchmarks dynamically scale across all selected months.
   * Store Performance Leaderboard re-ranks the franchise network based on cumulative performance over the chosen timeframe.
   * `/api/export-csv` generates multi-month cumulative CSV downloads with proper range header tags.

---

## 11. January 2026 Foot Traffic Recovery & Retrospective Data Audit (November 7, 2026)

1. **Recovery of January 2026 Foot Traffic & Conversion Rates**:
   * **Root Cause**: Corporate completely omitted the Traffic section from the `Jan 26` tab due to a Week 2 sensor outage.
   * **Discovery & Fix**: Identified that the finalized January 2026 foot traffic was recorded store-by-store in sheet `Feb 26` Column 7 (`Total Traffic MOM`).
   * **Execution**: Executed `scripts/backfill_jan_traffic.py`, backfilling **30,486 visits** across 27 franchise stores and recomputing `conversion_rate_pct` and `foot_traffic_daily_avg`.

2. **Data Spot-Check Audit vs Master Workbook**:
   * Executed `scripts/spot_check_workbook_data.py` randomly sampling across multiple periods (`Oct 26 MTD`, `Aug 26`, `May 26`, `Mar 26`, `Dec 2025`, `Sept 2025`).
   * Gross Revenue matched to the exact penny across 100% of sampled stores.
   * Total Sales Volume and CPO Units matched 100%.
   * Foot Traffic matched 100% against corporate MTD actuals.
   * Total Activations strictly followed the codified `Total = New + Migrations` rule, correctly reconciling corporate formula discrepancies.

---

## 12. Ingestion of November 2026 Scorecard & October 2026 Finalization (November 20, 2026)

1. **Ingested Workbook**:
   * `Franchise Scorecard - Nov 26 EOD 11-15-26.xlsx`
   * Extracted 588 store records across 15 monthly sheets.

2. **Key Sheets Ingested**:
   * `Nov 26 MTD` (2026-11-01 to 2026-11-15): 89 stores, corporate totals $1,851,298.00 Gross Revenue, 8,547 Sales, 69,868 Traffic.
   * `Oct 26` (2026-10-01 to 2026-10-31, Full Month Finalized): 78 stores, corporate totals $3,491,877.00 Gross Revenue, 15,997 Sales, 133,612 Traffic. Replaces interim snapshot `Oct 26 MTD`.

3. **Auto-Provisioning of 9 New Store Locations**:
   * Expanded active store directory from 85 to **94 locations**:
     - #110 Bayshore
     - #227 Galaries des Sources
     - #201 Les Prom Gatineau
     - #213 Les Rivieres
     - #158 Markville Mall
     - #140 Oshawa Centre
     - #155 Pickering Town Centre
     - #132 Rideau Centre
     - #106 Yonge & Eglinton

4. **ETL Parser Enhancements (`ingest_scorecard.py`)**:
   * **Shortened Column Headers**: Added regex pattern support for corporate abbreviations introduced in November:
     - `Total GrRev MTD`, `Sales Vol`, `Traffic Vol`, `New Act MTD`, `CPO Vol MTD`, `WI Repairs`, `Part/Ins Vol`, `Part/Ins Rev`, `Acc Vol MTD`, `Acc Rev MTD`, `Pro Bundle MTD`, `Trd-ins MTD`.
   * **Dynamic Multi-Row Date Discovery**: Upgraded date scanning to check rows 1–5 to reliably capture cutoff dates (e.g., Nov 15).
   * **Jan 26 Historical Protection**: Guarded backfilled January 2026 foot traffic (30,486 visits) so standard zero-traffic parsing does not overwrite validated historical figures.
   * **Batch Upserting**: Implemented 50-record batch chunking to avoid HTTP payload limits when syncing with Supabase.

5. **Interim Snapshot Pruning (`Oct 26 MTD`)**:
   * Updated `routes/dashboard.py` and `routes/api.py` to prune `Oct 26 MTD` (the 25-day interim) from `periods_asc` and multi-month range aggregations now that full month `Oct 26` is available.

6. **Spot-Check Validation Audit**:
   * Verified store-level and network-level metrics across `Nov 26 MTD` and `Oct 26` against raw Excel cells:
     - 100% exact match across Gross Revenue, Sales Volume, Foot Traffic, Activations (New + Migrations), CPO Units/Revenue, Repairs, and Accessories.
     - `activations_total == activations_new + activations_migrations` holds 100% true across all stores.

7. **Embedded YoY Historical Baseline Recovery (`Nov 25`, `Oct 2025`, `Sept 2025`)**:
   * **Root Cause of `-- 0%` YoY Card**: The dashboard computes Growth Velocity by querying `monthly_kpis` for the matching prior-year month (`Nov 25`). Because ancient 2025 static sheets only held 28 legacy franchise stores, Aberdeen Mall (#826) and 60 other stores lacked rows in `monthly_kpis` for `Nov 25`. Their 2025 baseline figures were embedded inside the YoY columns of sheet `Nov 26 MTD` ($16,818 Revenue, 63 Sales, 989 Traffic, etc.).
   * **Resolution**: Built `scripts/ingest_embedded_yoy.py` extracting all 2025 YoY columns across `Sept 26`, `Oct 26`, and `Nov 26 MTD` into `monthly_kpis` (206 total store records).
   * **Result**: Aberdeen Mall now displays **+$35,017 (+208.2%)** YoY Gross Revenue growth, **+1700%** Activations, **+138.9%** CPO, and **-8.6%** Traffic, matching Excel cells exactly.

---

## 13. Location Selector Sorting & Full Accessories & Bundles Historical Timeline (November 20, 2026)

1. **Location Selector Dynamic Sorting (Store # vs Name A–Z)**:
   * Added interactive toggle pill inside the Store Multiselect dropdown: `[# Store]` and `[Name A–Z]`.
   * Implemented `sortStoreCheckboxes(sortBy)` in `static/js/dashboard.js`, sorting `.store-checkbox-item` DOM nodes instantly with zero latency or network requests while preserving checkmark states.

2. **Full Historical Ingestion for Accessories & Bundles (2025 & 2026)**:
   * Built and executed `scripts/backfill_2025_accessories.py`, backfilling **259 store records** across `Jan 2025` through `Aug 2025` from the corporate sheets' YoY accessory and protection bundle columns.
   * Together with `Sept 2025` through `Nov 26 MTD`, the system now provides a continuous **23-month complete timeline** for Accessory Revenue (\$), Units Sold, and Protection Bundles.

3. **Tab 5 (Accessories & Bundles) Historical Trend Charts**:
   * Added two dual-mode interactive Chart.js visualizations in Tab 5:
     - **Monthly Accessories Historical Trend**: Bar chart (Revenue \$) with secondary line axis (Units Sold) in 14-Mo Trend mode, and YoY comparative overlay (2025 vs 2026).
     - **Protection Bundles Historical Trend**: Bar chart of AppleCare and warranty plan sales volume with YoY comparative overlay.
   * Added MoM and YoY delta badges (`#badge-acc-mom`, `#badge-acc-yoy`, `#badge-bundles-mom`, `#badge-bundles-yoy`).

4. **Expanded Future Spot-Check Audits**:
   * `scripts/spot_check_nov_data.py` now asserts 10 metrics for prior-year baselines, strictly checking Accessory Volume, Accessory Revenue, and Protection Bundles alongside Revenue, Sales, Traffic, Activations, CPO, and Repairs.
   * Total 100% pass rate achieved across all current actuals and prior-year baselines.

---

## 14. Current Environment State & Verification Commands

### Database Snapshot (Amjzomlovbuwjneqnumv):
* **Locations**: 94 active stores (85 original + 9 auto-provisioned in Nov).
* **Periods**: 26 periods (23 active non-interim months from `Jan 2025` to `Nov 26` finalized, with `Jan 26 MTD`, `Oct 26 MTD`, and `Nov 26 MTD` automatically pruned from range/trend queries).
* **Monthly KPIs**: ~1,290 records with complete 23-month continuity across Revenue, Sales, Traffic, Activations, CPO, Repairs, Accessories, and Bundles.

---

## 15. Finalized November 2026 Month End Ingestion (December 3, 2026)

1. **Ingested Workbook**:
   * `Franchise Scorecard - Nov 26 Month End.xlsx`
   * Extracted 588 store records across 15 monthly sheets; upserted finalized **`Nov 26`** (`2026-11-01` to `2026-11-30`, `FULL_MONTH`, **89 stores**):
     - Gross Revenue: **\$6,162,472.87** (Excel Row 4 Total: \$6,162,473.00)
     - Sales Volume: **21,922**
     - Foot Traffic: **171,067**
     - Activations: **4,222 New + 938 Migrations = 5,160 Total**
     - CPO: **5,778 units / \$4,074,519.62**
     - Repairs: **7,888 OOW (\$1,156,500.80) + 2,411 Insurance (\$529,035.62)**
     - Accessories & Bundles: **7,955 units (\$471,221.40) / 1,730 Protection Bundles**
   * Re-synced embedded `Nov 25` YoY baselines from `Nov 26` via `scripts/ingest_embedded_yoy.py` (89 stores, \$5,948,409.88 revenue).

2. **Generic Interim MTD Pruning (`prune_interim_periods`)**:
   * Replaced hardcoded `Jan 26 MTD` / `Oct 26 MTD` filters in `routes/api.py` (including `/api/scorecard-data`, `/api/monthly-trend`, and `/api/export-csv`) and `routes/dashboard.py` with dynamic pruning: any `<Period> MTD` snapshot is automatically excluded whenever finalized `<Period>` exists (`Jan 26 MTD`, `Oct 26 MTD`, and `Nov 26 MTD`).

3. **Spot-Check Validation Audit (`scripts/spot_check_nov_data.py`)**:
   * `Nov 26` Current Actuals: **135/135 (100.0%) Passed** across 9 sampled stores.
   * `Oct 26` Current Actuals: **84/84 (100.0%) Passed** across 6 sampled stores.
   * `Nov 25` YoY Baseline (from `Nov 26`): **60/60 (100.0%) Passed** across 6 sampled stores.
   * `Oct 2025` YoY Baseline (from `Oct 26`): **50/50 (100.0%) Passed** across 5 sampled stores.
   * Confirmed `Jan 26` backfilled foot traffic (**30,486 visits**) remained intact.

### Key Operational Scripts:
* `python scripts/test_dashboard_e2e.py`: Full 16-check E2E API/RBAC/CSV/period-alignment test suite (16/16 passing).
* `python scripts/spot_check_nov_data.py`: Full audit across current actuals and YoY baselines (100% match).
* `python scripts/ingest_embedded_yoy.py`: Extracts and syncs embedded YoY columns from current-year sheets.
* `python scripts/backfill_2025_accessories.py`: Restores 2025 historical merchandise data from sheet columns.
* `python ingest_scorecard.py --file <path>`: Standard production ingestion engine.

---

## 16. Growth Velocity Period Alignment & E2E Test Suite (December 3, 2026)

1. **Growth Velocity Period Alignment Fix (`routes/api.py` & `static/js/dashboard.js`)**:
   * **Root Cause**: Selecting an earlier period (e.g. `Oct 26`) updated the top KPI cards, but the **Growth Velocity (MoM & YoY)** section still displayed the latest period (`Nov 26`) because `loadMonthlyTrends()` did not pass `period_id` and `get_monthly_trend()` hardcoded `curr = trend_list[-1]`.
   * **Fix**: Passed active `period_id` (or `period-end-select` in Custom Range mode) from `loadDashboardData()` to `/api/monthly-trend`, resolved `curr_idx` dynamically in `get_monthly_trend()` (with year-month fallback for interim `MTD` snapshots), guarded `calc_delta()` against `None`, and reset matrix header labels in `renderExecutiveGrowthMatrix()`.

2. **Comprehensive E2E Test Suite (`scripts/test_dashboard_e2e.py`)**:
   * Created and committed a 16-check Flask `test_client()` suite (**16/16 passing**) validating:
     - Unauthenticated `/login` redirects & UI controls (`btn-sort-store-num`, Tab 5 charts)
     - Growth Velocity period alignment (`Oct 26` vs `Nov 26`), `Jan 2025` no-baseline edge case, `Oct 26 MTD` interim fallback, and `Jan 26` traffic preservation (`30,486`)
     - Custom Ranges (`YTD 2026` = 11M, `Full 2025` = 12M, `L3M` = 3M, reversed range, `All` = 23M) and re-weighted cumulative rate invariants (`ASP`, `Conversion Rate`, `Total Activations = New + Mig`)
     - 12-month YoY calendar completeness (all 12 `2025` months w/ Accessories + 11 `2026` months)
     - Multi-store, new store (`#110 Bayshore`), empty/malformed UUID safety, `/api/weekly-trend`, CSV export revenue parity, and Store Manager / Franchise Owner RBAC.

### Deployment:
* **Repository**: [https://github.com/mrvenom1989-code/Franchise-Scorecard-KPIs-.git](https://github.com/mrvenom1989-code/Franchise-Scorecard-KPIs-.git)
* **Production URL**: [https://franchise-scorecard-kp-is-drab.vercel.app/](https://franchise-scorecard-kp-is-drab.vercel.app/)
* **Latest Commits**:
  - `e4b4943`: Add delegated Scorecard Import Access permission (`can_import`) in Admin UI and RBAC
  - `87209a1`: Extract all MTD projected metrics, add MTD Actual vs Projected EOM toggle, and paginate PostgREST queries past 1,000 rows
  - `a94d43e`: Add automated Google Sheet export, ingestion, validation, and `/admin` 1-click GitHub Actions sync
  - `0152f51`: Ingest `Dec 26 MTD` (`2026-12-01` to `2026-12-06`) and `Dec 2025` YoY baselines, update audit and E2E suite
  - `f7a3a9f`: Ingest finalized `Nov 26` Month End scorecard, dynamic MTD pruning, and 100% YoY/actuals audit
  - `2f6a7d4`: Align Growth Velocity MoM and YoY comparisons with selected `period_id`
  - `e890af1`: Add comprehensive E2E dashboard test suite (`scripts/test_dashboard_e2e.py`)

---

## 17. December 2026 MTD Ingestion & Automated Google Sheet Sync (December 8, 2026)

1. **`Dec 26 MTD` & `Dec 2025` YoY Baseline Ingestion (`0152f51`)**:
   * Ingested `Franchise Scorecard - Week ending EOD 12-06-26.xlsx` adding period `Dec 26 MTD` (`2026-12-01` to `2026-12-06`, `MTD`).
   * Updated `scripts/ingest_embedded_yoy.py` to sync `Dec 2025` embedded YoY baselines across the network, and updated `scripts/spot_check_nov_data.py` and `scripts/test_dashboard_e2e.py`.

2. **1-Click GitHub Actions Scorecard Sync (`a94d43e`)**:
   * Added `.github/workflows/sync_scorecard.yml` (`workflow_dispatch` accepting optional `sheet_url`, `folder_id`, and `triggered_by`), `scripts/sync_google_sheet.py`, and `scripts/validate_ingestion.py`.
   * Added `/admin/sync-google-sheet`, `/admin/upload-scorecard`, and `/admin/sync-status` in `routes/admin.py` with Admin UI controls in `templates/admin.html` so authorized users can trigger and monitor Google Sheet / Drive syncs directly from the dashboard.
   * Configured workflow secrets in GitHub (`GOOGLE_CREDENTIALS_JSON`, `SUPABASE_URL`, `SUPABASE_KEY`) and `GITHUB_TOKEN` / `GITHUB_REPO` for `workflow_dispatch`.

---

## 18. MTD Actuals + Automatic Growth Velocity Projected EOM & PostgREST Pagination (December 9, 2026)

1. **MTD Projected EOM Presentation**:
   * Updated `ingest_scorecard.py` (`87209a1`) to extract 16 `Proj`-prefixed MTD run-rate metrics (traffic, gross revenue, sales volume, activations total/new, CPO units/revenue, trade-ins, accessories volume/revenue, protection bundles, OOW & insurance repairs volume/revenue) into `monthly_kpis.raw_extended_metrics['projected']`.
   * Updated `routes/api.py` (`/api/scorecard-data`, `/api/monthly-trend`, `/api/export-csv`), `templates/dashboard.html`, and `static/js/dashboard.js` so that on `MTD` periods:
     - **Top KPI cards** (and detail tabs) always display **MTD Actual** numbers, with **Projected** run-rate values shown in small subtext underneath (`Projected: $...`, `| Proj: ...`, `| Proj Trf: ...`).
     - **Growth Velocity (YoY & MoM)** (including `Revenue YoY` and `Activations YoY` header badges) automatically displays **Projected EOM** data with a clean `Projected` pill next to the Growth Velocity heading (`#matrix-projected-pill`), keeping MoM and YoY comparisons against full prior months apples-to-apples without a manual toggle.

2. **PostgREST 1,000-Row Pagination Fix (`87209a1`)**:
   * Paginated `monthly_kpis` queries in `routes/api.py` so datasets exceeding PostgREST's 1,000-row default limit (currently **1,328** rows across **27** periods and **94** locations) are never silently truncated.

---

## 19. Delegated Scorecard Import Access (`can_import`) (December 9, 2026)

1. **Supabase `app_metadata`-Backed Permission (`e4b4943`)**:
   * Added `import_access_required` decorator and `can_import` session flag in `routes/auth.py`, backed by Supabase Auth `app_metadata.can_import` (zero SQL schema migration, tamper-proof, checked live on request).
   * Added `get_auth_import_map()`, `set_user_import_access()`, and `/admin/import` in `routes/admin.py`; gated `/admin/upload-scorecard`, `/admin/sync-google-sheet`, and `/admin/sync-status` with `@import_access_required`.
   * Updated `templates/admin.html` (added `Import Access` table column and `can_import` checkboxes in Create/Edit User modals for `super_admin`) and `templates/base.html` (added `Import Scorecard` navbar link for non-admin `can_import` users).
   * Granted `can_import: true` to `ruchir.patel@gmail.com` (`admin`).
   * Verified with `scripts/test_dashboard_e2e.py` (**16 passed, 0 failed**) and live Vercel `/login` check (**HTTP 200**).





