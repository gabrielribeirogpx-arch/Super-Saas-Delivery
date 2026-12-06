"""Read-only values and thermal layout for the production marketplace."""

import base64
import hashlib
from html import escape

from app.services.food99_production import Food99Unavailable

AMOUNT_LABELS = {
    "order_price": "Subtotal dos itens",
    "items_discount": "Desconto nos itens",
    "coupon_discount": "Cupons informados",
    "store_charged_delivery_price": "Frete original",
    "delivery_discount": "Desconto na entrega",
    "delivery_price": "Frete cobrado do cliente",
    "service_price": "Taxa de serviço",
    "meal_top_up_price": "Complemento do pedido mínimo",
    "real_pay_price": "Total do cliente informado pela 99Food",
    "refund_price": "Reembolso informado",
    "shop_paid_money": "Valor previsto do entregador à loja",
}

PAYMENT_LABELS = {
    "cash": "Dinheiro",
    "online": "Online",
    "offline": "Offline · canal não identificado como dinheiro",
    "unknown": "Forma de pagamento não informada",
}

PRINT_CSS = """@page narrow { size: 58mm 160mm; margin: 3mm; }
@page wide { size: 80mm 160mm; margin: 3mm; }
* { box-sizing: border-box; }
body { font: 11pt/1.35 system-ui, sans-serif; margin: 0 auto; padding: 3mm; color: #111; }
body.narrow { page: narrow; max-width: 58mm; }
body.wide { page: wide; max-width: 80mm; }
h1 { font-size: 14pt; margin: 0 0 2mm; }
p { margin: 0 0 2mm; }
.order-id { display: block; font: bold 11pt/1.4 monospace; overflow-wrap: anywhere; }
ul { list-style: none; margin: 2mm 0 0; padding: 2mm 0 0; border-top: 1px solid; }
li { margin-bottom: 1mm; overflow-wrap: anywhere; break-inside: avoid; }
@media print { body { padding: 0; margin: 0; } }
"""
STYLE_HASH = base64.b64encode(hashlib.sha256(PRINT_CSS.encode()).digest()).decode()


def summarize_payment(order):
    method, channel = order.get("pay_method"), order.get("pay_channel")
    if type(channel) is int and channel == 153:
        payment = "unknown" if type(method) is int and method == 1 else "cash"
    elif type(method) is int and method == 1:
        payment = "online"
    elif type(method) is int and method == 2:
        payment = "offline"
    else:
        payment = "unknown"
    price = order.get("price")
    if price is None:
        return payment, {}
    if not isinstance(price, dict):
        raise Food99Unavailable()
    amounts = {}
    for key in AMOUNT_LABELS:
        if key == "shop_paid_money" and payment != "cash":
            continue
        value = price.get(key)
        if value is None:
            continue
        if type(value) is not int or value < 0:
            raise Food99Unavailable()
        amounts[key] = str(value)
    return payment, amounts


def render_receipt(item, paper_mm):
    mode = {0: "Retirada", 1: "Entrega pela 99Food", 2: "Entrega pela loja"}[item["delivery_type"]]
    values = []
    for key, value in item["amounts"].items():
        cents = int(value)
        values.append(f"<li>{AMOUNT_LABELS[key]}: {cents // 100},{cents % 100:02}</li>")
    if "real_pay_price" not in item["amounts"]:
        values.append("<li>Total do cliente não informado.</li>")
    if item["payment"] == "cash" and "shop_paid_money" not in item["amounts"]:
        values.append("<li>Valor previsto do entregador não informado.</li>")
    lines = "".join(f'<li>{line["quantity"]} × {escape(line["name"])}</li>' for line in item["items"])
    paper = "narrow" if paper_mm == 58 else "wide"
    return (
        f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>Comprovante 99Food</title><style>{PRINT_CSS}</style></head><body class="{paper}">'
        f'<h1>Comprovante 99Food</h1><p>Pedido 99Food <strong class="order-id">{escape(item["order_id"])}</strong></p>'
        f'<p>Número de conferência: <strong>{item["order_index"]}</strong></p>'
        f'<p>{mode}</p><p>{PAYMENT_LABELS[item["payment"]]}</p>'
        f'<ul>{lines}</ul><ul>{"".join(values)}</ul></body></html>'
    )
