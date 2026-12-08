"""Built-in demo presets showcasing security, Big-O, and maintainability rescues."""

DEMO_PRESETS: list[dict[str, str]] = [
    {
        "id": "sqli_secret",
        "title": "Vulnerable Checkout (SQLi + Secret + eval)",
        "language": "python",
        "filename": "checkout_service.py",
        "code": '''import sqlite3

API_KEY = "sk-live-998877665544332211"

def process_order(user_id, coupon_expr, items=[]):
    conn = sqlite3.connect("orders.db")
    cur = conn.cursor()
    cur.execute(f"SELECT balance FROM users WHERE id = '{user_id}'")
    row = cur.fetchone()
    try:
        discount = eval(coupon_expr)
    except:
        discount = 0
    total = 0
    for item in items:
        for tax in [0.05, 0.12]:
            total += item * (1 + tax)
    return {"balance": row, "total": total - discount}
''',
    },
    {
        "id": "quadratic_perf",
        "title": "Slow O(n²) Duplicate Matcher",
        "language": "python",
        "filename": "matcher.py",
        "code": '''def find_common_users(primary_ids, secondary_ids):
    common = []
    for uid in primary_ids:
        for other in secondary_ids:
            if uid == other:
                if uid not in common:
                    common.append(uid)
    return common
''',
    },
    {
        "id": "js_xss",
        "title": "Frontend XSS & Unsafe Eval (JS)",
        "language": "javascript",
        "filename": "profile_card.js",
        "code": '''function renderUserProfile(userInput, formula) {
  const box = document.getElementById("bio");
  box.innerHTML = "<b>" + userInput + "</b>";
  const bonus = eval(formula);
  return bonus;
}
''',
    },
]
