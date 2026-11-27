"""
Command-Line Interface (CLI) Runner for EPR Bot
Usage:
    # Test on local mock server:
    python cli_run.py BARILA_SHAREEF_Recovery_Report.xlsx --mock --section 1
    
    # Run on live production site:
    python cli_run.py BARILA_SHAREEF_Recovery_Report.xlsx --section 1 --delay 0.8
"""

import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import argparse
from data_loader import load_recovery_data, create_sample_excel
from epr_bot import EPRBot


def main():
    parser = argparse.ArgumentParser(description="EPR Recovery Data Entry Automation Bot")
    parser.add_argument("input_file", nargs="?", default="BARILA_SHAREEF_Recovery_Report.xlsx", help="Path to Excel (.xlsx) or CSV file")
    parser.add_argument("--file", "-f", dest="opt_file", help="Alternative path to file")
    parser.add_argument("--section", "-s", default="1", help="Section ID or URL (1: BARILA SHAREEF, 2: KARIYANWALA)")
    parser.add_argument("--col", "-c", default="Payments (PKR)", help="Preferred Amount column name (default: 'Payments (PKR)')")
    parser.add_argument("--mock", action="store_true", help="Run against local Mock Testing Server (http://127.0.0.1:5000)")
    parser.add_argument("--url", default=None, help="Custom website base URL")
    parser.add_argument("--delay", "-d", type=float, default=0.8, help="Delay between operations in seconds (default: 0.8)")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode (default: visible)")
    parser.add_argument("--template", action="store_true", help="Generate a sample template file and exit")

    args = parser.parse_args()

    if args.template:
        t_path = create_sample_excel("sample_recovery_list.xlsx")
        print(f"Sample template created at: {t_path}")
        return 0

    target_file = args.opt_file if args.opt_file else args.input_file
    if not os.path.exists(target_file):
        # Fallback to sample
        target_file = "sample_recovery_list.xlsx"
        if not os.path.exists(target_file):
            print("Generating a sample template 'sample_recovery_list.xlsx'...")
            target_file = create_sample_excel("sample_recovery_list.xlsx")

    # Determine base URL
    base_url = "http://127.0.0.1:5000" if args.mock else (args.url or "https://awan-traders.com")

    print(f"\n==========================================")
    print(f"  EPR Recovery Data Entry Automation Bot  ")
    print(f"==========================================")
    print(f"Target Server : {base_url} {'(TEST MODE)' if '127.0.0.1' in base_url else '(LIVE)'}")
    print(f"Input File    : {target_file}")
    print(f"Section ID    : {args.section}")
    print(f"Speed Delay   : {args.delay}s\n")

    entries = load_recovery_data(target_file, preferred_amount_col=args.col)
    
    if len(entries) == 0:
        print(f"\n[NOTICE] No entries with amounts > 0 were found in column '{args.col}'.")
        if args.col == "Payments (PKR)":
            print("Tip: The 'Payments (PKR)' column is currently blank.")
            print("  • To test with existing shop balances, run:")
            print(f"      py -3.11 cli_run.py {target_file} --col \"Remaining (PKR)\" --mock")
            print("  • Or use the GUI to fill payments via the 'AI Handwriting Helper'.\n")
        return 0

    print(f"Loaded {len(entries)} recovery entries to process.")
    
    total_amount = sum(e.get("amount", 0) for e in entries)
    print(f"Total Amount to Enter: Rs. {total_amount:,.0f}\n")

    for i, e in enumerate(entries[:5], start=1):
        print(f"  {i}. {e.get('shop_name')} -> Rs. {e.get('amount'):,.0f}")
    if len(entries) > 5:
        print(f"  ... and {len(entries) - 5} more entries.")

    print("\nStarting browser session...")
    bot = EPRBot(
        base_url=base_url,
        step_delay=args.delay,
        headless=args.headless
    )

    try:
        results = bot.process_recovery_list(entries, section_url_or_id=args.section)
        if results:
            rep_path = bot.export_report()
            print(f"\nCompleted! Audit report exported to: {rep_path}")
            print("Browser left open for user inspection.")
    except KeyboardInterrupt:
        print("\nProcess interrupted by user.")


if __name__ == "__main__":
    main()
