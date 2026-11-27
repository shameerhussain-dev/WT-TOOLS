"""
EPR Mock Testing Server (Waseem Traders ERP Simulator)
Runs a local web server mimicking awan-traders.com with rich shop catalogs from:
- BARILA_SHAREEF_Recovery_Report.xlsx (Section 1: 102 Shops)
- Video demonstration (Section 2: KARIYANWALA - 144 Shops)
"""

import os
import sys
import copy
from datetime import datetime
from flask import Flask, request, redirect, url_for, render_template, flash, session

# Import rich shop data generator
from mock_data import get_all_sections

app = Flask(__name__, template_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), "mock_templates"))
app.secret_key = "epr_mock_testing_secret_key"

# In-memory working database
DB = get_all_sections()
PAYMENT_LOG = []


@app.route("/")
def home():
    return redirect("/salesperson/sections/2")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        session["user"] = "ZIA"
        return redirect("/salesperson/sections/2")
    return """
    <!DOCTYPE html>
    <html>
    <head><title>Sign In - Waseem Traders ERP</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    </head>
    <body class="bg-light d-flex align-items-center justify-content-center" style="height: 100vh; font-family: 'Inter', sans-serif;">
        <div class="card p-4 shadow-sm border-0" style="width: 380px; border-radius: 10px;">
            <div class="text-center mb-3">
                <h4 class="fw-bold mb-1" style="color: #181c32;">Waseem Traders Tanda</h4>
                <div class="text-primary fw-semibold fs-8">DISTRIBUTOR PARTNERS</div>
                <small class="text-muted">Distribution Management System</small>
            </div>
            <form method="POST">
                <div class="mb-3">
                    <label class="form-label fw-semibold text-muted fs-8">Email</label>
                    <input type="email" name="email" class="form-control" value="salesperson@waseem.com" required>
                </div>
                <div class="mb-3">
                    <label class="form-label fw-semibold text-muted fs-8">Password</label>
                    <input type="password" name="password" class="form-control" value="password123" required>
                </div>
                <button type="submit" class="btn btn-primary w-100 fw-bold" style="background-color: #009ef7; border: none;">Sign In</button>
            </form>
        </div>
    </body>
    </html>
    """


@app.route("/salesperson/sections/<int:section_id>")
@app.route("/section/<int:section_id>")
def section_details(section_id):
    section = DB.get(section_id, DB.get(2, DB.get(1)))
    return render_template(
        "section.html",
        title=f"{section['name']} - Section Details",
        section=section,
        current_section=section,
        payment_count=len(PAYMENT_LOG)
    )


@app.route("/salesperson/sections/<int:section_id>/payments/create", methods=["GET", "POST"])
def record_payment(section_id):
    section = DB.get(section_id, DB.get(2, DB.get(1)))
    shop_id = request.args.get("shop_id", type=int)
    
    shop = next((s for s in section["shops"] if s["id"] == shop_id), None)
    if not shop:
        shop = section["shops"][0] if section["shops"] else {"name": "Unknown Shop", "balance": 0, "id": 1}

    if request.method == "POST":
        amount_str = request.form.get("amount", "0")
        try:
            amount = float(amount_str)
        except ValueError:
            amount = 0.0

        method = request.form.get("payment_method", "Cash")
        notes = request.form.get("notes", "")

        old_bal = shop["balance"]
        shop["balance"] = max(0, old_bal - amount)

        PAYMENT_LOG.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "section_name": section["name"],
            "shop_name": shop["name"],
            "amount": amount,
            "method": method,
            "notes": notes,
            "new_balance": shop["balance"]
        })

        flash(f"[OK] Payment of Rs. {amount:,.0f} recorded successfully for '{shop['name']}'!", "success")
        return redirect(f"/salesperson/sections/{section_id}")

    today_date = datetime.now().strftime("%m / %d / %Y")
    return render_template(
        "payment.html",
        title=f"Record Payment - {section['name']}",
        section=section,
        shop=shop,
        today_date=today_date,
        current_section=section,
        payment_count=len(PAYMENT_LOG)
    )


