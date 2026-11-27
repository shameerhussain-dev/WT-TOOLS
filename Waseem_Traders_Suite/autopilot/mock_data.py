"""
Mock Data Generator for EPR Testing Server
Loads authentic shops from BARILA_SHAREEF_Recovery_Report.xlsx for Section 1,
and provides 144 shops for Section 2 (KARIYANWALA) matching the demonstration video.
"""

import os
import openpyxl


def get_barila_shareef_shops():
    excel_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "BARILA_SHAREEF_Recovery_Report.xlsx")
    shops = []
    if os.path.exists(excel_path):
        try:
            wb = openpyxl.load_workbook(excel_path, data_only=True)
            sheet = wb.active
            for r in range(11, sheet.max_row + 1):
                order = sheet.cell(r, 1).value
                name = sheet.cell(r, 2).value
                rem = sheet.cell(r, 3).value or 0
                if name:
                    shops.append({
                        "id": int(order) if order is not None else len(shops) + 1,
                        "name": str(name).strip(),
                        "balance": int(rem) if isinstance(rem, (int, float)) else 0,
                        "owner": "-",
                        "phone": "-",
                        "status": "Active"
                    })
        except Exception as e:
            print(f"Error loading BARILA report: {e}")
            
    if not shops:
        shops = [
            {"id": 1, "name": "SANAULLAH KS Hadka - ثناءاللہ کریانہ سٹور ہاڈکہ", "balance": 39499, "owner": "-", "phone": "-", "status": "Active"},
            {"id": 2, "name": "Amir Hadka - عامرہاڈکہ", "balance": 0, "owner": "-", "phone": "-", "status": "Active"},
            {"id": 3, "name": "Bashir Sangoo - بشیرسانگو", "balance": 20000, "owner": "-", "phone": "-", "status": "Active"}
        ]
    return shops


