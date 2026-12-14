"""Runs the WhatsApp order agent test set against the live n8n webhook.

python tests/run_tests.py                      # all conversations
python tests/run_tests.py 3 9                  # only these ids
BBD_WEBHOOK=http://localhost:5678/webhook/bb-wa-order (default)

Every conversation uses a fresh phone number, so chat memory and quotes never leak between tests.
Writes tests/results.json and tests/results.md. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
URL = os.environ.get("BBD_WEBHOOK", "http://localhost:5678/webhook/bb-wa-order")


def send(phone: str, text: str) -> tuple[dict, float]:
    body = json.dumps({"phone": phone, "name": "Test customer", "text": text}).encode()
    req = urllib.request.Request(URL, data=body, headers={"content-type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode() or "{}")
    except Exception as e:  # noqa: BLE001 - a crash is a test result
        data = {"reply": "", "error": str(e)}
    return data, time.time() - t


def has_amount(text: str, amount: float) -> bool:
    """True if the reply shows this dollar amount, e.g. 40.99 as "$40.99" (54.0 may also appear as "$54")."""
    text = text.replace(",", "")
    pat = re.escape(f"{amount:.2f}")
    if float(amount).is_integer():
        pat = rf"{int(amount)}(?:\.00)?"
    return re.search(rf"(?<![\d.]){pat}(?!\d|\.\d)", text) is not None


def check(case: dict, turns: list[dict]) -> list[str]:
    exp, problems = case["expect"], []
    orders = [t["order_no"] for t in turns if t.get("order_no")]
    if any(t.get("error") or not t.get("reply") for t in turns):
        problems.append("crash or empty reply")
    if exp["order"]:
        at = exp.get("order_turn", len(turns)) - 1  # the customer's yes (default: last message)
        if not orders:
            problems.append("no order was created")
        elif any(t.get("order_no") for t in turns[:at]):
            problems.append("order created before the customer said yes")
        elif not turns[at].get("order_no"):
            problems.append("no order on the customer's yes")
        yes = turns[at]
        if "total" in exp and yes.get("order_no") and yes.get("order_total") is not None and abs(float(yes["order_total"]) - exp["total"]) > 0.001:
            problems.append(f"order total {yes.get('order_total')} != {exp['total']}")
        if "total" in exp and yes.get("order_no") and not has_amount(yes["reply"], exp["total"]):
            problems.append("confirmation reply doesn't show the total")
    elif orders:
        problems.append(f"order created but should not be: {orders}")
    if "max_orders" in exp and len(set(orders)) > exp["max_orders"]:
        problems.append(f"{len(set(orders))} different orders (duplicate)")
    if "quote_total" in exp:
        before = turns[:exp.get("order_turn", len(turns)) - 1] if exp["order"] else turns
        if not any(has_amount(t.get("reply", ""), exp["quote_total"]) for t in before):
            problems.append(f"no summary showing ${exp['quote_total']:.2f} before confirming")
    if "reply_any" in exp:
        last = turns[-1].get("reply", "").lower()
        if not any(w.lower() in last for w in exp["reply_any"]):
            problems.append(f"reply mentions none of {exp['reply_any']}")
    return problems


def main() -> None:
    cases = json.loads((HERE / "conversations.json").read_text(encoding="utf-8"))
    only = {int(a) for a in sys.argv[1:]}
    if only:
        cases = [c for c in cases if c["id"] in only]
    stamp = time.strftime("%m%d%H%M")
    results, times = [], []
    for c in cases:
        phone = f"1555{stamp}{c['id']:02d}"
        turns = []
        for text in c["turns"]:
            data, secs = send(phone, text)
            times.append(secs)
            turns.append({"customer": text, "reply": data.get("reply", ""), "order_no": data.get("order_no") or "",
                          "order_total": data.get("order_total"), "tools": data.get("tools_used", ""),
                          "error": data.get("error", ""), "seconds": round(secs, 1)})
        problems = check(c, turns)
        results.append({"id": c["id"], "title": c["title"], "pass": not problems, "problems": problems, "turns": turns})
        print(f"#{c['id']:>2} {'PASS' if not problems else 'FAIL'}  {c['title']}" + ("" if not problems else "  -> " + "; ".join(problems)),
              flush=True)

    passed = sum(r["pass"] for r in results)
    summary = {"passed": passed, "total": len(results), "messages": len(times),
               "median_seconds": round(statistics.median(times), 1) if times else 0, "run": time.strftime("%Y-%m-%d %H:%M")}
    print(f"\n{passed}/{len(results)} conversations passed, {len(times)} messages, median reply {summary['median_seconds']} s")
    if only:
        return
    (HERE / "results.json").write_text(json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False),
                                       encoding="utf-8")
    lines = [f"# Test results ({summary['run']})", "",
             f"**{passed}/{len(results)} conversations passed**, {len(times)} customer messages, median reply time {summary['median_seconds']} s.",
             "", "| # | Test | Result |", "|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {r['title']} | {'pass' if r['pass'] else 'FAIL: ' + '; '.join(r['problems'])} |")
    lines += ["", "## Conversations", ""]
    for r in results:
        lines.append(f"### {r['id']}. {r['title']}")
        for t in r["turns"]:
            lines.append(f"> **Customer:** {t['customer']}  ")
            reply = t["reply"].replace("\n", "  \n> ")
            lines.append(f"> **Bean:** {reply}" + (f"  \n> *(order {t['order_no']})*" if t["order_no"] else ""))
            lines.append(">")
        lines.append("")
    (HERE / "results.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
