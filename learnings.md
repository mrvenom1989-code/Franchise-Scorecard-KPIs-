# Project Learnings: Mobile Klinik Franchise Scorecard & Operations Dashboard

This document records architectural insights, data anomalies, API quirks, and technical solutions discovered during the design, ingestion, and deployment of the Mobile Klinik Franchise Scorecard application.

---

## 1. Excel Data Normalization & Ingestion Quirks

### Sensor Outages & Weekly Fallback Logic
*   **The Issue**: On the `Jan 26 MTD` sheet of `Franchise Scorecard KPIs - WoW ending 01-18-26.xlsx`, corporate completely omitted the foot traffic column (leaving it as 0). Consequently, conversion rate formulas evaluated to 0%.
*   **Root Cause**: In the `WOW Traffic` sheet, corporate explicitly noted `"System Data Error This Week"` for Week 2 of January (`2026-01-12` was marked `NA`), indicating a network failure in their door counters. Because the month was incomplete, corporate omitted foot traffic from the MTD summary sheet.
*   **Solution**: In `ingest_scorecard.py`, we implemented an automated weekly fallback: if `foot_traffic_total == 0` for any period, the parser checks `WOW Traffic`, filters by the period's date range, and aggregates all recorded weekly door visits (recovering **3,111 door visits** for Week 1).
*   **UI Insight**: When conversion rates exceed 100% due to partial foot traffic logging (18 days of closed sales vs. 7 days of captured traffic), the UI must display a clear explanatory badge (`⚠️ Corporate sensor outage in Week 2. Showing Week 1 traffic`) rather than letting users assume the calculation is flawed.

### Corporate Workbook Date Typos
*   **The Issue**: In the weekly time series sheets (`WOW Traffic`, `WOW Activation`, `WOW CPO Volume`, `WOW WI Repair Volume`), column headers for December 22 and December 29 were erroneously typed as `2026-12-22` and `2026-12-29` instead of `2025-12-22` and `2025-12-29`.
*   **Impact**: When inserted into PostgreSQL, December 2025 sorted *after* January 2026, breaking chronological weekly trend lines.
*   **Solution**: Added automatic date normalization in `parse_wow_sheet()`:
    ```python
    if d.year == 2026 and d.month == 12:
        d = date(2025, 12, d.day)
    ```
    This guarantees that historical December data is strictly ordered before January 2026.

### Dynamic Sheet Discovery for Overlapping Monthly Files
*   **The Issue**: Initial scripts hardcoded sheet names `['Jan 26 MTD', 'Dec 2025 ', 'Nov 25', ...]`. Subsequent monthly files (e.g. February, March) with new sheet names would have been ignored.
*   **Solution**: Replaced hardcoded sheet lists with dynamic inspection: any sheet not prefixed with `WOW` or `Cover` is dynamically parsed and validated for store numbers and scorecard metrics, ensuring future overlapping scorecards are ingested seamlessly without code changes.

### Cell Cleaning & Formula Error Suppression
*   Excel exports frequently contain `#DIV/0!`, `#VALUE!`, `#N/A`, currency symbols (`$`), commas, and trailing percentages.
*   `clean_num(val, default=0.0)` sanitizes raw cell data into strict Python `float` or `int` types, replacing Excel formula errors with 0.0 to prevent database type violations.

---

## 2. PostgreSQL & PostgREST / Supabase Patterns

### UUID Type-Casting & Empty Filter Pitfalls
*   **The Issue**: When users clicked "Clear" in the multi-select location dropdown, the frontend previously passed `location_id=none` to the API. PostgREST attempted to execute `.in_('location_id', ['none'])`, resulting in PostgreSQL error `22P02: invalid input syntax for type uuid: "none"` (HTTP 500).
*   **Solution**:
    1.  Implemented `is_valid_uuid(val)` in `routes/api.py` to ensure only syntactically valid UUID strings reach the database layer.
    2.  Explicitly handled `requested_location_id in ['none', 'empty']` at the top of route handlers, returning clean empty structures (`count: 0`, `store_rows: []`, `summary: {}`) without querying Postgres.

### Composite Unique Constraints on Batch Upserts
*   Both `monthly_kpis` and `weekly_kpis` use composite keys for idempotency:
    *   `monthly_kpis`: `(location_id, period_id)`
    *   `weekly_kpis`: `(location_id, week_end_date, metric_type)`
*   When executing Supabase `.upsert()`, always pass `on_conflict="location_id,period_id"` or `on_conflict="location_id,week_end_date,metric_type"` to prevent constraint violation errors on re-ingestion.

### Supabase Auth Admin API for Password Updates
*   In administrative workflows, resetting team member credentials should bypass email confirmation links:
    ```python
    supabase.auth.admin.update_user_by_id(user_id, {"password": new_password})
    ```
    This updates the user's password directly in `auth.users` while preserving their identity and session integrity.

---

## 3. Multi-Tenant Role-Based Access Control (RBAC)

### The Super Admin Role Check Trap
*   **The Bug**: A decorator written as:
    ```python
    if user_role not in allowed_roles and 'super_admin' not in allowed_roles:
        return redirect(url_for('dashboard.index'))
    ```
    If `user_role == 'super_admin'` and an endpoint only specifies `@roles_required('admin')`, both conditions evaluate to `True`, inadvertently blocking the Super Administrator!
*   **The Fix**: Always explicitly exempt the highest administrative tier:
    ```python
    if user_role != 'super_admin' and user_role not in allowed_roles:
        return redirect(url_for('dashboard.index'))
    ```