def get_kariyanwala_shops():
    """Returns exactly 144 shops for KARIYANWALA, matching the video screen recording."""
    base_shops = [
        {"id": 331, "name": "New Bashrat ks - نیوبشارت کریانہ سٹور", "balance": 15400, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 332, "name": "Warriach Traders - وڑائچ ٹریڈرز", "balance": 28900, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 333, "name": "Tasawar MASHA ALLAH K & GS - تصور ماشاء اللہ کریانہ اینڈ جنرل سٹور", "balance": 9200, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 334, "name": "Nomi GS - نومی جنرل سٹور", "balance": 8177, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 335, "name": "Haji ARIF DUDRA - حاجی عارف دھودھرا", "balance": 12000, "owner": "Haji arif", "phone": "000000", "status": "Active"},
        {"id": 399, "name": "Qureshi Ks - قریشی کریانہ سٹور", "balance": 41845, "owner": ".", "phone": "0000000", "status": "Active"},
        {"id": 180, "name": "Al-Habib D-Mart - الحبیب ڈی مارٹ", "balance": 37448, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 109, "name": "Master Mohammad Rafique KS - ماسٹرمحمدرفیق کریانہ سٹور", "balance": 17802, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 336, "name": "Madina Karyana Store - مدینہ کریانہ سٹور", "balance": 24500, "owner": "Muhammad Aslam", "phone": "03001234501", "status": "Active"},
        {"id": 337, "name": "Bismillah General Store - بسم اللہ جنرل سٹور", "balance": 13200, "owner": "Tariq Mehmood", "phone": "03001234502", "status": "Active"},
        {"id": 338, "name": "Subhan Allah Super Store - سبحان اللہ سپر سٹور", "balance": 45000, "owner": "Chaudhry Akram", "phone": "03001234503", "status": "Active"},
        {"id": 339, "name": "Al-Madad Karyana & Cold Corner - المدد کریانہ اینڈ کولڈ کارنر", "balance": 18750, "owner": "Zahid Ali", "phone": "03001234504", "status": "Active"},
        {"id": 340, "name": "Ghousia Karyana Store - غوثیہ کریانہ سٹور", "balance": 31200, "owner": "Haji Farooq", "phone": "03001234505", "status": "Active"},
        {"id": 341, "name": "Rizwan General Store - رضوان جنرل سٹور", "balance": 8900, "owner": "Rizwan Ahmed", "phone": "03001234506", "status": "Active"},
        {"id": 342, "name": "Usman Traders & Karyana - عثمان ٹریڈرز اینڈ کریانہ", "balance": 52300, "owner": "Usman Ghani", "phone": "03001234507", "status": "Active"},
        {"id": 343, "name": "Rehman Mart - رحمان مارٹ", "balance": 19800, "owner": "Abdul Rehman", "phone": "03001234508", "status": "Active"},
        {"id": 344, "name": "Chaudhry Brothers Karyana - چوہدری برادرز کریانہ", "balance": 34000, "owner": "Ch Waqas", "phone": "03001234509", "status": "Active"},
        {"id": 345, "name": "Kashmir Karyana Store - کشمیر کریانہ سٹور", "balance": 14200, "owner": "Basharat Ali", "phone": "03001234510", "status": "Active"},
        {"id": 346, "name": "Ittehad Traders - اتحاد ٹریڈرز", "balance": 68000, "owner": "Malik Irfan", "phone": "03001234511", "status": "Active"},
        {"id": 347, "name": "Pak General Store - پاک جنرل سٹور", "balance": 11500, "owner": "Imran Khan", "phone": "03001234512", "status": "Active"}
    ]

    extra_names = [
        ("Al-Razi Mart", "الرازی مارٹ", "Dr. Razi", "03009988111"),
        ("Gulshan Karyana", "گلشن کریانہ", "Gulshan Bibi", "03009988112"),
        ("Awami Store", "عوامی سٹور", "Muhammad Awais", "03009988113"),
        ("Kalyar Traders", "کلیار ٹریڈرز", "Haji Kalyar", "03009988114"),
        ("Gujjar Karyana Store", "گجر کریانہ سٹور", "Rashid Gujjar", "03009988115"),
        ("Makkah Mart", "مکہ مارٹ", "Haji Ishaq", "03009988116"),
        ("Baber General Store", "بابر جنرل سٹور", "Baber Ali", "03009988117"),
        ("Faisal Karyana Store", "فیصل کریانہ سٹور", "Faisal Javed", "03009988118"),
        ("Zia Super Store", "ضیاء سپر سٹور", "Zia Ullah", "03009988119"),
        ("Siddique Karyana", "صدیق کریانہ سٹور", "Abu Bakar", "03009988120"),
        ("Butt General Store", "بٹ جنرل سٹور", "Khurram Butt", "03009988121"),
        ("Jutt Karyana Store", "جٹ کریانہ سٹور", "Amanat Jutt", "03009988122"),
        ("Shahzad Mart", "شہزاد مارٹ", "Shahzad Roy", "03009988123"),
        ("Hamza Traders", "حمزہ ٹریڈرز", "Hamza Shabbir", "03009988124"),
        ("Zubair Karyana", "زبیر کریانہ سٹور", "Muhammad Zubair", "03009988125"),
        ("Ali Brothers Karyana", "علی برادرز کریانہ", "Ali Haider", "03009988126"),
        ("Shahid General Store", "شاہد جنرل سٹور", "Shahid Nadeem", "03009988127"),
        ("Naveed Mart", "نوید مارٹ", "Naveed Iqbal", "03009988128"),
        ("Khawaja Karyana", "خواجہ کریانہ سٹور", "Khawaja Tariq", "03009988129"),
        ("Al-Huda Super Store", "الہدیٰ سپر سٹور", "Maulana Huda", "03009988130"),
        ("Iqbal Traders", "اقبال ٹریڈرز", "Javed Iqbal", "03009988131"),
        ("Malik Karyana Store", "ملک کریانہ سٹور", "Malik Safdar", "03009988132"),
        ("Sufi General Store", "صوفی جنرل سٹور", "Sufi Ghulam", "03009988133"),
        ("Khan Karyana Store", "خان کریانہ سٹور", "Gul Khan", "03009988134"),
        ("Watan Mart", "وطن مارٹ", "Tanveer Alam", "03009988135"),
        ("Bismillah Traders", "بسم اللہ ٹریڈرز", "Haji Rafiq", "03009988136"),
        ("Tahir Karyana Store", "طاہر کریانہ سٹور", "Tahir Abbas", "03009988137"),
        ("Kareem General Store", "کریم جنرل سٹور", "Kareem Dad", "03009988138"),
        ("Bilal Mart", "بلال مارٹ", "Bilal Riaz", "03009988139"),
        ("Siddiquia Karyana", "صدیقیہ کریانہ سٹور", "Muhammad Siddique", "03009988140"),
        ("Al-Farooq Store", "الفاروق سٹور", "Farooq Azam", "03009988141"),
        ("Farooq Traders", "فاروق ٹریڈرز", "Umer Farooq", "03009988142"),
        ("Hassan Karyana Store", "حسن کریانہ سٹور", "Hassan Raza", "03009988143"),
        ("Hussain Mart", "حسین مارٹ", "Hussain Ali", "03009988144"),
        ("Noor Karyana", "نور کریانہ سٹور", "Noor Muhammad", "03009988145"),
        ("Rehmat General Store", "رحمت جنرل سٹور", "Rehmat Ali", "03009988146"),
        ("Barkat Traders", "برکت ٹریڈرز", "Barkat Bibi", "03009988147"),
        ("Sultan Karyana Store", "سلطان کریانہ سٹور", "Sultan Mehmood", "03009988148"),
        ("Jan Super Store", "جان سپر سٹور", "Jan Muhammad", "03009988149"),
        ("Bhai Bhai Karyana", "بھائی بھائی کریانہ", "Afzal & Asif", "03009988150"),
        ("Munir General Store", "منیر جنرل سٹور", "Munir Hussain", "03009988151"),
        ("Babar Mart", "بابر مارٹ", "Babar Sher", "03009988152"),
        ("Al-Hamd Karyana", "الحمد کریانہ سٹور", "Hafiz Hamd", "03009988153"),
        ("Waseem Karyana Store", "وسیم کریانہ سٹور", "Waseem Akram", "03009988154"),
        ("Tanveer Traders", "تنویز ٹریڈرز", "Tanveer Shah", "03009988155"),
        ("Javed Super Store", "جاوید سپر سٹور", "Javed Hashmi", "03009988156"),
        ("Arshad Karyana", "ارشد کریانہ سٹور", "Arshad Mehmood", "03009988157"),
        ("Khalid Mart", "خالد مارٹ", "Khalid Bin Waleed", "03009988158"),
        ("Shaheen General Store", "شاہین جنرل سٹور", "Shaheen Iqbal", "03009988159"),
        ("Ghazi Traders", "غازی ٹریڈرز", "Ghazi Abbas", "03009988160")
    ]

    shops = list(base_shops)
    curr_id = 400
    idx = 0
    
    while len(shops) < 144:
        eng, urdu, own, ph = extra_names[idx % len(extra_names)]
        cycle = (idx // len(extra_names)) + 1
        name_str = f"{eng} #{cycle} - {urdu} {cycle}" if cycle > 1 else f"{eng} - {urdu}"
        bal = 2000 + ((idx * 8419) % 45000)
        shops.append({
            "id": curr_id,
            "name": name_str,
            "balance": bal,
            "owner": own if (idx % 3 != 0) else "-",
            "phone": ph if (idx % 2 == 0) else "-",
            "status": "Active"
        })
        curr_id += 1
        idx += 1

    return shops


def get_bhagowal_shops():
    """Returns exactly 61 shops for BHAGOWAL, matching the inspect element screen recording."""
    base_shops = [
        {"id": 501, "name": "Dilawar Ks - دلاور کریانہ سٹور", "balance": 18500, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 502, "name": "Saadiq Traders Ks - صادق ٹریڈرز", "balance": 32000, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 503, "name": "ARSHAD KS - ارشد کریانہ سٹور", "balance": 14200, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 504, "name": "Qamar Sweets - قمر سویٹس", "balance": 22400, "owner": "Qamar", "phone": "03001234701", "status": "Active"},
        {"id": 505, "name": "Qadeer Karyana - قدیر کریانہ", "balance": 9800, "owner": "Qadeer", "phone": "03001234702", "status": "Active"},
        {"id": 506, "name": "Liaqat General Store - لیاقت جنرل سٹور", "balance": 27600, "owner": "Liaqat", "phone": "03001234703", "status": "Active"},
        {"id": 507, "name": "Umar Shah Karyana - عمر شاہ کریانہ", "balance": 11500, "owner": "Umar Shah", "phone": "03001234704", "status": "Active"},
        {"id": 508, "name": "Chaudhry Bakers - چوہدری بیکرز", "balance": 41000, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 509, "name": "Al-Rehman Store - الرحمان سٹور", "balance": 16700, "owner": "-", "phone": "-", "status": "Active"},
        {"id": 510, "name": "Bhagowal Mart - بھگووال مارٹ", "balance": 38900, "owner": "-", "phone": "-", "status": "Active"}
    ]

    extra_names = [
        ("Khadim Karyana", "خادم کریانہ", "Khadim Hussain", "03001234710"),
        ("Tahir General Store", "طاہر جنرل سٹور", "Tahir Mehmood", "03001234711"),
        ("Zia Traders", "ضیاء ٹریڈرز", "Zia Ullah", "03001234712"),
        ("Naeem Store", "نعیم سٹور", "Naeem Akhtar", "03001234713"),
        ("Farhan Karyana", "فرحان کریانہ", "Farhan Ali", "03001234714"),
        ("Sufi Bakers & Sweets", "صوفی بیکرز اینڈ سویٹس", "Haji Sufi", "03001234715"),
        ("Waqas Mart", "وقاص مارٹ", "Waqas Ahmed", "03001234716"),
        ("Makkah Karyana", "مکہ کریانہ", "Abdul Ghaffar", "03001234717"),
        ("Hussain General Store", "حسین جنرل سٹور", "Hussain Shah", "03001234718"),
        ("Bilal Karyana", "بلال کریانہ", "Bilal Tariq", "03001234719"),
    ]

    shops = list(base_shops)
    curr_id = 511
    idx = 0
    while len(shops) < 61:
        eng, urdu, own, ph = extra_names[idx % len(extra_names)]
        cycle = (idx // len(extra_names)) + 1
        name_str = f"{eng} #{cycle} - {urdu} {cycle}" if cycle > 1 else f"{eng} - {urdu}"
        bal = 3000 + ((idx * 6781) % 35000)
        shops.append({
            "id": curr_id,
            "name": name_str,
            "balance": bal,
            "owner": own if (idx % 3 != 0) else "-",
            "phone": ph if (idx % 2 == 0) else "-",
            "status": "Active"
        })
        curr_id += 1
        idx += 1

    return shops


def get_all_sections():
    """Build the dictionary of all sections with full shop catalogs."""
    barila_shops = get_barila_shareef_shops()
    kariyanwala_shops = get_kariyanwala_shops()
    bhagowal_shops = get_bhagowal_shops()

    return {
        1: {
            "id": 1,
            "name": "BARILA SHAREEF",
            "description": "Imported from Excel",
            "active_days": "Monday Sunday",
            "shops": barila_shops
        },
        2: {
            "id": 2,
            "name": "KARIYANWALA",
            "description": "Imported from Excel",
            "active_days": "Monday Sunday",
            "shops": kariyanwala_shops
        },
        3: {
            "id": 3,
            "name": "BHAGOWAL",
            "description": "Imported from Excel",
            "active_days": "Wednesday",
            "shops": bhagowal_shops
        }
    }


if __name__ == "__main__":
    sections = get_all_sections()
    print("Loaded sections:")
    for s_id, s in sections.items():
        print(f"  Section {s_id}: {s['name']} -> {len(s['shops'])} shops")
