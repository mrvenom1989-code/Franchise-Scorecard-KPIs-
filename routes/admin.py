import os
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
from routes.auth import login_required, roles_required
from config import supabase
from create_user import create_or_update_user, update_existing_user
from ingest_scorecard import main as run_ingest

admin_bp = Blueprint('admin', __name__)

@admin_bp.route('/users')
@login_required
@roles_required('super_admin', 'admin')
def user_management():
    current_user = session['user']
    role = current_user['role']
    user_id = current_user['id']

    # 1. Fetch accessible locations for store assignment
    if role == 'super_admin':
        loc_resp = supabase.table('locations').select('id, store_number, name, region').order('store_number').execute()
        assignable_locations = loc_resp.data or []
        
        # Super admin sees all users
        u_resp = supabase.table('user_profiles').select('*, user_location_access(locations(store_number, name))').order('created_at', desc=True).execute()
        users = u_resp.data or []
    else:
        # Franchise owner only sees their own assigned locations
        acc_resp = supabase.table('user_location_access').select('locations(id, store_number, name, region)').eq('user_id', user_id).execute()
        assignable_locations = [r['locations'] for r in (acc_resp.data or []) if r.get('locations')]
        assignable_locations.sort(key=lambda x: x.get('store_number', 0))
        assignable_loc_ids = [loc['id'] for loc in assignable_locations]
        
        # Franchise owner sees users created by them or assigned to their locations
        relevant_user_ids = set()
        if assignable_loc_ids:
            loc_acc_resp = supabase.table('user_location_access').select('user_id').in_('location_id', assignable_loc_ids).execute()
            for r in (loc_acc_resp.data or []):
                relevant_user_ids.add(r['user_id'])

        created_resp = supabase.table('user_profiles').select('id').eq('created_by', user_id).execute()
        for r in (created_resp.data or []):
            relevant_user_ids.add(r['id'])

        if relevant_user_ids:
            u_resp = supabase.table('user_profiles').select('*, user_location_access(locations(store_number, name))').in_('id', list(relevant_user_ids)).order('created_at', desc=True).execute()
            users = u_resp.data or []
        else:
            users = []

    for u in users:
        u['assigned_store_numbers'] = [
            str(acc['locations']['store_number'])
            for acc in (u.get('user_location_access') or [])
            if acc.get('locations') and acc['locations'].get('store_number') is not None
        ]

    github_repo = os.environ.get('GITHUB_REPO', 'mrvenom1989-code/Franchise-Scorecard-KPIs-')
    service_account_email = os.environ.get('GOOGLE_SERVICE_ACCOUNT_EMAIL', '')
    github_configured = bool(os.environ.get('GITHUB_TOKEN'))

    return render_template(
        'admin.html',
        current_user=current_user,
        users=users,
        assignable_locations=assignable_locations,
        github_repo=github_repo,
        service_account_email=service_account_email,
        github_configured=github_configured
    )

@admin_bp.route('/users/create', methods=['POST'])
@login_required
@roles_required('super_admin', 'admin')
def create_user_route():
    current_user = session['user']
    role = current_user['role']

    email = request.form.get('email', '').strip()
    password = request.form.get('password', '').strip()
    full_name = request.form.get('full_name', '').strip()
    target_role = request.form.get('role', 'store_manager')
    selected_stores = request.form.getlist('stores') # List of store numbers

    # Validation: Franchise Owners can only create 'store_manager' or 'staff'
    if role == 'admin' and target_role not in ['store_manager', 'staff', 'accountant']:
        flash("Franchise owners can only provision Store Managers, Accountants, or Staff.", "danger")
        return redirect(url_for('admin.user_management'))

    # Security check: Ensure selected stores are within current user's permitted stores
    if role != 'super_admin':
        acc_resp = supabase.table('user_location_access').select('locations(store_number)').eq('user_id', current_user['id']).execute()
        permitted_store_nums = {str(r['locations']['store_number']) for r in (acc_resp.data or []) if r.get('locations')}
        for s in selected_stores:
            if s not in permitted_store_nums:
                flash(f"Unauthorized store assignment: Store #{s}", "danger")
                return redirect(url_for('admin.user_management'))

    stores_str = ",".join(selected_stores)
    success = create_or_update_user(
        email=email,
        password=password,
        full_name=full_name,
        role=target_role,
        stores=stores_str,
        org_name=current_user.get('organization_name'),
        created_by=current_user['id']
    )

    if success:
        flash(f"User {email} successfully provisioned as {target_role}!", "success")
    else:
        flash(f"Failed to provision user {email}. Check server logs.", "danger")

    return redirect(url_for('admin.user_management'))

