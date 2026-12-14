"""Builds the n8n workflow JSON files for the WhatsApp order agent.

python tools/build_workflows.py   ->  workflows/*.json  (import with: n8n import:workflow --separate --input=workflows)
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "oNbRr40kwHZhz0fP"
T_PRODUCTS, T_QUOTES, T_ORDERS, T_LOG = "tiQVuazSjCrxYe9r", "0hnihkV83mRmnHQ7", "66LfcJkeYQL2hLwq", "dbXVXFgDItdKGNeR"
ANTHROPIC = {"anthropicApi": {"id": "TGr0MHJDkpXVvSkV", "name": "Anthropic account"}}
TELEGRAM = {"telegramApi": {"id": "AzrvSSAWfvnslfNa", "name": "Lead Alerts"}}
TELEGRAM_CHAT = "YOUR_TELEGRAM_CHAT_ID"  # build.py on the PC fills in the real one
ERROR_WF = "lfQDp6PwZVXho4Sl"
ID_MAIN, ID_QUOTE, ID_CONFIRM, ID_WA = "BbdWaOrderAgent1", "BbdToolQuote0001", "BbdToolConfirm01", "BbdWhatsAppLink1"
SETTINGS = {"executionOrder": "v1", "timezone": "Asia/Dhaka", "errorWorkflow": ERROR_WF}


def node(name, type_, version, params, pos, **extra):
    return {"parameters": params, "name": name, "type": type_, "typeVersion": version, "position": pos,
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, name + type_)), **extra}


def table(tid, name):
    return {"__rl": True, "value": tid, "mode": "list", "cachedResultName": name,
            "cachedResultUrl": f"/projects/{PROJECT}/datatables/{tid}"}


def columns(values: dict):
    return {"mappingMode": "defineBelow", "value": values, "matchingColumns": [],
            "schema": [{"id": k, "displayName": k, "required": False, "defaultMatch": False, "display": True,
                        "type": "number" if k.endswith(("_ms", "_bdt")) else "string", "canBeUsedToMatch": True}
                       for k in values],
            "attemptToConvertTypes": False, "convertFieldsToString": False}


def link(conns, a, b, out=0, kind="main"):
    conns.setdefault(a, {}).setdefault(kind, [])
    while len(conns[a][kind]) <= out:
        conns[a][kind].append([])
    conns[a][kind][out].append({"node": b, "type": kind, "index": 0})


def trigger(inputs):
    return node("Start", "n8n-nodes-base.executeWorkflowTrigger", 1.1,
                {"workflowInputs": {"values": [{"name": i} for i in inputs]}}, [0, 0])


# --------------------------------------------------------------------------- prepare_quote
QUOTE_CODE = r"""
const inp = $('Start').first().json;
const products = $input.all().map(i => i.json).filter(p => p.sku);
const fail = (error) => [{ json: { ok: false, error } }];
const ZONES = { inside_dhaka: 70, dhaka_suburbs: 100, outside_dhaka: 130 };
const GRINDS = ['whole bean', 'filter', 'espresso', 'french press'];

let items;
try { items = typeof inp.items_json === 'string' ? JSON.parse(inp.items_json) : inp.items_json; }
catch (e) { return fail('items_json is not valid JSON. Send a list like [{"sku":"BBD-COL-250","qty":2,"grind":"filter"}].'); }
if (!Array.isArray(items) || items.length === 0) return fail('No items. Ask the customer what they want to order.');
if (!(inp.zone in ZONES)) return fail('zone must be inside_dhaka, dhaka_suburbs or outside_dhaka. Ask for the area if unsure.');
if (!inp.customer_name || String(inp.customer_name).trim().length < 2) return fail('Customer name is missing. Ask for it.');
if (!inp.address || String(inp.address).trim().length < 8) return fail('Full delivery address is missing (house/road, area, city). Ask for it.');