### Scoped Hierarchical User Administration
*   Franchise Owners (`admin` role) need to manage store managers and staff within their licensed territory without possessing platform-wide administrative powers.
*   Enforced rules in `routes/admin.py`:
    1.  Franchise Owners can only assign roles: `store_manager`, `accountant`, or `staff`.
    2.  Franchise Owners cannot edit Super Admins or other Franchise Owners.
    3.  Store assignments are validated against the current owner's permitted stores: attempting to assign an unauthorized store number is rejected.
    4.  Tracking `created_by` in `user_profiles` allows owners to view team members they created even before store assignments are finalized.

---

## 4. Chart.js & Frontend Visualization Engineering

### Hidden Tab Canvas Initialization Bug
*   **The Issue**: Chart.js canvases located inside tab panels with `display: none` initialize with `0px` height and width. When the user switches to that tab, charts appear squished or fail to render.
*   **Solution**: In `switchTab()`, after activating the tab panel, a delayed tick triggers:
    ```javascript
    setTimeout(() => {
      Object.values(charts).forEach(c => {
        if (c && c.resize) {
          c.resize();
          if (c.update) c.update("none");
        }
      });
    }, 40);
    ```
    This guarantees full-resolution rendering upon tab visibility.

### Multi-Store Benchmark Radar Distortion
*   **The Issue**: In `renderBenchmarkRadarChart`, comparing the user's aggregate revenue ($1,150,000 across 28 stores) directly to a single store's regional average ($41,000) generated a 3,600% spike, breaking the radar polygon scale.
*   **Solution**: Normalize aggregate figures by the number of selected stores (`s.gross_revenue_actual / storeCnt`) before computing the regional benchmark ratio. This ensures the radar comparison is statistically sound whether 1 store or 28 stores are selected.

### ChartDataLabels Plugin Integration
*   To avoid visual clutter while displaying point labels:
    *   Suppress 0 or empty values: `formatter: v => v > 0 ? formatCompactCurrency(v) : ""`
    *   Add layout padding (`layout: { padding: { top: 25 } }`) to prevent labels on tall bars from being clipped by the canvas bounding box.

---

## 5. CSS Stacking Context & Stacking Order

### The Backdrop-Filter Stacking Context Collision
*   **The Issue**: The store multi-select dropdown menu was rendered behind the Gross Revenue KPI card.
*   **Root Cause**:
    1.  `.kpi-card` had `position: relative`, placing it in a positioned stacking context.
    2.  `backdrop-filter: blur(...)` on glass cards creates an isolated stacking context in Chromium and WebKit.
    3.  The toolbar (`.control-bar`) had default `position: static`, so all child elements overflowing out of the toolbar were layered underneath positioned elements lower in the DOM.
*   **Solution**:
    1.  Set `.control-bar { position: relative; z-index: 900; }`.
    2.  Set `.store-multiselect-wrapper { position: relative; z-index: 920; }`.
    3.  Set `#store-dropdown-menu { position: absolute; z-index: 9999 !important; background: rgba(15, 23, 42, 0.98); }`.
    This guarantees that the dropdown menu floats on top of all cards, navigation bars, and charts across every browser.

---

## 6. Serverless Payload Limits & Corporate Scorecard Normalization

### Vercel Serverless Function Limits (413 Payload Too Large & Timeouts)
*   **The Issue**: Uploading the October master scorecard (`Copy of Franchise Scorecard - Oct MTD EOD - 10-25-26.xlsx`, 5.2 MB) through the web admin portal triggered `413 FUNCTION_PAYLOAD_TOO_LARGE`.
*   **Root Cause**: Vercel enforces a hard, unconfigurable **4.5 MB request body limit** on all HTTP requests to serverless functions. Furthermore, even if bypassed via storage streaming, parsing 14-sheet master workbooks exceeds Vercel's 10–15s function timeout.
*   **Architectural Resolution**: Adopted the **Hybrid Architecture**: dashboard queries and user management run on Vercel Serverless, while heavy corporate scorecard batch ingestion runs via deterministic CLI tools (`ingest_scorecard.py`) directly targeting Supabase PostgreSQL.

### Corporate Store Notation Normalization (F-Prefix & Float Types)
*   **The Issue**: Corporate's newer master exports changed store identifiers from pure integers (`333`) to 4-character codes with regional digit duplication (e.g., `'F3333'` for Store #333, `'F3326'` for Store #326, `'F8824'` for Store #824, `'F4401'` for Store #401), and in older sheets loaded numbers as floats (`826.0`). Previous parsing scripts discarded these rows via strict `.isdigit()` checks.
*   **Solution**: Implemented `extract_store_num()`:
    1.  Casts floats/ints to integers directly.
    2.  Strips leading franchise/corporate letter prefixes (`F`, `C`).
    3.  Strips decimal fractions (`826.0` $\rightarrow$ `826`).
    4.  Extracts the 3-digit store number when the first two digits repeat the region prefix (`len == 4 and s[0] == s[1]`).

### Dynamic Location Auto-Provisioning & Region Check Constraints
*   **The Issue**: When network expansion adds new stores (e.g. Spruce Grove, Southgate, Polo Park, Shoppers Mall, Metrotown, WEM), unmapped stores were previously dropped during ingestion. Attempting to insert them with raw sheet values (`ON`, `BC`, `W1`, `Ex`) violated PostgreSQL's check constraint: `CHECK (region IN ('EAST', 'WEST'))`.
*   **Solution**: 
    1.  Added automated location provisioning during monthly KPI ingestion.
    2.  Added `normalize_region()` to map Canadian provinces (`BC`, `AB`, `SK`, `MB` $\rightarrow$ `WEST`; `ON`, `QC`, `NB`, `NS`, `NL` $\rightarrow$ `EAST`) and corporate tier prefixes (`W*` $\rightarrow$ `WEST`; `E*` $\rightarrow$ `EAST`), ensuring 100% compliance with database integrity constraints.