@app.route("/payments-log")
def view_payments():
    total_col = sum(p["amount"] for p in PAYMENT_LOG)
    return render_template(
        "log.html",
        title="Audit Log - Recorded Payments",
        payments=PAYMENT_LOG,
        total_collected=total_col,
        current_section=None,
        payment_count=len(PAYMENT_LOG)
    )


@app.route("/api/reset")
def reset_data():
    global DB, PAYMENT_LOG
    from mock_data import get_all_sections
    DB.clear()
    DB.update(get_all_sections())
    PAYMENT_LOG.clear()
    from flask import has_request_context
    if has_request_context():
        flash("All 144 shops and balances have been reset to original state!", "success")
        return redirect("/salesperson/sections/2")
    return {"status": "ok"}


@app.route("/test/csrf-419")
def test_csrf_419():
    """Simulate Laravel 419 Page Expired (CSRF token mismatch or session timeout)."""
    return """
    <!DOCTYPE html>
    <html>
    <head><title>419 Page Expired</title></head>
    <body style="font-family: sans-serif; text-align: center; padding-top: 100px;">
        <h1>419</h1>
        <h2>Page Expired</h2>
        <p>The page has expired due to inactivity. Please refresh and try again.</p>
    </body>
    </html>
    """, 419


@app.route("/test/custom-dropdown", methods=["GET", "POST"])
def test_custom_dropdown():
    """Simulate Metronic Select2 / custom combobox dropdown without native select."""
    section = DB.get(1)
    shop = section["shops"][0]
    if request.method == "POST":
        amount = float(request.form.get("amount", "0"))
        method = request.form.get("payment_method", "Cash")
        return redirect("/salesperson/sections/1")

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Record Payment - Custom Dropdown Simulation</title>
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    </head>
    <body class="p-4">
        <div class="card p-4" style="max-width: 600px;">
            <h4>Record Payment (Select2 Custom Dropdown Simulation)</h4>
            <div class="card-body">
                <div>Previous Balance: <span id="prev-bal">{shop['balance']}</span></div>
                <form action="/test/custom-dropdown" method="POST">
                    <input type="hidden" name="_token" value="test_token_123">
                    <div class="mb-3">
                        <label>Amount</label>
                        <input type="number" name="amount" id="amount" class="form-control" value="1000">
                    </div>
                    <div class="mb-3">
                        <label>Payment Method</label>
                        <div class="select2-container" data-control="select2" style="cursor: pointer; border: 1px solid #ced4da; padding: 8px; border-radius: 4px;" onclick="document.getElementById('select2-drop').style.display='block';">
                            <span class="select2-selection" id="select2-val">Select Method</span>
                        </div>
                        <ul id="select2-drop" class="select2-results__options" style="display: none; list-style: none; padding: 5px; border: 1px solid #ddd; margin-top: 4px;">
                            <li class="select2-results__option" role="option" style="padding: 6px; cursor: pointer;" onclick="document.getElementById('select2-val').innerText='Bank Transfer'; document.getElementById('pm-input').value='Bank'; document.getElementById('select2-drop').style.display='none';">Bank Transfer</li>
                            <li class="select2-results__option" role="option" style="padding: 6px; cursor: pointer;" onclick="document.getElementById('select2-val').innerText='Cash'; document.getElementById('pm-input').value='Cash'; document.getElementById('select2-drop').style.display='none';">Cash</li>
                            <li class="select2-results__option" role="option" style="padding: 6px; cursor: pointer;" onclick="document.getElementById('select2-val').innerText='Cheque'; document.getElementById('pm-input').value='Cheque'; document.getElementById('select2-drop').style.display='none';">Cheque</li>
                        </ul>
                        <input type="hidden" name="payment_method" id="pm-input" value="">
                    </div>
                    <button type="submit" class="btn btn-primary">Record Payment</button>
                </form>
            </div>
        </div>
    </body>
    </html>
    """


if __name__ == "__main__":
    print("=================================================================")
    print("  EPR Mock Testing Server Running!")
    print("  URL: http://127.0.0.1:5000")
    print("  Section 1: BARILA SHAREEF (102 Shops from Excel report)")
    print("  Section 2: KARIYANWALA (144 Shops matching screen recording)")
    print("=================================================================")
    app.run(host="127.0.0.1", port=5000, debug=False)