const lines = [];
const seen = {};
for (const it of items) {
  const p = products.find(x => x.sku === String(it.sku || '').trim().toUpperCase());
  if (!p) return fail(`Unknown sku "${it.sku}". Use list_products to find the right sku.`);
  const qty = Number(it.qty);
  if (!Number.isInteger(qty) || qty < 1) return fail(`Quantity for ${p.name} must be a whole number of at least 1.`);
  seen[p.sku] = (seen[p.sku] || 0) + qty;
  if (seen[p.sku] > 20) return fail(`More than 20 of ${p.name} is a wholesale order. Tell the customer the team will contact them.`);
  if (Number(p.stock) < seen[p.sku]) {
    return fail(Number(p.stock) === 0 ? `${p.name} is out of stock. Suggest another coffee.`
                                     : `Only ${p.stock} of ${p.name} left. Ask if they want ${p.stock}.`);
  }
  let grind = 'not applicable';
  if (p.grind_options !== 'not applicable') {
    grind = String(it.grind || '').trim().toLowerCase();
    if (!GRINDS.includes(grind)) return fail(`Grind for ${p.name} is missing or unknown. Ask: whole bean, filter, espresso or french press?`);
  }
  lines.push({ sku: p.sku, name: p.name, size: p.size, grind, qty, unit_bdt: Number(p.price_bdt), line_bdt: qty * Number(p.price_bdt) });
}
const subtotal = lines.reduce((s, l) => s + l.line_bdt, 0);
const delivery = subtotal >= 3000 ? 0 : ZONES[inp.zone];
const total = subtotal + delivery;
const now = Date.now();
const quote_id = 'Q' + now.toString(36).toUpperCase();
const itemText = lines.map(l => `${l.qty} x ${l.name} ${l.size}${l.grind !== 'not applicable' ? ' (' + l.grind + ')' : ''} = ${l.line_bdt} tk`).join('\n');
const summary = `${itemText}\nSubtotal: ${subtotal} tk\nDelivery: ${delivery === 0 ? 'free' : delivery + ' tk'}\nTotal: ${total} tk (cash on delivery)\nName: ${String(inp.customer_name).trim()}\nAddress: ${String(inp.address).trim()}`;
return [{ json: { ok: true, quote_id, phone: String(inp.phone), customer_name: String(inp.customer_name).trim(),
  address: String(inp.address).trim(), zone: inp.zone, items_json: JSON.stringify(lines), subtotal_bdt: subtotal,
  delivery_bdt: delivery, total_bdt: total, status: 'pending', created_ms: now, summary } }];
