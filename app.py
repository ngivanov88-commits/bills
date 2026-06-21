from __future__ import annotations

import html
import json
import socketserver
import urllib.parse
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from xml.etree import ElementTree

from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing


ROOT = Path(__file__).resolve().parent
PORT = 8765

ROSPATENT = {
    "name": "Межрегиональное операционное УФК (Федеральная служба по интеллектуальной собственности)",
    "personal_acc": "03100643000000019500",
    "bank_name": "Операционный департамент Банка России//Межрегиональное операционное УФК г. Москва",
    "bic": "024501901",
    "corresp_acc": "40102810045370000002",
    "payee_inn": "7730176088",
    "kpp": "773001001",
    "cbc": "16811505020016000140",
    "oktmo": "45318000",
}

FEE_21 = {
    "point": "2.1",
    "title": "Регистрация заявки на товарный знак и формальная экспертиза",
    "base": 4000,
    "per_extra_class": 1000,
}

FEE_24 = {
    "point": "2.4",
    "title": "Экспертиза обозначения, заявленного в качестве товарного знака",
    "base": 13000,
    "per_extra_class": 2500,
    "per_extra_item": 500,
    "included_items_per_class": 10,
}


def calculate_fee_21(class_count: int, enabled: bool = True) -> int:
    if not enabled or class_count <= 0:
        return 0
    return FEE_21["base"] + max(0, class_count - 1) * FEE_21["per_extra_class"]


def calculate_fee_24(item_counts: list[int], enabled: bool = True) -> int:
    if not enabled or not item_counts:
        return 0
    extra_classes = max(0, len(item_counts) - 1) * FEE_24["per_extra_class"]
    extra_items = sum(
        max(0, int(count) - FEE_24["included_items_per_class"]) * FEE_24["per_extra_item"]
        for count in item_counts
    )
    return FEE_24["base"] + extra_classes + extra_items


def calculate_total(rows: list[dict[str, object]], use21: bool = True, use24: bool = True) -> dict[str, int]:
    item_counts = [int(row.get("itemsCount") or 0) for row in rows if str(row.get("classNo") or "").strip()]
    fee21 = calculate_fee_21(len(item_counts), use21)
    fee24 = calculate_fee_24(item_counts, use24)
    return {"fee21": fee21, "fee24": fee24, "total": fee21 + fee24}


def parse_xml_classes() -> list[dict[str, object]]:
    classes: list[dict[str, object]] = []
    for path in sorted(ROOT.glob("*.xml")):
        try:
            tree = ElementTree.parse(path)
        except ElementTree.ParseError:
            continue
        for group in tree.findall(".//GSGR"):
            class_no = (group.findtext("NICCLAI") or "").strip()
            goods = (group.findtext("GSTERMRU") or "").strip()
            if not class_no:
                continue
            items = [item.strip() for item in goods.split(";") if item.strip()]
            classes.append(
                {
                    "source": path.name,
                    "classNo": class_no,
                    "itemsCount": len(items),
                    "goods": goods,
                }
            )
    return classes


def build_qr_payload(data: dict[str, object]) -> str:
    amount_rub = int(data.get("amountRub") or 0)
    purpose = str(data.get("purpose") or "").strip()
    payer = str(data.get("payerName") or "").strip()
    payer_address = str(data.get("payerAddress") or "").strip()
    payer_inn = str(data.get("payerInn") or "").strip()

    fields = [
        ("Name", ROSPATENT["name"]),
        ("PersonalAcc", ROSPATENT["personal_acc"]),
        ("BankName", ROSPATENT["bank_name"]),
        ("BIC", ROSPATENT["bic"]),
        ("CorrespAcc", ROSPATENT["corresp_acc"]),
        ("PayeeINN", ROSPATENT["payee_inn"]),
        ("KPP", ROSPATENT["kpp"]),
        ("CBC", ROSPATENT["cbc"]),
        ("OKTMO", ROSPATENT["oktmo"]),
        ("PaytReason", "0"),
        ("TaxPeriod", "0"),
        ("DocNo", "0"),
        ("DocDate", "0"),
        ("Sum", str(amount_rub * 100)),
        ("Purpose", purpose),
        ("PayerAddress", payer_address),
    ]
    if payer:
        fields.append(("LastName", payer))
    if payer_inn:
        fields.append(("PayerINN", payer_inn))

    cleaned = []
    for key, value in fields:
        value = str(value).replace("|", " ").replace("\n", " ").strip()
        cleaned.append(f"{key}={value}")
    return "ST00012|" + "|".join(cleaned)