@admin_bp.route('/users/edit', methods=['POST'])
@login_required
@roles_required('super_admin', 'admin')
def edit_user_route():
    current_user = session['user']
    role = current_user['role']

    user_id = request.form.get('user_id', '').strip()
    full_name = request.form.get('full_name', '').strip()
    target_role = request.form.get('role', 'store_manager')
    is_active = request.form.get('is_active') == 'true'
    password = request.form.get('password', '').strip() or None
    selected_stores = request.form.getlist('stores')

    if not user_id:
        flash("Missing user ID.", "danger")
        return redirect(url_for('admin.user_management'))

    # Security check: Check the target user being edited
    target_resp = supabase.table('user_profiles').select('*').eq('id', user_id).execute()
    if not target_resp.data:
        flash("Target user profile not found.", "danger")
        return redirect(url_for('admin.user_management'))
    
    target_profile = target_resp.data[0]

    # Permission rules for franchise owner ('admin'):
    if role == 'admin':
        # Cannot edit a super_admin or another admin
        if target_profile.get('role') in ['super_admin', 'admin'] and user_id != current_user['id']:
            flash("You do not have permission to edit this administrative user.", "danger")
            return redirect(url_for('admin.user_management'))

        # Cannot elevate to super_admin or admin
        if target_role not in ['store_manager', 'staff', 'accountant']:
            flash("Franchise owners can only assign Store Manager, Accountant, or Staff roles.", "danger")
            return redirect(url_for('admin.user_management'))

        # Stores assigned must be within the admin's permitted locations
        acc_resp = supabase.table('user_location_access').select('locations(store_number)').eq('user_id', current_user['id']).execute()
        permitted_store_nums = {str(r['locations']['store_number']) for r in (acc_resp.data or []) if r.get('locations')}
        for s in selected_stores:
            if s not in permitted_store_nums:
                flash(f"Unauthorized store assignment: Store #{s}", "danger")
                return redirect(url_for('admin.user_management'))

    success = update_existing_user(
        user_id=user_id,
        full_name=full_name,
        role=target_role,
        is_active=is_active,
        stores=selected_stores,
        password=password
    )

    if success:
        flash(f"User '{full_name}' updated successfully!", "success")
    else:
        flash(f"Failed to update user '{full_name}'. Check logs.", "danger")

    return redirect(url_for('admin.user_management'))

@admin_bp.route('/upload-scorecard', methods=['POST'])
@login_required
@roles_required('super_admin')
def upload_scorecard():
    if 'file' not in request.files:
        flash("No file selected", "danger")
        return redirect(url_for('admin.user_management'))
    
    file = request.files['file']
    if file.filename == '':
        flash("No file selected", "danger")
        return redirect(url_for('admin.user_management'))

    if not file.filename.endswith(('.xlsx', '.xls')):
        flash("Please upload an Excel (.xlsx) file.", "danger")
        return redirect(url_for('admin.user_management'))

    upload_path = os.path.join(os.path.dirname(__file__), "..", ".tmp", file.filename)
    os.makedirs(os.path.dirname(upload_path), exist_ok=True)
    file.save(upload_path)

    try:
        # Run ingestion
        import subprocess
        script_path = os.path.join(os.path.dirname(__file__), "..", "ingest_scorecard.py")
        cmd = [os.sys.executable, script_path, "--file", upload_path]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        flash(f"Scorecard '{file.filename}' successfully ingested into Supabase!", "success")
    except Exception as e:
        flash(f"ETL ingestion error: {e}", "danger")

    return redirect(url_for('admin.user_management'))


@admin_bp.route('/sync-google-sheet', methods=['POST'])
@login_required
@roles_required('super_admin')
def sync_google_sheet():
    import requests
    sheet_url = (request.form.get('sheet_url') or '').strip()
    folder_id = (request.form.get('folder_id') or '').strip()

    if not sheet_url and not folder_id:
        flash("Please paste a Google Sheet URL/ID (or provide a Drive Folder ID).", "danger")
        return redirect(url_for('admin.user_management'))

    gh_token = os.environ.get('GITHUB_TOKEN', '').strip()
    gh_repo = os.environ.get('GITHUB_REPO', 'mrvenom1989-code/Franchise-Scorecard-KPIs-').strip()
    if not gh_token:
        flash("GITHUB_TOKEN is not configured in Vercel environment variables. You can still trigger the workflow directly from GitHub Actions.", "danger")
        return redirect(url_for('admin.user_management'))

    api_url = f"https://api.github.com/repos/{gh_repo}/actions/workflows/sync_scorecard.yml/dispatches"
    headers = {
        "Authorization": f"Bearer {gh_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    payload = {
        "ref": "main",
        "inputs": {
            "sheet_url": sheet_url,
            "folder_id": folder_id,
            "triggered_by": session['user'].get('email', 'admin-ui')
        }
    }

    try:
        resp = requests.post(api_url, headers=headers, json=payload, timeout=15)
        if resp.status_code == 204:
            flash("Google Sheet sync & validation pipeline started! Check Recent Sync Runs below for live progress.", "success")
        else:
            flash(f"Failed to trigger GitHub workflow ({resp.status_code}): {resp.text[:200]}", "danger")
    except Exception as e:
        flash(f"Error dispatching GitHub sync workflow: {e}", "danger")

    return redirect(url_for('admin.user_management'))


@admin_bp.route('/sync-status')
@login_required
@roles_required('super_admin')
def sync_status():
    import requests
    gh_token = os.environ.get('GITHUB_TOKEN', '').strip()
    gh_repo = os.environ.get('GITHUB_REPO', 'mrvenom1989-code/Franchise-Scorecard-KPIs-').strip()
    if not gh_token:
        return jsonify({"configured": False, "runs": []})

    api_url = f"https://api.github.com/repos/{gh_repo}/actions/workflows/sync_scorecard.yml/runs?per_page=5"
    headers = {
        "Authorization": f"Bearer {gh_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        resp = requests.get(api_url, headers=headers, timeout=10)
        if resp.status_code != 200:
            return jsonify({"configured": True, "error": f"GitHub API {resp.status_code}", "runs": []})
        raw_runs = resp.json().get("workflow_runs", [])
        runs = [
            {
                "id": r.get("id"),
                "status": r.get("status"),
                "conclusion": r.get("conclusion"),
                "created_at": r.get("created_at"),
                "html_url": r.get("html_url"),
                "actor": (r.get("triggering_actor") or {}).get("login", "manual"),
            }
            for r in raw_runs
        ]
        return jsonify({"configured": True, "runs": runs})
    except Exception as e:
        return jsonify({"configured": True, "error": str(e), "runs": []})