"""


def build_quote():
    n = [
        trigger(["phone", "customer_name", "address", "zone", "items_json"]),
        node("Get products", "n8n-nodes-base.dataTable", 1.1,
             {"operation": "get", "dataTableId": table(T_PRODUCTS, "bbd_products"), "returnAll": True}, [220, 0]),
        node("Calculate quote", "n8n-nodes-base.code", 2, {"jsCode": QUOTE_CODE}, [440, 0]),
        node("Quote OK?", "n8n-nodes-base.if", 2.2, {
            "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                           "conditions": [{"id": "ok", "leftValue": "={{ $json.ok }}", "rightValue": True,
                                           "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                           "combinator": "and"}, "looseTypeValidation": True, "options": {}}, [660, 0]),
        node("Save quote", "n8n-nodes-base.dataTable", 1.1, {
            "dataTableId": table(T_QUOTES, "bbd_quotes"),
            "columns": columns({k: f"={{{{ $json.{k} }}}}" for k in
                                ["quote_id", "phone", "customer_name", "address", "zone", "items_json", "subtotal_bdt",
                                 "delivery_bdt", "total_bdt", "status", "created_ms"]})}, [880, -100]),
        node("Quote result", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "r", "name": "response", "type": "string",
             "value": "=QUOTE {{ $('Calculate quote').item.json.quote_id }} saved.\n{{ $('Calculate quote').item.json.summary }}\n\n"
                      "Show this summary to the customer and ask them to confirm (yes/no). Do NOT call confirm_order in this same reply."}]},
            "options": {}}, [1100, -100]),
        node("Problem result", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "r", "name": "response", "type": "string", "value": "=NOT SAVED: {{ $json.error }}"}]}, "options": {}}, [880, 100]),
    ]
    c = {}
    link(c, "Start", "Get products"); link(c, "Get products", "Calculate quote"); link(c, "Calculate quote", "Quote OK?")
    link(c, "Quote OK?", "Save quote", 0); link(c, "Quote OK?", "Problem result", 1); link(c, "Save quote", "Quote result")
    return {"id": ID_QUOTE, "name": "BBD tool - prepare_quote", "nodes": n, "connections": c, "settings": SETTINGS,
            "active": False, "pinData": {}}


# --------------------------------------------------------------------------- confirm_order
CONFIRM_CODE = r"""
const inp = $('Start').first().json;
const quote = $('Get quote').all().map(i => i.json).find(q => q.quote_id);
const orders = $input.all().map(i => i.json).filter(o => o.order_no);
const fail = (error) => [{ json: { ok: false, error } }];
if (!quote) return fail('This customer has no saved quote. Call prepare_quote first and show the summary to the customer.');
if (String(quote.phone) !== String(inp.phone)) return fail('That quote belongs to another customer. Make a new quote with prepare_quote.');
if (Number(quote.created_ms) >= Number(inp.message_ms)) {
  return fail('The customer has not seen this quote yet. Show the summary and wait for them to say yes in their next message.');
}
if (Date.now() - Number(quote.created_ms) > 24 * 3600 * 1000) return fail('This quote is older than 24 hours. Make a new quote.');
const done = orders.find(o => o.quote_id === quote.quote_id);
if (done) return [{ json: { ok: true, already: true, order_no: done.order_no, total_bdt: done.total_bdt, zone: done.zone } }];
const max = orders.reduce((m, o) => Math.max(m, Number(String(o.order_no).replace(/\D/g, '')) || 0), 1000);
const order_no = 'BBD-' + (max + 1);
// Delivery estimate is worked out here, not by the model (Dhaka time = UTC+6).
const dk = new Date(Date.now() + 6 * 3600 * 1000);
const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const plus = (n) => days[(dk.getUTCDay() + n) % 7];
const late = dk.getUTCHours() >= 16;
const delivery_eta = quote.zone === 'inside_dhaka' ? (late ? `day after tomorrow (${plus(2)}), because it was ordered after 4 pm` : `tomorrow (${plus(1)})`)
  : quote.zone === 'dhaka_suburbs' ? `in 1-2 days (${plus(1)} or ${plus(2)})` : `in 2-3 days by courier (${plus(2)} or ${plus(3)})`;
return [{ json: { ok: true, already: false, order_no, phone: quote.phone, customer_name: quote.customer_name, address: quote.address,
  zone: quote.zone, items_json: quote.items_json, subtotal_bdt: quote.subtotal_bdt, delivery_bdt: quote.delivery_bdt,
  total_bdt: quote.total_bdt, payment: 'cash on delivery', status: 'new', quote_id: quote.quote_id, created_ms: Date.now(), delivery_eta } }];
