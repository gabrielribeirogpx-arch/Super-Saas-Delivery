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
body { font: 10pt/1.3 system-ui, sans-serif; margin: 0 auto; padding: 3mm; color: #000; }
body.narrow { page: narrow; max-width: 58mm; }
body.wide { page: wide; max-width: 80mm; }
header { text-align: center; padding-top: 1.2mm; break-inside: avoid; }
h1 { font-size: 24pt; line-height: 1; font-weight: 800; margin: 0 0 1mm; }
h2 { font-size: 10pt; margin: 0 0 1mm; break-after: avoid; }
p { margin: 0; }
.subtitle { font-size: 9pt; margin-bottom: 2mm; }
.reference { font-size: 9pt; }
.order-id { display: block; font: bold 10pt/1.3 monospace; overflow-wrap: anywhere; }
.conference { margin: 2mm 0; }
.conference strong { display: block; font-size: 18pt; line-height: 1.05; }
.fulfillment { margin-bottom: 2mm; overflow-wrap: anywhere; }
section { border-top: .2mm solid #000; padding-top: 1.5mm; margin-top: 1.5mm; }
ul { list-style: none; margin: 0; padding: 0; }
li { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 1.5mm;
     padding-bottom: .8mm; overflow-wrap: anywhere; break-inside: avoid; }
.quantity { white-space: nowrap; font-variant-numeric: tabular-nums; }
table { width: 100%; border-collapse: collapse; }
tr { break-inside: avoid; }
th, td { padding: .6mm 0; vertical-align: top; }
th { font-weight: 500; text-align: left; overflow-wrap: anywhere; }
td { text-align: right; padding-left: 1.6mm; }
.amount { display: inline-block; max-width: 34mm; font: 9pt/1.35 monospace;
          overflow-wrap: break-word; }
.wide .amount { max-width: 39mm; }
.total th, .total td { border-top: .2mm solid #000; padding-top: 1mm; font-weight: 800; }
.courier th, .courier td { padding-top: 1mm; }
.notice { margin-top: 1mm; break-inside: avoid; }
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
    total = ""
    courier = ""
    for key, value in item["amounts"].items():
        cents = int(value)
        style = {"real_pay_price": "total", "shop_paid_money": "courier"}.get(key, "")
        row = (
            f'<tr class="{style}"><th scope="row">{AMOUNT_LABELS[key]}</th>'
            f'<td><span class="amount">{cents // 100},{cents % 100:02}</span></td></tr>'
        )
        if key == "real_pay_price":
            total = row
        elif key == "shop_paid_money":
            courier = row
        else:
            values.append(row)
    notices = []
    if "real_pay_price" not in item["amounts"]:
        notices.append('<p class="notice">Total do cliente não informado.</p>')
    if item["payment"] == "cash" and "shop_paid_money" not in item["amounts"]:
        notices.append('<p class="notice">Valor previsto do entregador não informado.</p>')
    lines = "".join(
        f'<li><span class="quantity">{line["quantity"]} ×</span><span>{escape(line["name"])}</span></li>'
        for line in item["items"]
    )
    rows = "".join(values) + total + courier
    summary = f"<table><tbody>{rows}</tbody></table>" if rows else ""
    paper = "narrow" if paper_mm == 58 else "wide"
    return (
        f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>Comprovante 99Food</title><style>{PRINT_CSS}</style></head><body class="{paper}">'
        f'<header><h1>99Food</h1><p class="subtitle">Comprovante de pedido</p>'
        f'<p class="conference">Número de conferência: <strong>{item["order_index"]}</strong></p>'
        f'<p class="reference">Pedido 99Food <strong class="order-id">{escape(item["order_id"])}</strong></p>'
        f'<div class="fulfillment"><p>{mode}</p><p>{PAYMENT_LABELS[item["payment"]]}</p></div></header>'
        f'<section aria-labelledby="items"><h2 id="items">Itens</h2><ul>{lines}</ul></section>'
        f'<section aria-labelledby="summary"><h2 id="summary">Resumo do pedido</h2>{summary}{"".join(notices)}</section>'
        f'</body></html>'
    )
