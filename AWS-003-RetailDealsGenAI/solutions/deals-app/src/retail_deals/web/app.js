// Demo page logic. Output goes into <pre> with textContent, so model text is never run as HTML.
const $ = (id) => document.getElementById(id);

async function call(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return r.json();
}
const show = (id, data) => { $(id).textContent = JSON.stringify(data, null, 2); };
const base = () => ({ store_id: $("store").value, now: $("now").value });

function parseCart(text) {
  const cart = {};
  for (const part of text.split(",")) {
    const [sku, qty] = part.split("=").map((s) => s.trim());
    if (sku) cart[sku] = Number(qty || 1);
  }
  return cart;
}

async function init() {
  const meta = await (await fetch("/api/meta")).json();
  for (const s of meta.stores) $("store").add(new Option(s, s));
  for (const c of meta.customers) $("customer").add(new Option(c, c));
  $("now").value = meta.now;
}

$("home").onclick = async () => show("home-out", await call("/api/home", { ...base(), customer_id: $("customer").value }));
$("checkout").onclick = async () => show("checkout-out", await call("/api/checkout", { ...base(), cart: parseCart($("cart").value) }));
$("nearby").onclick = async () => show("nearby-out", await call("/api/nearby", { now: $("now").value, lat: Number($("lat").value), lon: Number($("lon").value) }));
$("chat").onclick = async () => { $("chat-out").textContent = "thinking..."; show("chat-out", await call("/api/manager/chat", { ...base(), message: $("msg").value })); };
$("rules").onclick = async () => show("rules-out", await call("/api/rules", base()));
$("approve").onclick = async () => show("rules-out", await call("/api/rules/approve", { rule_id: $("rule").value, approver: $("approver").value }));
$("reject").onclick = async () => show("rules-out", await call("/api/rules/reject", { rule_id: $("rule").value, approver: $("approver").value }));
init();