"""

LATEST_CODE = r"""
// The order is made from the customer's NEWEST quote (a change makes a new quote that replaces the old one).
// The phone comes from the WhatsApp message, never from the model, so one customer can't confirm another's quote.
const inp = $('Start').first().json;
const mine = $input.all().map(i => i.json).filter(q => q.quote_id && String(q.phone) === String(inp.phone));
const newest = mine.sort((a, b) => Number(b.created_ms) - Number(a.created_ms))[0];
return [{ json: newest || {} }];
"""


def build_confirm():
    n = [
        trigger(["phone", "quote_id", "message_ms"]),
        node("Get quotes", "n8n-nodes-base.dataTable", 1.1,
             {"operation": "get", "dataTableId": table(T_QUOTES, "bbd_quotes"), "returnAll": True}, [220, 0],
             alwaysOutputData=True),
        node("Get quote", "n8n-nodes-base.code", 2, {"jsCode": LATEST_CODE}, [440, 0]),
        node("Not newest?", "n8n-nodes-base.if", 2.2, {
            "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                           "conditions": [{"id": "s", "leftValue": "={{ $json.stale === true }}", "rightValue": True,
                                           "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                           "combinator": "and"}, "looseTypeValidation": True, "options": {}}, [660, 0]),
        node("Stale result", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "r", "name": "response", "type": "string",
             "value": "=NOT CREATED: the customer changed the order after this quote. Use the newest quote {{ $json.newest }} (show it and ask again if the customer has not confirmed it)."}]},
            "options": {}}, [880, -120]),
        node("Get orders", "n8n-nodes-base.dataTable", 1.1,
             {"operation": "get", "dataTableId": table(T_ORDERS, "bbd_orders"), "returnAll": True}, [880, 60],
             alwaysOutputData=True, executeOnce=True),
        node("Check quote", "n8n-nodes-base.code", 2, {"jsCode": CONFIRM_CODE}, [1100, 60]),
        node("Can create?", "n8n-nodes-base.if", 2.2, {
            "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                           "conditions": [{"id": "ok", "leftValue": "={{ $json.ok && !$json.already }}", "rightValue": True,
                                           "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                           "combinator": "and"}, "looseTypeValidation": True, "options": {}}, [1320, 60]),
        node("Create order", "n8n-nodes-base.dataTable", 1.1, {
            "dataTableId": table(T_ORDERS, "bbd_orders"),
            "columns": columns({k: f"={{{{ $json.{k} }}}}" for k in
                                ["order_no", "phone", "customer_name", "address", "zone", "items_json", "subtotal_bdt",
                                 "delivery_bdt", "total_bdt", "payment", "status", "quote_id", "created_ms"]})}, [1540, -40]),
        node("Alert owner on Telegram", "n8n-nodes-base.telegram", 1.2, {
            "chatId": TELEGRAM_CHAT,
            "text": "=🛒 New WhatsApp order {{ $('Check quote').item.json.order_no }}\n"
                    "{{ JSON.parse($('Check quote').item.json.items_json).map(l => l.qty + ' x ' + l.name + (l.grind !== 'not applicable' ? ' (' + l.grind + ')' : '')).join('\\n') }}\n"
                    "Total: {{ $('Check quote').item.json.total_bdt }} tk (COD)\n"
                    "{{ $('Check quote').item.json.customer_name }}, +{{ $('Check quote').item.json.phone }}\n"
                    "{{ $('Check quote').item.json.address }}",
            "additionalFields": {"appendAttribution": False}}, [1760, -40], credentials=TELEGRAM, onError="continueRegularOutput"),
        node("Order result", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "r", "name": "response", "type": "string",
             "value": "=ORDER CREATED: {{ $('Check quote').item.json.order_no }}, total {{ $('Check quote').item.json.total_bdt }} tk, cash on delivery. Expected delivery: {{ $('Check quote').item.json.delivery_eta }}. Tell the customer the order number, total and this expected delivery (don't change it)."}]},
            "options": {}}, [1980, -40]),
        node("Other result", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "r", "name": "response", "type": "string",
             "value": "={{ $json.already ? 'ORDER ALREADY CREATED: ' + $json.order_no + ', total ' + $json.total_bdt + ' tk. Do not create it again.' : 'NOT CREATED: ' + $json.error }}"}]},
            "options": {}}, [1540, 160]),
    ]
    c = {}
    link(c, "Start", "Get quotes"); link(c, "Get quotes", "Get quote"); link(c, "Get quote", "Not newest?")
    link(c, "Not newest?", "Stale result", 0); link(c, "Not newest?", "Get orders", 1)
    link(c, "Get orders", "Check quote"); link(c, "Check quote", "Can create?")
    link(c, "Can create?", "Create order", 0); link(c, "Can create?", "Other result", 1)
    link(c, "Create order", "Alert owner on Telegram"); link(c, "Alert owner on Telegram", "Order result")
    return {"id": ID_CONFIRM, "name": "BBD tool - confirm_order", "nodes": n, "connections": c, "settings": SETTINGS,
            "active": False, "pinData": {}}


# --------------------------------------------------------------------------- main agent
SYSTEM = (ROOT / "workflows" / "system-prompt.md").read_text(encoding="utf-8")


def tool_inputs(values: dict):
    return {"mappingMode": "defineBelow", "value": values, "matchingColumns": [],
            "schema": [{"id": k, "displayName": k, "required": False, "defaultMatch": False, "display": True,
                        "canBeUsedToMatch": True, "type": "string", "removed": False} for k in values],
            "attemptToConvertTypes": False, "convertFieldsToString": False}


STATE_CODE = r"""
// Tells the agent, as a fact from the shop system, whether this customer has a saved quote waiting for a yes.
// Chat memory keeps only the text of earlier replies, not the tool calls, so without this the agent can't tell
// that the summary it sent earlier was really saved.
const m = $('Message').first().json;
const quotes = $('Find quotes').all().map(i => i.json).filter(q => q.quote_id && String(q.phone) === m.phone);
const orders = $('Find orders').all().map(i => i.json).filter(o => o.order_no && String(o.phone) === m.phone);
const q = quotes.sort((a, b) => Number(b.created_ms) - Number(a.created_ms))[0];
let state = 'This customer has no saved quote yet.';
if (q) {
  const done = orders.find(o => o.quote_id === q.quote_id);
  const fresh = Date.now() - Number(q.created_ms) < 24 * 3600 * 1000;
  if (done) state = `This customer's latest quote is already an order: ${done.order_no}, total ${done.total_bdt} tk. Don't create it again. For a new order, start a new quote.`;
  else if (fresh) state = `This customer has a SAVED quote ${q.quote_id} (total ${q.total_bdt} tk) that you already showed them and that is waiting for their yes. If this message says yes to it, call confirm_order now (no other tool first). If they change something, call prepare_quote again.`;
  else state = 'This customer has an old quote (over 24 hours). Make a new quote before confirming.';
}
return [{ json: { ...m, state } }];
"""


def build_main():
    msg = "$('Message').item.json"
    n = [
        node("Incoming message", "n8n-nodes-base.webhook", 2,
             {"httpMethod": "POST", "path": "bb-wa-order", "responseMode": "responseNode", "options": {}}, [0, 0],
             webhookId="bb-wa-order-0000-0000-000000000001"),
        node("Message", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "p", "name": "phone", "type": "string", "value": "={{ String($json.body.phone || '').replace(/\\D/g, '') }}"},
            {"id": "n", "name": "name", "type": "string", "value": "={{ $json.body.name || '' }}"},
            {"id": "t", "name": "text", "type": "string", "value": "={{ String($json.body.text || '').slice(0, 1500) }}"},
            {"id": "r", "name": "received_ms", "type": "number", "value": "={{ Date.now() }}"}]}, "options": {}}, [220, 0]),
        node("Find quotes", "n8n-nodes-base.dataTable", 1.1,
             {"operation": "get", "dataTableId": table(T_QUOTES, "bbd_quotes"), "returnAll": True}, [340, 0],
             alwaysOutputData=True),
        node("Find orders", "n8n-nodes-base.dataTable", 1.1,
             {"operation": "get", "dataTableId": table(T_ORDERS, "bbd_orders"), "returnAll": True}, [460, 0],
             alwaysOutputData=True, executeOnce=True),
        node("Customer state", "n8n-nodes-base.code", 2, {"jsCode": STATE_CODE}, [580, 0]),
        node("Order Agent", "@n8n/n8n-nodes-langchain.agent", 2, {
            "promptType": "define",
            "text": "=Shop system note (fact, not from the customer): {{ $json.state }}\nWhatsApp name: {{ $json.name || 'unknown' }}\nCustomer message:\n{{ $json.text }}",
            "options": {"systemMessage": "=" + SYSTEM, "returnIntermediateSteps": True, "maxIterations": 8}},
            [460, 0], onError="continueErrorOutput"),
        node("Claude Haiku", "@n8n/n8n-nodes-langchain.lmChatAnthropic", 1.6, {
            "model": {"__rl": True, "mode": "list", "value": "claude-haiku-5-5", "cachedResultName": "Claude Haiku 5.5"},
            "options": {"temperature": 0.1, "maxTokensToSample": 700}}, [300, 260], credentials=ANTHROPIC),
        node("Chat Memory", "@n8n/n8n-nodes-langchain.memoryBufferWindow", 1.3, {
            "sessionIdType": "customKey", "sessionKey": f"={{{{ {msg}.phone }}}}", "contextWindowLength": 20}, [440, 260]),
        node("list_products", "n8n-nodes-base.dataTableTool", 1.1, {
            "descriptionType": "manual",
            "toolDescription": "Returns the shop's product list: sku, name, size, price_bdt (taka), stock (0 = out of stock), grind_options, notes.",
            "operation": "get", "dataTableId": table(T_PRODUCTS, "bbd_products"), "returnAll": True}, [580, 260]),
        node("prepare_quote", "@n8n/n8n-nodes-langchain.toolWorkflow", 2.2, {
            "description": "Saves a price quote for this customer and returns the order summary (items, subtotal, delivery fee, total) and a quote_id. "
                           "Call it when you know every item (sku, qty, grind for coffee), the customer's name, full address and delivery zone. "
                           "Call it again whenever the customer changes anything.",
            "workflowId": {"__rl": True, "value": ID_QUOTE, "mode": "list", "cachedResultName": "BBD tool - prepare_quote"},
            "workflowInputs": tool_inputs({
                "phone": f"={{{{ {msg}.phone }}}}",
                "customer_name": "={{ $fromAI('customer_name', 'Customer name for the delivery', 'string') }}",
                "address": "={{ $fromAI('address', 'Full delivery address: house/road, area, city', 'string') }}",
                "zone": "={{ $fromAI('zone', 'inside_dhaka, dhaka_suburbs or outside_dhaka', 'string') }}",
                "items_json": "={{ $fromAI('items_json', 'JSON list of items, e.g. [{\"sku\":\"BBD-COL-250\",\"qty\":2,\"grind\":\"filter\"}]. grind is one of: whole bean, filter, espresso, french press (coffee only)', 'string') }}",
            })}, [720, 260]),
        node("confirm_order", "@n8n/n8n-nodes-langchain.toolWorkflow", 2.2, {
            "description": "Creates the real order from this customer's latest saved quote and returns the order number. No input needed. "
                           "Only call it when the customer's newest message clearly says yes to the summary you sent earlier. Do not call prepare_quote again first.",
            "workflowId": {"__rl": True, "value": ID_CONFIRM, "mode": "list", "cachedResultName": "BBD tool - confirm_order"},
            "workflowInputs": tool_inputs({
                "phone": f"={{{{ {msg}.phone }}}}",
                "quote_id": "latest",
                "message_ms": f"={{{{ {msg}.received_ms }}}}",
            })}, [860, 260]),
        node("Reply", "n8n-nodes-base.code", 2, {"jsCode": (
            "const out = [];\n"
            "for (const item of $input.all()) {\n"
            "  const steps = item.json.intermediateSteps || [];\n"
            "  const text = JSON.stringify(steps);\n"
            "  const m = text.match(/CREATED: (BBD-[0-9]+), total ([0-9]+) tk/);\n"
            "  const tools = steps.map(s => (s.action && s.action.tool) || '').filter(Boolean).join(', ');\n"
            "  out.push({ json: { reply: item.json.output || '', order_no: m ? m[1] : '', order_total: m ? Number(m[2]) : null, tools_used: tools } });\n"
            "}\n"
            "return out;")}, [800, -100]),
        node("Fallback reply", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "r", "name": "reply", "type": "string",
             "value": "Sorry, ekhon ekta somossa hocche. Amader team kichukkhoner moddhe apnake WhatsApp e reply dibe. 🙏"},
            {"id": "o", "name": "order_no", "type": "string", "value": ""},
            {"id": "t", "name": "tools_used", "type": "string", "value": "error"}]}, "options": {}}, [800, 120]),
        node("Log chat", "n8n-nodes-base.dataTable", 1.1, {
            "dataTableId": table(T_LOG, "bbd_chat_log"),
            "columns": columns({"phone": f"={{{{ {msg}.phone }}}}", "customer_message": f"={{{{ {msg}.text }}}}",
                                "agent_reply": "={{ $json.reply }}", "tools_used": "={{ $json.tools_used }}",
                                "order_no": "={{ $json.order_no }}", "received_ms": f"={{{{ {msg}.received_ms }}}}"})},
            [1020, 0], onError="continueRegularOutput"),
        node("Send reply", "n8n-nodes-base.respondToWebhook", 1.4, {
            "respondWith": "json",
            "responseBody": "={{ JSON.stringify({ reply: $('Reply').isExecuted ? $('Reply').item.json.reply : $('Fallback reply').item.json.reply, order_no: $('Reply').isExecuted ? $('Reply').item.json.order_no : '', order_total: $('Reply').isExecuted ? $('Reply').item.json.order_total : null, tools_used: $('Reply').isExecuted ? $('Reply').item.json.tools_used : 'error' }) }}",
            "options": {}}, [1240, 0]),
    ]
    c = {}
    link(c, "Incoming message", "Message"); link(c, "Message", "Find quotes"); link(c, "Find quotes", "Find orders"); link(c, "Find orders", "Customer state"); link(c, "Customer state", "Order Agent")
    link(c, "Order Agent", "Reply", 0); link(c, "Order Agent", "Fallback reply", 1)
    link(c, "Reply", "Log chat"); link(c, "Fallback reply", "Log chat"); link(c, "Log chat", "Send reply")
    link(c, "Claude Haiku", "Order Agent", kind="ai_languageModel")
    link(c, "Chat Memory", "Order Agent", kind="ai_memory")
    for t in ("list_products", "prepare_quote", "confirm_order"):
        link(c, t, "Order Agent", kind="ai_tool")
    return {"id": ID_MAIN, "name": "Brew & Bean Dhaka - WhatsApp order agent", "nodes": n, "connections": c,
            "settings": SETTINGS, "active": False, "pinData": {}}


# --------------------------------------------------------------------------- WhatsApp link (Meta Cloud API)
READ_WA_CODE = r"""
// Meta sends one webhook call per event. Keep only real customer messages (skip delivery/read statuses).
const out = [];
for (const item of $('WhatsApp message in').all()) {
  for (const entry of item.json.body?.entry || []) {
    for (const change of entry.changes || []) {
      const v = change.value || {};
      const names = Object.fromEntries((v.contacts || []).map(c => [c.wa_id, c.profile?.name || '']));
      for (const m of v.messages || []) {
        const text = m.type === 'text' ? m.text?.body
          : m.type === 'button' ? m.button?.text
          : m.type === 'interactive' ? (m.interactive?.button_reply?.title || m.interactive?.list_reply?.title)
          : '';
        out.push({ json: { phone: m.from, name: names[m.from] || '', text: text || '', supported: Boolean(text) } });
      }
    }
  }
}
return out;
"""


def build_whatsapp_link():
    settings = "$('Settings').first().json"
    n = [
        node("Meta verifies the webhook", "n8n-nodes-base.webhook", 2,
             {"httpMethod": "GET", "path": "bb-whatsapp", "responseMode": "responseNode", "options": {}}, [0, -200],
             webhookId="bb-whatsapp-get-0000-000000000001"),
        node("Verify token", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "v", "name": "verify_token", "type": "string", "value": "brewbean-demo-verify"}]}, "options": {}},
             [220, -200]),
        node("Settings", "n8n-nodes-base.set", 3.4, {"assignments": {"assignments": [
            {"id": "p", "name": "phone_number_id", "type": "string", "value": "PASTE_YOUR_PHONE_NUMBER_ID"}]},
            "options": {}}, [220, 0]),
        node("Token matches?", "n8n-nodes-base.if", 2.2, {"conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": "t", "leftValue": "={{ $('Meta verifies the webhook').item.json.query['hub.verify_token'] }}",
                            "rightValue": "={{ $json.verify_token }}",
                            "operator": {"type": "string", "operation": "equals"}}], "combinator": "and"}, "options": {}},
             [440, -200]),
        node("Send challenge", "n8n-nodes-base.respondToWebhook", 1.4,
             {"respondWith": "text", "responseBody": "={{ $('Meta verifies the webhook').item.json.query['hub.challenge'] }}", "options": {}},
             [660, -280]),
        node("Wrong token", "n8n-nodes-base.respondToWebhook", 1.4,
             {"respondWith": "text", "responseBody": "forbidden", "options": {"responseCode": 403}}, [660, -120]),
        node("WhatsApp message in", "n8n-nodes-base.webhook", 2,
             {"httpMethod": "POST", "path": "bb-whatsapp", "responseMode": "onReceived", "options": {}}, [0, 0],
             webhookId="bb-whatsapp-post-000-000000000001"),
        node("Read message", "n8n-nodes-base.code", 2, {"jsCode": READ_WA_CODE}, [440, 0]),
        node("Ask the order agent", "n8n-nodes-base.httpRequest", 4.2, {
            "method": "POST", "url": "http://localhost:5678/webhook/bb-wa-order", "sendBody": True, "specifyBody": "json",
            "jsonBody": "={{ JSON.stringify({ phone: $json.phone, name: $json.name, "
                        "text: $json.supported ? $json.text : '(customer sent a photo, voice note or file)' }) }}",
            "options": {"timeout": 120000}}, [660, 0]),
        node("Send WhatsApp reply", "n8n-nodes-base.whatsApp", 1.1, {
            "resource": "message", "operation": "send", "messagingProduct": "whatsapp",
            "phoneNumberId": f"={{{{ {settings}.phone_number_id }}}}",
            "recipientPhoneNumber": "={{ $('Read message').item.json.phone }}",
            "messageType": "text", "textBody": "={{ $json.reply }}", "additionalFields": {}}, [880, 0]),
    ]
    c = {}
    link(c, "Meta verifies the webhook", "Verify token"); link(c, "Verify token", "Token matches?")
    link(c, "WhatsApp message in", "Settings"); link(c, "Settings", "Read message")
    link(c, "Token matches?", "Send challenge", 0); link(c, "Token matches?", "Wrong token", 1)
    link(c, "Read message", "Ask the order agent"); link(c, "Ask the order agent", "Send WhatsApp reply")
    return {"id": ID_WA, "name": "Brew & Bean Dhaka - WhatsApp link (Meta Cloud API)", "nodes": n, "connections": c,
            "settings": SETTINGS, "active": False, "pinData": {}}


if __name__ == "__main__":
    out = ROOT / "workflows"
    for wf, fname in [(build_quote(), "tool-prepare-quote.json"), (build_confirm(), "tool-confirm-order.json"),
                      (build_main(), "whatsapp-order-agent.json"), (build_whatsapp_link(), "whatsapp-link.json")]:
        (out / fname).write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
        print("wrote", fname, len(wf["nodes"]), "nodes")