### Uncoupled Category Headers vs. Direct Metric Row Matching
*   **The Issue**: In newer sheets (e.g., `Sept 26`, `Oct 26 MTD`), corporate merged or omitted the top category row (row 4 had blank cells or merged `'Traffic'` across columns 3–27). Strict composite queries searching for `['all revenue', 'mtd', 'gross revenue']` and `['all activations', 'mtd', 'total activation transactions']` failed to find a match, causing Gross Revenue, Sales Volume, and Activations to evaluate to `0` in the database.
*   **Solution**: Upgraded `get_val()` to inspect row 8's metric labels directly with multi-pattern fallback matching and negative keyword filters (e.g., matching `['total gross revenue mtd', 'gross revenue mtd']` while excluding `['projected', 'mom total', 'yoy total']`), restoring complete data extraction across all historical and current scorecard formats.

---

## 7. Forensic Data Quality & The Name-First Resolution Architecture

### Corporate Column Misalignment (The Sept 26 1-Row Copy-Paste Shift)
*   **The Bug**: In the `Sept 26` tab of corporate master workbooks, corporate analysts accidentally shifted Column A (`MK Store #`) down by 1 row across 17 consecutive stores.
    *   Row 30: Location was `Landsdowne`, but Column A contained `F3326` (Store #326, Lethbridge).
    *   Row 31: Location was `Lethbridge`, but Column A contained `F1136` (Store #136, Limeridge Mall).
    *   Row 32: Location was `Limeridge Mall`, but Column A contained `F1153` (Store #153, Mapleview Centre).
*   **Impact on Prior Ingestion Logic**: Because previous ingestion scripts treated Column A (`MK Store #`) as the sole authoritative foreign key:
    *   Row 30 (`Landsdowne`, Revenue: **$75,035**, Repairs: **98**) was ingested as **Mobile Klinik Lethbridge (#326)**.
    *   Row 31 (`Lethbridge`, Revenue: **$171,113**, Repairs: **391**) was ingested as **Mobile Klinik Limeridge Mall (#136)**.
    *   On the dashboard, selecting Lethbridge for September 2026 displayed Landsdowne's $75,035 revenue and 98 repairs instead of Lethbridge's true $171,113 revenue and 391 repairs.
*   **The Long-Term Architectural Solution (Name-First Location Resolution)**:
    1.  **Location Name as Primary Identity**: In retail franchise operations, location names (e.g., "Lethbridge", "Landsdowne", "Market Mall") are human-verified and immune to numeric column-shift errors.
    2.  **Normalized Name Indexing**: `normalize_store_name()` strips punctuation, parenthetical qualifiers (e.g. `(Oct 17)`), and corporate prefixes (`Mobile Klinik`, `Frchs-`), mapping them to canonical DB locations.
    3.  **Automatic Discrepancy Reconciliation**: If a row's Location Name matches a known store but the Excel store number disagrees, the ingestion engine logs an audit warning (`[RECONCILED] Sheet '{sheet}' row '{name}': Excel has code '{code}' (#{raw_num}), but canonical store is #{canon_num}`) and routes the data to the correct canonical store.
    4.  **Fallback & Auto-Provisioning**: Unmatched names fall back to numeric store matching, and brand-new stores are automatically provisioned with province-to-region constraint mapping.

---

## 8. Authentication & Session Engineering

### Browser 4KB Cookie Overflow from Store Expansion
*   **The Issue**: After ingesting the October scorecard, Super Admin login suddenly stopped working (submitting credentials redirected back to `/login` without logging in or displaying errors).
*   **Root Cause**:
    1.  The October scorecard expanded the store network from 40 to **85 locations**.
    2.  `routes/auth.py` was storing full dictionaries for all 85 stores in `session['user']['locations']`.
    3.  Because Flask uses client-side signed cookies by default, the serialized session cookie expanded to **5,511 bytes**.
    4.  Under RFC 6265, web browsers (Chrome, Edge, Firefox, Safari) silently reject any HTTP cookie exceeding **4,096 bytes**. The browser dropped the cookie upon redirect, causing Flask's `@login_required` to view the session as empty and loop back to the login screen.
*   **Solution**:
    1.  Slimmed down `session['user']` to store only essential identity fields (`id`, `email`, `role`, `organization_name`, and compact `location_ids`), reducing the cookie size from 5,511 bytes to **258 bytes**.
    2.  Shifted location list loading to dynamic, on-demand database queries inside `routes/dashboard.py` and `routes/admin.py`, guaranteeing that the application scales safely to hundreds of stores without ever approaching browser cookie boundaries.

### `next` URL Parameter Sanitization & Open Redirect Shield
*   **The Issue**: Clicking "Sign In to Scorecard" from the public landing page redirected users to `/login?next=https://franchise-scorecard-kp-is-drab.vercel.app/`. Upon submitting credentials, users were redirected back to the login page or encountered redirect loop errors.
*   **Root Cause**: When `next` is passed as an absolute URL (`https://...`), naive URL validation that checks `is_safe_url()` or assumes relative paths can either reject valid internal redirections or create Open Redirect attack vectors if untrusted external URLs are passed. Additionally, if `next` was set to `/login` or contained `/login`, the application entered an infinite login loop.
*   **Solution**:
    1.  Used `urllib.parse.urlparse` to inspect `next_url`. If netloc matches the current request host or is empty, extract the path, query, and fragment as a clean relative URL.
    2.  Explicitly blocked any redirect target that begins with or equals `/login` or `/logout`, falling back unconditionally to `url_for('dashboard.index')`.
    3.  Rejected any external or mismatching netlocs to protect against phishing and open-redirect exploits.

---

## 9. Reporting Architecture & Metric Relationship Rules

### The Total Activations Invariant (New + Migrations)
*   **The Issue**: When comparing raw Excel numbers against the database, 110 store records showed total activation numbers that differed from the sum of new activations and migrations.
*   **Root Cause**: In corporate's Excel workbooks, column naming and formula implementations varied across monthly accounting periods. In some sheets, `Total Activation Trans MTD (Act + Mig)` actually summed New + Migrations; in other sheets, corporate analysts entered only New Activations into that column and logged Migrations in a separate column without summing them.
*   **Architectural Resolution**:
    1.  **Deterministic Invariant**: Enforced `activations_total = (activations_new or 0) + (activations_migrations or 0)` across all layers (ingestion scripts, database sync, REST API serializers).
    2.  **Database Synchronization**: Executed an automated database sweep updating all 110 legacy records in PostgreSQL to ensure historical consistency.
    3.  **UI Architecture Banner**: Placed an explicit reporting architecture rule banner on the Activations tab (`Total Activations = Total New Activations MTD + Migrations`) to give store managers and accountants complete transparency into the metric definition.

### Chronological Period Sequencing & Snapshot Pruning
*   **The Issue**: Historical period tables contained both `Jan 26 MTD` (an interim snapshot covering Jan 1–18, 2026) and `Jan 26` (the final, complete month covering Jan 1–31, 2026). Including both periods in 14-month historical trend charts caused duplicate January data points and distorted chronological visual flow.
*   **Solution**: In `/api/monthly-trend`, filtered out `Jan 26 MTD` so that historical trend lines strictly reflect finalized calendar months plus the active MTD period (`Oct 26 MTD`).

### Month-over-Month (MoM) and Year-over-Year (YoY) Dynamic Comparison Engine
*   **The Challenge**: Users require instantaneous growth velocity indicators comparing current MTD performance against prior operational baselines.
*   **Implementation**:
    *   **MoM Calculation**: Dynamically compares the active period (e.g. `Oct 26 MTD`) with the immediately preceding accounting period (`Sept 26`), calculating absolute deltas and percentage growth for Revenue, Activations, CPO, Repairs, and Traffic.
    *   **YoY Calculation**: Pairs the active month with the matching month exactly 1 year prior (`Oct 26 MTD` vs `Oct 2025`; `Sept 26` vs `Sept 2025`), providing seasonal benchmarking across a 12-month horizon.
    *   **UI Delta Tags**: Formatted as colored micro-badges (`▲ +X%` green for positive, `▼ -X%` red for negative, and `neutral` for flat) with full tooltip breakdowns showing baseline vs current values.

---

## 10. Multi-Tenant Benchmarking & UI Interactivity Architecture

### Tri-Level Dynamic Benchmarking (Regional, Global Network, Portfolio)
*   **The Challenge**: A single regional baseline is insufficient for multi-store franchise groups who need to measure their performance against:
    1.  Their specific geographic territory (Regional Benchmark).
    2.  The entire national network of 78+ franchise locations (Global Network Benchmark).
    3.  Their own internal store portfolio (User Portfolio Benchmark).
*   **Solution**:
    *   Unified the calculation inside `routes/api.py`, generating `regional_benchmark`, `global_benchmark`, and `portfolio_benchmark` in a single response payload.
    *   Added an interactive button group in the Benchmark card (`Regional`, `Global Network`, `My Stores`, `Compare All`).
    *   In `Compare All` mode, the radar chart plots the user's selected store(s), the Regional Average, and the Global Network Baseline simultaneously on a normalized 100% index scale.

### Top Performer Leaderboard Decoration & Visual Hierarchy
*   **The UX Pattern**: Franchise operators need immediate visual clarity on store performance rankings without manually sorting or scanning tabular numbers.
*   **Implementation**:
    *   Added a dedicated `Rank` column to the Store Performance Leaderboard.
    *   Applied distinct visual badge treatments for the podium positions:
        *   **Rank 1**: `🥇 #1` gold badge, ambient gold row gradient, and gold highlight border.
        *   **Rank 2**: `🥈 #2` silver badge, silver row gradient, and silver highlight border.
        *   **Rank 3**: `🥉 #3` bronze badge, bronze row gradient, and bronze highlight border.
        *   **Rank 4+**: `#4`, `#5`, etc. with clean muted pill badges.

### Clickable KPI Widgets as Primary Navigation Affordances
*   **The UX Pattern**: Dashboard summary cards at the top of an executive view should not be dead ends; they should serve as natural shortcuts to deep-dive analytics.
*   **Implementation**:
    *   Configured top KPI cards with `onclick="switchTab(...)"` to jump directly to the relevant operational tab (Gross Revenue/Volume $\rightarrow$ Benchmarks, Activations $\rightarrow$ Activations, CPO $\rightarrow$ CPO, Repairs $\rightarrow$ Repairs, Conversion $\rightarrow$ Traffic).
    *   Added `.clickable-card` CSS with cursor pointer, hover lift (`transform: translateY(-4px)`), ambient border glow matching the card's accent color, and an animated hover badge indicator (`View Details →`).

### Domain Nomenclature Alignment & Tab Simplification
*   **The Rationale**: Corporate engineering titles frequently use cumbersome administrative phrasing (`Carrier Activations`, `Hardware & CPO Sales`, `Technical & Repairs`).
*   **The Fix**: Streamlined UI terminology to match store operator daily vernacular:
    *   `Carrier Activations` $\rightarrow$ `Activations`
    *   `Hardware & CPO` $\rightarrow$ `CPO`
    *   `Technical & Repairs` $\rightarrow$ `Repairs`
    This reduces mental overhead, saves horizontal tab bar real estate on mobile devices and POS tablets, and keeps visual hierarchy clean and action-oriented.

---

## 11. Year-on-Year (YoY) Visual Analytics & Dual-Mode Horizon Architecture

### The Spatial Disconnect in Multi-Year Historical Timelines & The 2-Dot Floating Segment Trap
*   **The Problem**: In corporate's franchise scorecard system, historical tracking originated in **September 2025**. Corporate files never recorded data for January through August 2025. When plotting a continuous 14-month timeline, attempting to overlay a prior-year baseline resulted in 12 null values followed by an isolated 2-point dashed yellow segment on the far right (at `Sept 26` and `Oct 26 MTD`). This caused user confusion:
    1.  It looked like a broken line or missing data for Jan–Aug 2026.
    2.  The prior-year baseline numbers (`141` for Sept 2025 and `156` for Oct 2025) were already displayed as actual bars on the far left of the timeline!
*   **The Solution**:
    1.  **Streamlined Timeline Architecture**:
        *   Removed the disconnected 2-point floating baseline from the 14-month continuous timeline view. The timeline view now cleanly renders actual historical volume (`New Activations + Migrations = Total`).
        *   Surfaced exact YoY growth deltas in hover tooltips (`YoY Growth vs Sept 2025: +411.3%`, `YoY Growth vs Oct 2025: +149.4%`) and in the top-right header badges.
    2.  **Dedicated Dual-Mode Horizon**:
        *   Clicking `[YoY (2025 vs 2026)]` switches the canvas to calendar-month alignment, plotting 2025 vs 2026 side-by-side for matching months.
        *   Added a prominent `.chart-info-note` under all charts: *"Corporate scorecard history began in Sept 2025. Prior months (Jan–Aug 2025) were not tracked in corporate files. Toggle to YoY (2025 vs 2026) for side-by-side annual comparison."*

---

## 12. Chart Readability & High-Contrast Visual Engineering

### The "Washed Out / Blended Numbers" Phenomenon on Dark Dashboards
*   **The Issue**: Bare text data labels (`color: "#ffffff"`, `size: 9`) rendered directly over colored bars, lines, or gridlines blend into the visual noise of dark themes (`#0b0f19`), becoming unreadable. Furthermore, line graphs overlapping stacked bar charts (e.g. pink total activation lines over violet new activation bars) cause color clashing.
*   **The Fix**:
    1.  **Glassmorphic Pill Badge Datalabels (`makePillDataLabel`)**:
        *   Every key data point is enclosed in an executive solid pill badge: `backgroundColor: "rgba(15, 23, 42, 0.95)"`, `borderColor: "..."` (1.5px matching metric color), `borderRadius: 6`, `padding: 3px 6px`, and `font: { weight: "800", size: 11 }`.
        *   The dark pill backdrop creates a permanent barrier that blocks out underlying bars and gridlines, guaranteeing 100% legibility on any background.
        *   Configured `layout: { padding: { top: 35 } }` so numbers never clip at the top canvas boundary.
    2.  **Harmonized Tri-Tone Color Palette**:
        *   *Activations*: New Activations (Indigo Blue `#6366f1`), Migrations (Sky Cyan `#0ea5e9`), Total Activations Line (Glowing Amber Gold `#f59e0b`, 3.5px line with `#ffffff` point center).
        *   *Revenue*: Emerald `#10b981` bars with `#34d399` pill badges and `#34d399` Y-axis ticks.
        *   *CPO*: Emerald `#10b981` bars (units) + Electric Cyan `#06b6d4` line (revenue).
        *   *Repairs*: Warm Amber `#f59e0b` (OOW) + Teal `#14b8a6` (Insurance) + Royal Blue `#3b82f6` line (revenue).
        *   *Traffic*: Rose `#f43f5e` (traffic) + Emerald `#10b981` line (conversion rate).
    3.  **Brightened Typography & Axis Scale Ticks**:
        *   Upgraded all X-axis ticks to `#e2e8f0` (Slate 200, weight 600).
        *   Upgraded card subtitles to `#cbd5e1` (weight 500).
        *   Upgraded legend labels to `#e2e8f0` (weight 600).

---

## 14. Custom Month Range Analytics & Multi-Month Aggregation Architecture

### The "Averaging Averages" Fallacy in Financial KPI Aggregation
*   **The Trap**: When aggregating data across multiple months (e.g. 6-month or 12-month views), calculating the range ASP or conversion rate by taking the simple arithmetic mean of the monthly rates (`avg(monthly_asp)`) yields mathematically incorrect figures whenever monthly transaction volumes fluctuate.
*   **The Solution**:
    *   In `routes/api.py`, multi-month queries group raw store rows by `location_id` and sum all extensive (additive) metrics:
        `total_revenue = sum(gross_revenue)`, `total_sales = sum(total_sales)`, `total_traffic = sum(foot_traffic_total)`.
    *   Intensive (rate) metrics are then recomputed from cumulative totals:
        - `cumulative_asp = total_revenue / total_sales`
        - `cumulative_conversion = total_sales / total_traffic`
        - `cumulative_cpo_attach = total_cpo_units / total_sales`
        - `cumulative_repair_attach = total_repairs / total_sales`
    This guarantees that high-volume holiday months (e.g. November/December) correctly exert proportional statistical weight on annual metrics.

### Preventing Duplicate Multi-Month Aggregation with Interim Snapshots (`Jan 26 MTD`)
*   **The Trap**: Corporate workbooks often contain both a partial interim snapshot (e.g. `Jan 26 MTD` covering Jan 1–18, 2026) and a finalized month (e.g. `Jan 26` covering Jan 1–31, 2026). If a date range filter queries all accounting periods where `start_date >= Jan 1` and `end_date <= Oct 31`, PostgreSQL retrieves both records for January, inflating all cumulative KPIs by ~40%.
*   **The Solution**:
    *   In `routes/api.py`, range period resolution explicitly prunes the partial `Jan 26 MTD` record (`id != '6eb86f7f-2b47-4977-b95c-9c765fa80cba'`) whenever evaluating multi-month ranges.
    *   In `routes/dashboard.py`, `periods_asc` passes only standard, non-interim periods to the range dropdowns, ensuring clean chronological boundaries without duplicate months.

### Single vs Custom Range UX Mode Transitions
*   **The UX Pattern**: Executive dashboards frequently force users to choose between granular month-by-month views and high-level date pickers.
*   **The Implementation**:
    *   Designed a top-level mode toggle pill: `[Single Month]` vs `[Custom Range]`.
    *   When switching to `Custom Range`, single-month delta badges ("vs Prior Month") are hidden and replaced by a prominent Range Banner: *"Showing cumulative performance across [X] months ([Start Period] → [End Period])"*.
    *   Included 5 instantaneous preset pills (`YTD 2026`, `Full 2025`, `L6M`, `L3M`, `All (22M)`) that configure the dual dropdowns and trigger real-time asynchronous data fetching with zero page reloads.

---

## 15. Cross-Period Omission Recovery & PostgreSQL Integer Coercion

### The "Omitted MTD / Embedded MOM" Pattern
*   **The Problem**: Sheet `Jan 26` omitted the entire foot traffic section because of an IoT door sensor network outage in Week 2. Standard parsers recorded 0 visits and 0.0% conversion rates for all stores.
*   **The Solution**: When corporate finalized the subsequent month (`Feb 26`), they captured the prior month's reconciled foot traffic in `Total Traffic MOM` (Column 7). By cross-referencing adjacent monthly sheets, missing metrics can be recovered deterministically without guesswork.

### PostgreSQL Explicit Integer Validation
*   **The Gotcha**: Passing float strings (e.g. `"787.0"`) to Postgres `INTEGER` columns raises SQL error `22P02: invalid input syntax for type integer: "787.0"`.
*   **The Rule**: Always coerce numeric values destined for PostgreSQL integer columns using `int(round(float(val)))`.

---

## 16. Corporate Header Mutations & Mid-Month MTD Ingestion (`Nov 26 MTD` & `Oct 26` Finalized)

### Handling Abbreviated Corporate Headers
*   **The Problem**: In mid-month scorecards (such as `Nov 26 MTD`), corporate report authors frequently compress header labels to fit wider sheets on smaller displays, switching from `Total GrRev MTD` to `Total GrRev MTD`, `Total Sales` to `Sales Vol`, `Traffic MTD` to `Traffic Vol`, `All CPO Units MTD` to `CPO Vol MTD`, `Total Insurance Repairs MTD` to `Part/Ins Vol`, and `Total Insurance Rev MTD` to `Part/Ins Rev`.
*   **The Solution**: Standardize header matching by using prioritized lists of regular expression alternatives in `get_val()`:
    ```python
    'sales_volume': get_val(r'^sales vol$|^total sales$', max_col=18),
    'foot_traffic_total': get_val(r'^traffic vol$|^traffic mtd$', max_col=10),
    'cpo_units_actual': get_val(r'^cpo vol mtd$|^all cpo units mtd$'),
    'repairs_insurance_volume': get_val(r'^part/ins vol$|^total insurance repairs mtd$'),
    'repairs_insurance_revenue': get_val(r'^part/ins rev$|^total insurance rev mtd$'),
    ```
    Always bound positional columns with `max_col` or `min_col` guards so MoM and YoY comparison columns with similar keywords are never mistakenly selected.

### Dynamic Date Detection in Scorecard Header Rows
*   **The Problem**: File cutoff dates (e.g., November 15, 2026) are not always found in Row 1. In `Nov 26 MTD`, Row 1 had `1-Nov-26`, Row 3 had `Avg`, and Row 4 had `15-Nov-26`. Scanning only Row 1 resulted in parsing falling back to the end of the month (Nov 30).
*   **The Solution**: Scan all date cells across rows 1 through 5, setting the minimum discovered date as `start_date` and the maximum discovered date as `end_date`.

### Automated Location Provisioning on Network Expansion
*   **The Problem**: As the franchise network expands (e.g. 9 new corporate/franchise stores added in November 2026), hardcoded location dictionaries cause ingestion to drop records with foreign key violations.
*   **The Solution**: Built automated provisioning directly into `ingest_scorecard.py`. When an uncataloged store number or store name is encountered during parsing, it queries Supabase for the highest existing slug or creates a clean slug, derives city and province, assigns default coordinates, and inserts the record into `locations` on the fly before parsing store KPIs.

### Multi-Interim Pruning Pattern (`Jan 26 MTD` & `Oct 26 MTD`)
*   **The Problem**: Multiple interim snapshots can exist in the accounting system simultaneously (e.g. `Jan 26 MTD` for Jan 1–18 and `Oct 26 MTD` for Oct 1–25). When full finalized months exist (`Jan 26` and `Oct 26`), any date range query or multi-month aggregation will double-count performance metrics unless all interim snapshots are systematically pruned.
*   **The Solution**: Maintain an explicit list of interim period identifiers to exclude in `routes/dashboard.py` and `routes/api.py`, or filter out records where `label` ends in `MTD` when a finalized period for the same year-month is present.

### Embedded YoY Baseline Ingestion vs Static Ancient Tabs
*   **The Problem**: When corporate provides a scorecard workbook with historical tabs, the ancient static tabs from the previous year (e.g. `Nov 25`, `Dec 2025`) often only contain an outdated roster (e.g. 28 stores), omitting stores that opened or converted later. However, the current year's sheets (e.g. `Nov 26 MTD`) contain prior-year baseline numbers for all 89 active stores embedded directly in YoY comparison columns (`YoY Total GroRev`, `YoY Sales Vol`, `Traffic Vol YoY`, `YoY CPO Units`, etc.). Relying only on current-period ingestion left 61 stores without prior-year rows in `monthly_kpis`, causing executive YoY velocity cards to display `-- 0%`.
*   **The Solution**: Always extract embedded YoY columns from current-year sheets (`Sept 26`, `Oct 26`, `Nov 26 MTD`) and upsert them into `monthly_kpis` under the corresponding prior-year periods (`Sept 2025`, `Oct 2025`, `Nov 25`). Validation spot-checks must test both current actuals AND prior-year YoY baseline rows.

### Dual-Axis Secondary Charts for Merchandise & Attach Velocity
*   **The Problem**: In retail scorecard operations, merchandise accessories and protection bundles operate on different scales: revenue ranges from thousands of dollars, whereas items sold ranges in dozens or hundreds. Single-axis bar charts compress volume bars to invisibility or flatten revenue scales.
*   **The Solution**: Use a dual-axis (`y` for currency, `y1` for volume) configuration in Chart.js with bar for revenue and line overlay for unit volume. In YoY overlay mode, switch to grouped side-by-side comparative bars (`2025 Prior Year` vs `2026 Current Year`) with dynamic compact currency badges.

---

## 17. Client-Side DOM Sorting for Multi-Select Filters

### Instantaneous Sorting Without State Loss
*   **The Problem**: In multi-select filter dropdowns with 90+ stores, reloading from the server or re-rendering template strings resets the user's checked boxes and requires asynchronous network overhead.
*   **The Solution**: Attach sorting attributes (`data-store-num` and `data-store-name`) directly to list item DOM elements (`<label class="store-checkbox-item">`). In `sortStoreCheckboxes(sortBy)`:
    ```javascript
    const items = Array.from(container.querySelectorAll(".store-checkbox-item"));
    items.sort((a, b) => {
      if (sortBy === "name") {
        return (a.dataset.storeName || "").localeCompare(b.dataset.storeName || "");
      }
      return parseInt(a.dataset.storeNum || 0) - parseInt(b.dataset.storeNum || 0);
    });
    items.forEach(el => container.appendChild(el));
    ```
    Appending existing DOM nodes in-place rearranges the elements instantly with zero latency, zero round-trips, and zero disruption to active checkbox states.

---

## 18. Continuous Merchandise & Protection Plan Baseline Integrity

### Recovering Omitted Historical Columns from Monthly Scorecards
*   **The Problem**: Initial ingestion scripts often focus strictly on primary revenue and activation metrics, leaving secondary categories (accessories and protection plans) hardcoded to 0 for historical baseline periods (`Jan 2025`–`Aug 2025`). When executive dashboards later introduce merchandise tabs, users see blank historical charts even though corporate sheets documented those metrics.
*   **The Solution**: Corporate workbooks preserve prior-year performance in dedicated YoY columns across consecutive monthly sheets:
    - `Jan 26` → `YoY Accessory Volume` (Col 93), `YoY Accessory Revenue` (Col 94), `YoY Protection Bundle` (Col 100)
    - `Feb 26` → Col 88, 89, 95
    - `Mar 26` → Col 86, 87, 93
    - `April 26` → Col 112, 113, 120
    - `May 26` – `Aug 26` → Col 113, 114, 121
    By running a deterministic backfill script (`scripts/backfill_2025_accessories.py`), 259 historical records were restored, establishing an unbroken 23-month timeline across all retail product streams.

---

## 19. Dynamic Interim MTD Pruning & Substring Collision Guards

### Future-Proof Interim Period Pruning (`prune_interim_periods`)
*   **The Problem**: Hardcoding specific interim period exclusions (`Jan 26 MTD`, `Oct 26 MTD`) in multiple endpoints (`/api/scorecard-data`, `/api/monthly-trend`, `/api/export-csv`, and `routes/dashboard.py`) causes newly finalized months (e.g., `Nov 26` alongside `Nov 26 MTD`) to double-count in custom ranges, CSV exports, and trend charts until code is manually patched.
*   **The Solution**: Implemented `prune_interim_periods(periods)` in `routes/api.py` (and matching logic in `routes/dashboard.py`) to exclude any period whose label ends with ` MTD` whenever the corresponding finalized label (`label[:-4].strip()`) exists in the period set.

### Post-Ingestion Embedded YoY Sync Ordering & Audit Substring Traps
*   **The Ingestion Order Rule**: Master workbooks still retain legacy 28-store tabs (`Sept 2025`, `Oct 2025`, `Nov 25`). Running `ingest_scorecard.py` upserts those 28 rows; always run `scripts/ingest_embedded_yoy.py` immediately afterward so embedded YoY baselines from the current-year tabs (`Sept 26`, `Oct 26`, `Nov 26`) remain authoritative across all 89 stores.
*   **Audit Substring Trap**: In validation scripts, matching Excel rows with `str(st_num) in str(val0)` causes false mismatches when one store number is a substring of another code (e.g., `'333'` matching `'F3337'` Medicine Hat Mall instead of `'F3333'` Country Hills, or `'110'` matching `'F1104'` Vaughan Mills instead of `'F1110'` Bayshore). Always match by canonical location name (`short_name`) or exact parsed store integer (`extract_store_num()`), and take the first matching column header (`if key not in col_idx`) so MoM/YoY duplicate headers (e.g., `Sales Vol` at Col 10 and Col 15) do not overwrite MTD columns.

---

## 20. Synchronizing Trend/Velocity APIs with Selected Period & Test Session Context

### Growth Velocity `period_id` Synchronization
*   **The Bug**: When a dashboard has both a current-snapshot endpoint (`/api/scorecard-data`) and a historical-trend endpoint (`/api/monthly-trend`), computing MoM/YoY deltas from `trend_list[-1]` causes the Growth Velocity section to stay pinned to the latest month (`Nov 26`) even when the user selects an earlier month (`Oct 26`).
*   **The Fix**: Pass the active `period_id` (or `period-end-select` in range mode) to `/api/monthly-trend`, resolve `curr_idx` dynamically in `trend_list` (with year-month fallback for pruned interim `MTD` snapshots), and reset Growth Velocity header labels on every render.

### Automated Flask `test_client()` Session Requirements
*   **Testing Note**: `routes/auth.py` populates `session['user']['location_ids']` at login for non-`super_admin` roles, and `routes/api.py` passes `user['id']` to PostgreSQL UUID queries for `portfolio_benchmark`. In automated `test_client()` suites (`scripts/test_dashboard_e2e.py`), always seed `sess['user']` with a real UUID `id` and the user's `location_ids` list from `user_location_access` so benchmark and RBAC assertions match production behavior accurately.

---

## 21. PostgREST 1,000-Row Default Pagination Cap

*   **The Issue**: Once `monthly_kpis` grew past 1,000 records (1,328 rows across 27 periods and 94 stores), unpaginated Supabase `.select()` queries silently capped results at 1,000 rows, omitting records in multi-month `/api/scorecard-data` and `/api/monthly-trend` aggregations.
*   **The Fix**: Paginate `monthly_kpis` queries in `routes/api.py` using `.range(offset, offset + page_size - 1)` in a loop until a page returns fewer than `page_size` rows.

---

## 22. MTD Projected (`Proj`-Prefixed) Metrics Without Schema Migrations

*   **The Problem**: Mid-month corporate scorecards (`MTD`) include `Proj`-prefixed run-rate columns (`Proj Total GrRev`, `Proj Vol`, `Proj Traffic Vol`, etc.) alongside MTD actuals. Adding 15+ new top-level SQL columns would require schema migrations and backfill scripts. Furthermore, comparing partial MTD actuals (e.g., 6 days) against full prior months in MoM/YoY Growth Velocity produces misleading -80% to -95% drops.
*   **The Solution**: Extract all 16 projected metrics during ingestion (`ingest_scorecard.py`) into the existing `monthly_kpis.raw_extended_metrics['projected']` JSONB field, and compute both actual and projected MoM/YoY deltas in `routes/api.py`. In the UI (`templates/dashboard.html`, `static/js/dashboard.js`), top KPI cards display **Actual MTD** with **Projected** subtext underneath, while **Growth Velocity** automatically renders **Projected EOM** values, projected YoY header badges, and a single `Projected` pill in the section header for `MTD` periods without requiring a mode toggle.

---

## 23. Delegated Feature Permissions via Supabase Auth `app_metadata`

*   **The Pattern**: When adding a granular, cross-role permission such as Scorecard Import Access (`can_import`) that a `super_admin` can grant to specific `admin` or non-admin users:
    1. Store `can_import` in Supabase Auth `app_metadata` rather than modifying `user_profiles` SQL schemas (`app_metadata` is server-managed and cannot be tampered with by clients, unlike `user_metadata`).
    2. Check `app_metadata` live in the `@import_access_required` decorator and admin user table (`routes/admin.py`, `routes/auth.py`) so granting or revoking access takes effect immediately on refresh without forcing the user to log out and back in.

---

## 24. Offloading Heavy Excel Syncs from Vercel to GitHub Actions

*   **The Architecture**: Because Vercel Serverless enforces a 4.5 MB request payload limit and short function timeouts, `/admin` (`routes/admin.py`) acts as a lightweight orchestrator that triggers `.github/workflows/sync_scorecard.yml` via GitHub `workflow_dispatch` (`GITHUB_TOKEN`) and polls `/admin/sync-status`.
*   **Deterministic Pipeline**: GitHub Actions executes `scripts/sync_google_sheet.py` (Google Drive/Sheets export using `GOOGLE_CREDENTIALS_JSON` $\rightarrow$ `ingest_scorecard.py` $\rightarrow$ `scripts/ingest_embedded_yoy.py` $\rightarrow$ `scripts/validate_ingestion.py` $\rightarrow$ `scripts/test_dashboard_e2e.py`), ensuring every automated import is validated before completion.











