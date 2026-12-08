"""
Automated Google Sheet -> .xlsx Export -> Full Ingestion -> Validation -> E2E Test Pipeline.
Supports:
  - Direct Google Sheet URL or File ID (--sheet-url)
  - Shared Google Drive Folder auto-discovery (--folder-id, picks most recently modified Sheet)
"""

import os
import sys
import re
import json
import argparse
import subprocess
from google.oauth2.service_account import Credentials
from google.auth.transport.requests import AuthorizedSession

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def get_drive_session():
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON", "").strip()
    if creds_json:
        info = json.loads(creds_json)
        creds = Credentials.from_service_account_info(info, scopes=SCOPES)
        return AuthorizedSession(creds)

    local_creds = os.path.join(BASE_DIR, "credentials.json")
    if os.path.exists(local_creds):
        creds = Credentials.from_service_account_file(local_creds, scopes=SCOPES)
        return AuthorizedSession(creds)

    raise RuntimeError(
        "Missing Google Service Account credentials. Set GOOGLE_CREDENTIALS_JSON env var."
    )


def extract_file_id(sheet_url_or_id):
    s = (sheet_url_or_id or "").strip()
    if not s:
        return None
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", s)
    if m:
        return m.group(1)
    m = re.search(r"/d/([a-zA-Z0-9-_]+)", s)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9-_]{20,}", s):
        return s
    raise ValueError(f"Could not extract Google Sheet ID from: {sheet_url_or_id}")


def find_latest_sheet_in_folder(session, folder_id):
    query = (
        f"'{folder_id}' in parents and "
        "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false"
    )
    resp = session.get(
        "https://www.googleapis.com/drive/v3/files",
        params={
            "q": query,
            "orderBy": "modifiedTime desc",
            "pageSize": 1,
            "fields": "files(id, name, modifiedTime)",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        },
        timeout=30,
    )
    resp.raise_for_status()
    files = resp.json().get("files", [])
    if not files:
        raise RuntimeError(f"No Google Sheets found in Drive folder {folder_id}.")
    latest = files[0]
    print(f"[DRIVE] Found latest sheet in folder: '{latest['name']}' (ID: {latest['id']}, modified: {latest['modifiedTime']})")
    return latest["id"], latest["name"]


def export_sheet_as_xlsx(session, file_id, out_path):
    meta_resp = session.get(
        f"https://www.googleapis.com/drive/v3/files/{file_id}",
        params={"fields": "id, name, mimeType", "supportsAllDrives": "true"},
        timeout=30,
    )
    if meta_resp.status_code == 404:
        raise RuntimeError(
            f"Google Sheet '{file_id}' not found or not shared with the Service Account."
        )
    meta_resp.raise_for_status()
    meta = meta_resp.json()
    print(f"[DRIVE] Exporting '{meta.get('name')}' (ID: {file_id}) as .xlsx...")

    if meta.get("mimeType") == XLSX_MIME:
        url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"
    else:
        url = f"https://www.googleapis.com/drive/v3/files/{file_id}/export"

    params = None if meta.get("mimeType") == XLSX_MIME else {"mimeType": XLSX_MIME}
    dl_resp = session.get(url, params=params, timeout=120)
    dl_resp.raise_for_status()

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(dl_resp.content)
    size_mb = len(dl_resp.content) / (1024 * 1024)
    print(f"[DRIVE] Saved complete workbook to {out_path} ({size_mb:.2f} MB)\n")


def run_step(label, cmd):
    print(f"\n{'=' * 65}")
    print(f"STEP: {label}")
    print(f"CMD:  {' '.join(cmd)}")
    print(f"{'=' * 65}")
    subprocess.run(cmd, cwd=BASE_DIR, check=True)


def main():
    parser = argparse.ArgumentParser(description="Export Google Sheet and run full Franchise Scorecard ETL + Validation")
    parser.add_argument("--sheet-url", default=os.environ.get("SHEET_URL", ""), help="Google Sheet URL or File ID")
    parser.add_argument("--folder-id", default=os.environ.get("DRIVE_FOLDER_ID", ""), help="Google Drive Folder ID (auto-picks newest Sheet)")
    args = parser.parse_args()

    session = get_drive_session()
    file_id = extract_file_id(args.sheet_url)

    if not file_id:
        if args.folder_id:
            file_id, _ = find_latest_sheet_in_folder(session, args.folder_id.strip())
        else:
            raise ValueError("Provide either --sheet-url or --folder-id.")

    out_path = os.path.join(BASE_DIR, ".tmp", "scorecard_sync.xlsx")
    export_sheet_as_xlsx(session, file_id, out_path)

    py = sys.executable
    run_step("1/4 Core Workbook Ingestion", [py, "ingest_scorecard.py", "--file", out_path])
    run_step("2/4 Embedded 2025 YoY Baseline Sync", [py, os.path.join("scripts", "ingest_embedded_yoy.py"), "--file", out_path])
    run_step("3/4 Post-Ingestion Data Validation Audit", [py, os.path.join("scripts", "validate_ingestion.py"), "--file", out_path])
    run_step("4/4 Dashboard E2E Test Suite", [py, os.path.join("scripts", "test_dashboard_e2e.py")])

    print("\n[SUCCESS] Complete Google Sheet export, ingestion, validation, and E2E verification passed!")


if __name__ == "__main__":
    main()