def make_qr_svg(payload: str, size: int = 244) -> str:
    widget = qr.QrCodeWidget(payload)
    bounds = widget.getBounds()
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    drawing = Drawing(
        size,
        size,
        transform=[size / width, 0, 0, size / height, 0, 0],
    )
    drawing.add(widget)
    svg = renderSVG.drawToString(drawing)
    if isinstance(svg, bytes):
        svg = svg.decode("utf-8")
    return svg.replace("\n", "")


INDEX_HTML = r"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>QR-счет пошлин Роспатента</title>
  <style>
    :root {
      --ink: #17202a;
      --muted: #607080;
      --line: #d9e0e7;
      --panel: #f7f9fb;
      --accent: #0b6bcb;
      --accent-dark: #064b91;
      --paper: #ffffff;
      --ok: #107548;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Arial, sans-serif;
      color: var(--ink);
      background: #eef2f6;
      letter-spacing: 0;
    }
    header {
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      padding: 18px 24px;
    }
    header h1 { margin: 0; font-size: 22px; }
    header p { margin: 6px 0 0; color: var(--muted); font-size: 14px; }
    main {
      display: grid;
      grid-template-columns: minmax(360px, 520px) minmax(420px, 1fr);
      gap: 18px;
      padding: 18px;
      max-width: 1360px;
      margin: 0 auto;
    }
    section {
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
    }
    h2 { margin: 0 0 12px; font-size: 17px; }
    label { display: block; font-size: 13px; color: #354657; margin: 10px 0 5px; }
    input, textarea, select {
      width: 100%;
      border: 1px solid #b8c4d1;
      border-radius: 6px;
      padding: 9px 10px;
      font: inherit;
      background: #fff;
    }
    textarea { min-height: 70px; resize: vertical; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .checks {
      display: flex;
      gap: 14px;
      align-items: center;
      flex-wrap: wrap;
      margin: 6px 0 4px;
    }
    .checks label {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin: 0;
      color: var(--ink);
    }
    .checks input { width: auto; }
    table { width: 100%; border-collapse: collapse; margin-top: 8px; }
    th, td { border-bottom: 1px solid var(--line); padding: 7px 5px; text-align: left; font-size: 13px; }
    th { color: var(--muted); font-weight: 600; }
    td input { padding: 7px 8px; }
    .toolbar { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
    button {
      border: 1px solid var(--accent);
      background: var(--accent);
      color: #fff;
      border-radius: 6px;
      padding: 9px 12px;
      cursor: pointer;
      font: inherit;
    }
    button.secondary { background: #fff; color: var(--accent-dark); }
    button:active { transform: translateY(1px); }
    .summary {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
      margin: 12px 0;
    }
    .metric {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px;
    }
    .metric span { display: block; color: var(--muted); font-size: 12px; }
    .metric strong { display: block; font-size: 20px; margin-top: 3px; }
    .invoice {
      background: #fff;
      min-height: 700px;
      color: #111;
    }
    .invoice-head {
      display: grid;
      grid-template-columns: 1fr 260px;
      gap: 16px;
      align-items: start;
      border-bottom: 2px solid #111;
      padding-bottom: 14px;
      margin-bottom: 14px;
    }
    .invoice h2 { font-size: 20px; margin-bottom: 6px; }
    .qrbox {
      width: 260px;
      min-height: 260px;
      border: 1px solid #111;
      display: grid;
      place-items: center;
      padding: 7px;
      background: #fff;
    }
    .small { font-size: 12px; color: var(--muted); line-height: 1.45; }
    .notice {
      margin-top: 12px;
      padding: 10px;
      background: #f1f8f5;
      border: 1px solid #b9dfcd;
      border-radius: 8px;
      color: var(--ok);
      font-size: 13px;
    }
    .payload {
      word-break: break-all;
      white-space: pre-wrap;
      background: #f6f6f6;
      border: 1px solid #ddd;
      padding: 8px;
      border-radius: 6px;
      font-size: 11px;
      max-height: 110px;
      overflow: auto;
    }
    @media (max-width: 920px) {
      main { grid-template-columns: 1fr; }
      .invoice-head { grid-template-columns: 1fr; }
      .qrbox { width: 244px; }
    }
    @media print {
      body { background: #fff; }
      header, .form-panel { display: none; }
      main { display: block; max-width: none; padding: 0; }
      section { border: 0; border-radius: 0; padding: 0; }
      .invoice { min-height: 0; }
      .payload-wrap { display: none; }
      button { display: none; }
    }
  </style>
</head>
<body>
  <header>
    <h1>QR-счет на уплату пошлин Роспатента</h1>
    <p>Пункты 2.1 и 2.4 приложения N 1 к Положению о патентных и иных пошлинах. Реквизиты и ставки зафиксированы по официальным страницам Роспатента.</p>
  </header>
  <main>
    <section class="form-panel">
      <h2>Данные платежа</h2>
      <div class="row">
        <div>
          <label>Дата счета</label>
          <input id="date" type="date">
        </div>
        <div>
          <label>Номер счета</label>
          <input id="invoiceNo" placeholder="например, 2026-001">
        </div>
      </div>
      <label>Заявитель</label>
      <input id="applicant" placeholder="ООО / ИП / ФИО заявителя">
      <label>Плательщик для QR</label>
      <input id="payerName" placeholder="обычно совпадает с заявителем">
      <div class="row">
        <div>
          <label>ИНН плательщика</label>
          <input id="payerInn" placeholder="необязательно">
        </div>
        <div>
          <label>Номер заявки</label>
          <input id="applicationNo" placeholder="если уже присвоен">
        </div>
      </div>
      <label>Адрес плательщика</label>
      <input id="payerAddress" placeholder="для QR/квитанции">
      <label>Обозначение / краткое описание товарного знака</label>
      <input id="mark" placeholder="например, ARM REGISTRATOR">

      <label>Сценарий регистрации</label>
      <select id="scenario">
        <option value="full">Регистрация товарного знака: подача + экспертиза</option>
        <option value="filing">Только подача заявки и формальная экспертиза (п. 2.1)</option>
        <option value="examination">Только экспертиза обозначения (п. 2.4)</option>
        <option value="custom">Свои настройки</option>
      </select>

      <label>Какие пошлины включить</label>
      <div class="checks">
        <label><input id="use21" type="checkbox" checked> п. 2.1</label>
        <label><input id="use24" type="checkbox" checked> п. 2.4</label>
      </div>

      <label>Классы МКТУ и количество товаров/услуг</label>
      <table id="classesTable">
        <thead>
          <tr><th style="width: 90px;">Класс</th><th style="width: 150px;">Позиций</th><th>Описание</th><th style="width: 42px;"></th></tr>
        </thead>
        <tbody></tbody>
      </table>
      <div class="toolbar">
        <button class="secondary" id="addClass" type="button">Добавить класс</button>
        <button class="secondary" id="loadXml" type="button">Загрузить из XML</button>
      </div>

      <label>Назначение платежа</label>
      <textarea id="purpose"></textarea>

      <div class="summary">
        <div class="metric"><span>п. 2.1</span><strong id="fee21">0 ₽</strong></div>
        <div class="metric"><span>п. 2.4</span><strong id="fee24">0 ₽</strong></div>
        <div class="metric"><span>Итого</span><strong id="total">0 ₽</strong></div>
      </div>

      <div class="toolbar">
        <button id="refreshQr" type="button">Сформировать QR</button>
        <button class="secondary" onclick="window.print()" type="button">Печать</button>
      </div>
      <div class="notice">QR использует формат банковской квитанции ST00012. Перед оплатой проверьте реквизиты и назначение платежа в банковском приложении.</div>
    </section>

    <section class="invoice">
      <div class="invoice-head">
        <div>
          <h2>Счет на уплату патентных и иных пошлин</h2>
          <div id="invoiceMeta" class="small"></div>
          <p><strong>Получатель:</strong><br><span id="payee"></span></p>
          <p class="small" id="requisites"></p>
        </div>
        <div>
          <div id="qr" class="qrbox">QR появится здесь</div>
        </div>
      </div>
      <div id="invoiceBody"></div>
      <h2>Расчет</h2>
      <table>
        <thead><tr><th>Пункт</th><th>Действие</th><th>Расчет</th><th style="width: 120px;">Сумма</th></tr></thead>
        <tbody id="lines"></tbody>
      </table>
      <p><strong>Итого к оплате: <span id="totalWords">0 ₽</span></strong></p>
      <p class="small">Источник ставок: таблица пошлин Роспатента, страница обновлена 03.10.2025. Источник реквизитов: приложение N 1 к приказу Роспатента от 14.12.2020 N 167.</p>
      <div class="payload-wrap">
        <h2>QR payload</h2>
        <div id="payload" class="payload"></div>
      </div>
    </section>
  </main>
  <script>
    const ROSPATENT = %ROSPATENT_JSON%;
    const nf = new Intl.NumberFormat('ru-RU');

    function money(value) { return nf.format(value) + ' ₽'; }
    function todayISO() { return new Date().toISOString().slice(0, 10); }
    function esc(s) {
      return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
    }
    function classRows() {
      return [...document.querySelectorAll('#classesTable tbody tr')].map(tr => ({
        classNo: tr.querySelector('.class-no').value.trim(),
        itemsCount: Math.max(0, parseInt(tr.querySelector('.items-count').value || '0', 10)),
        goods: tr.querySelector('.goods').value.trim()
      })).filter(row => row.classNo);
    }
    function addClass(row = {}) {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td><input class="class-no" value="${esc(row.classNo || '')}" placeholder="03"></td>
        <td><input class="items-count" type="number" min="0" step="1" value="${esc(row.itemsCount ?? 0)}"></td>
        <td><input class="goods" value="${esc(row.goods || '')}" placeholder="кратко"></td>
        <td><button class="secondary remove-row" type="button">×</button></td>`;
      document.querySelector('#classesTable tbody').appendChild(tr);
      tr.querySelectorAll('input').forEach(input => input.addEventListener('input', recalc));
      tr.querySelector('.remove-row').addEventListener('click', () => { tr.remove(); recalc(); });
      recalc();
    }
    function fee21(rows) {
      if (!document.querySelector('#use21').checked || rows.length === 0) return 0;
      return 4000 + Math.max(0, rows.length - 1) * 1000;
    }
    function fee24(rows) {
      if (!document.querySelector('#use24').checked || rows.length === 0) return 0;
      const extraClasses = Math.max(0, rows.length - 1) * 2500;
      const extraItems = rows.reduce((sum, row) => sum + Math.max(0, row.itemsCount - 10) * 500, 0);
      return 13000 + extraClasses + extraItems;
    }
    function applyScenario() {
      const scenario = document.querySelector('#scenario').value;
      if (scenario === 'full') {
        document.querySelector('#use21').checked = true;
        document.querySelector('#use24').checked = true;
      } else if (scenario === 'filing') {
        document.querySelector('#use21').checked = true;
        document.querySelector('#use24').checked = false;
      } else if (scenario === 'examination') {
        document.querySelector('#use21').checked = false;
        document.querySelector('#use24').checked = true;
      }
      recalc();
    }
    function buildPurpose(rows) {
      const applicant = document.querySelector('#applicant').value.trim();
      const mark = document.querySelector('#mark').value.trim();
      const applicationNo = document.querySelector('#applicationNo').value.trim();
      const points = [];
      if (document.querySelector('#use21').checked) points.push('2.1');
      if (document.querySelector('#use24').checked) points.push('2.4');
      const classes = rows.map(r => r.classNo).join(', ');
      const target = applicationNo ? `заявка N ${applicationNo}` : `обозначение "${mark || 'товарный знак'}"`;
      return `Пошлина по п. ${points.join(', ')} Приложения N 1 к Положению; ${target}; классы МКТУ: ${classes}; заявитель: ${applicant || 'не указан'}`;
    }
    function recalc(updatePurpose = true) {
      const rows = classRows();
      const f21 = fee21(rows);
      const f24 = fee24(rows);
      const total = f21 + f24;
      document.querySelector('#fee21').textContent = money(f21);
      document.querySelector('#fee24').textContent = money(f24);
      document.querySelector('#total').textContent = money(total);
      document.querySelector('#totalWords').textContent = money(total);
      if (updatePurpose) document.querySelector('#purpose').value = buildPurpose(rows);

      const classesText = rows.map(row => `МКТУ ${esc(row.classNo)}: ${row.itemsCount} поз. ${row.goods ? '(' + esc(row.goods) + ')' : ''}`).join('<br>');
      document.querySelector('#invoiceMeta').innerHTML = `N ${esc(document.querySelector('#invoiceNo').value || 'без номера')} от ${esc(document.querySelector('#date').value || '')}`;
      document.querySelector('#payee').textContent = ROSPATENT.name;
      document.querySelector('#requisites').innerHTML = `ИНН ${ROSPATENT.payee_inn}, КПП ${ROSPATENT.kpp}<br>Банк: ${ROSPATENT.bank_name}<br>БИК ${ROSPATENT.bic}, казначейский счет ${ROSPATENT.personal_acc}, единый казначейский счет ${ROSPATENT.corresp_acc}<br>КБК ${ROSPATENT.cbc}, ОКТМО ${ROSPATENT.oktmo}`;
      document.querySelector('#invoiceBody').innerHTML = `
        <p><strong>Заявитель:</strong> ${esc(document.querySelector('#applicant').value)}</p>
        <p><strong>Плательщик:</strong> ${esc(document.querySelector('#payerName').value || document.querySelector('#applicant').value)}</p>
        <p><strong>Объект:</strong> ${esc(document.querySelector('#mark').value || 'товарный знак')}</p>
        <p><strong>Классы:</strong><br>${classesText || 'не указаны'}</p>
        <p><strong>Назначение платежа:</strong><br>${esc(document.querySelector('#purpose').value)}</p>`;
      const lines = [];
      if (document.querySelector('#use21').checked) {
        lines.push(`<tr><td>2.1</td><td>Регистрация заявки и формальная экспертиза</td><td>4000 + 1000 × ${Math.max(0, rows.length - 1)} доп. кл.</td><td>${money(f21)}</td></tr>`);
      }
      if (document.querySelector('#use24').checked) {
        const extraItems = rows.reduce((sum, row) => sum + Math.max(0, row.itemsCount - 10), 0);
        lines.push(`<tr><td>2.4</td><td>Экспертиза обозначения</td><td>13000 + 2500 × ${Math.max(0, rows.length - 1)} доп. кл. + 500 × ${extraItems} поз. свыше 10</td><td>${money(f24)}</td></tr>`);
      }
      document.querySelector('#lines').innerHTML = lines.join('');
      return { rows, f21, f24, total };
    }
    async function refreshQr() {
      const state = recalc(false);
      const payload = {
        amountRub: state.total,
        payerName: document.querySelector('#payerName').value || document.querySelector('#applicant').value,
        payerInn: document.querySelector('#payerInn').value,
        payerAddress: document.querySelector('#payerAddress').value,
        purpose: document.querySelector('#purpose').value
      };
      const res = await fetch('/api/qr', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      document.querySelector('#qr').innerHTML = data.svg;
      document.querySelector('#payload').textContent = data.payload;
    }
    async function loadXmlClasses() {
      const res = await fetch('/api/xml-classes');
      const rows = await res.json();
      document.querySelector('#classesTable tbody').innerHTML = '';
      if (!rows.length) addClass({classNo: '03', itemsCount: 0});
      rows.forEach(addClass);
      recalc();
    }
    ['applicant','payerName','payerInn','payerAddress','applicationNo','mark','invoiceNo','date','purpose'].forEach(id => {
      document.querySelector('#' + id).addEventListener('input', () => recalc(id !== 'purpose'));
    });
    ['use21','use24'].forEach(id => document.querySelector('#' + id).addEventListener('change', () => {
      document.querySelector('#scenario').value = 'custom';
      recalc();
    }));
    document.querySelector('#scenario').addEventListener('change', applyScenario);
    document.querySelector('#addClass').addEventListener('click', () => addClass({classNo: '', itemsCount: 0}));
    document.querySelector('#loadXml').addEventListener('click', loadXmlClasses);
    document.querySelector('#refreshQr').addEventListener('click', refreshQr);
    document.querySelector('#date').value = todayISO();
    document.querySelector('#invoiceNo').value = new Date().getFullYear() + '-001';
    loadXmlClasses().then(refreshQr);
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def send(self, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            html_doc = INDEX_HTML.replace("%ROSPATENT_JSON%", json.dumps(ROSPATENT, ensure_ascii=False))
            self.send(html_doc.encode("utf-8"))
            return
        if parsed.path == "/api/xml-classes":
            self.send(json.dumps(parse_xml_classes(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return
        self.send_error(404)

    def do_POST(self) -> None:
        if self.path not in ("/api/qr", "/api/calculate"):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/api/calculate":
                response = calculate_total(
                    list(data.get("rows") or []),
                    bool(data.get("use21", True)),
                    bool(data.get("use24", True)),
                )
                self.send(json.dumps(response, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
                return
            payload = build_qr_payload(data)
            svg = make_qr_svg(payload)
            response = {"payload": payload, "svg": svg}
            self.send(json.dumps(response, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        except Exception as exc:
            body = json.dumps({"error": html.escape(str(exc))}, ensure_ascii=False).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


def main() -> None:
    with socketserver.TCPServer(("127.0.0.1", PORT), Handler) as httpd:
        print(f"QR invoice generator: http://127.0.0.1:{PORT}")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
