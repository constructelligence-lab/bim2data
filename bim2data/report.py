"""One self-contained HTML report: open it in any browser, email it, print it, attach it to a submittal."""

from __future__ import annotations

import html
from typing import Any, Dict, List

from .model import Dataset

CSS = """
:root{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--sub:#6e6e73;--line:#e5e5ea;--head:#fafafc;--blue:#0071e3;--red:#d70015;--amber:#b25000;--tint:#fff7e6;--tline:#f2d28b}
@media (prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--ink:#f5f5f7;--sub:#a1a1a6;--line:#38383a;--head:#242426;--blue:#2997ff;--red:#ff6961;--amber:#ffb340;--tint:#2b2111;--tline:#5c4513}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased}
main{max-width:1080px;margin:0 auto;padding:48px 24px 64px}
header{margin-bottom:32px}.eyebrow{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--blue)}
h1{font-size:34px;line-height:1.1;letter-spacing:-.02em;margin:6px 0 6px;word-break:break-word}
.sub{color:var(--sub);font-size:14px}
h2{font-size:22px;letter-spacing:-.01em;margin:44px 0 12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:12px;margin-top:24px}
.card{background:var(--card);border-radius:18px;padding:16px 18px}
.card b{display:block;font-size:26px;line-height:1.15;letter-spacing:-.02em}.card span{color:var(--sub);font-size:13px}
.panel{background:var(--card);border-radius:18px;padding:18px 20px}
.warn{background:var(--tint);border:1px solid var(--tline);color:var(--amber);padding:10px 14px;border-radius:12px;margin:10px 0;font-size:14px}
.wrap{background:var(--card);border-radius:18px;overflow:auto;max-height:480px}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:8px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
th{background:var(--head);color:var(--sub);font-weight:600;font-size:12px;letter-spacing:.02em;position:sticky;top:0;white-space:nowrap}
tr:last-child td{border-bottom:0}td.n{text-align:right;font-variant-numeric:tabular-nums}
tr.total td{font-weight:700;background:var(--head)}
.pill{display:inline-block;padding:1px 9px;border-radius:99px;font-size:12px;font-weight:600}
.error{background:#fde7e9;color:#b3001b}.warning{background:#fff1d6;color:#8a4b00}.info{background:#e3f0ff;color:#0058b0}
.FAIL{background:#fde7e9;color:#b3001b}.pass{background:#e2f6e9;color:#13663a}
@media (prefers-color-scheme:dark){.error,.FAIL{background:#3a1519;color:#ff9a95}.warning{background:#3a2a0d;color:#ffcb70}.info{background:#0d2a47;color:#7cc0ff}.pass{background:#10301d;color:#7be0a2}}
.bar{fill:var(--blue)}.lbl{font-size:12.5px;fill:var(--ink)}.val{font-size:12.5px;fill:var(--sub)}
.note{color:var(--sub);font-size:13px;margin:8px 4px 0}
footer{color:var(--sub);font-size:12px;margin-top:48px;word-break:break-all}
@media print{body{background:#fff}.wrap{max-height:none;overflow:visible}h2{break-after:avoid}.card,.wrap,.panel{border:1px solid #ddd}}
"""

TITLES = {"qc_summary": "Data quality", "schedule_rooms": "Room schedule", "schedule_area_by_storey": "Area by storey",
          "schedule_doors": "Door schedule", "schedule_windows": "Window schedule", "estimate": "Cost estimate",
          "estimate_unpriced": "Not in the estimate", "quantities": "Quantity take-off", "classes": "Elements by class",
          "layers": "Layers", "blocks": "Blocks", "ids_summary": "IDS requirements", "ids_failures": "IDS failures"}
ORDER = ["qc_summary", "ids_summary", "ids_failures", "estimate", "estimate_unpriced", "schedule_area_by_storey",
         "schedule_rooms", "schedule_doors", "schedule_windows", "quantities", "layers", "blocks"]


def _esc(v: Any) -> str:
    return html.escape("" if v is None else (f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)))


def _table(rows: List[Dict[str, Any]], limit: int = 500) -> str:
    cols = [c for c in rows[0] if c != "id"]
    head = "".join(f"<th>{_esc(c.replace('_', ' '))}</th>" for c in cols)
    body = []
    for r in rows[:limit]:
        total = "total" if str(r.get("description", "")).startswith("TOTAL") else ""
        tds = []
        for c in cols:
            v = r.get(c)
            if c in ("severity", "status") and v:
                tds.append(f'<td><span class="pill {_esc(v)}">{_esc(v)}</span></td>')
            else:
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                tds.append(f'<td class="n">{_esc(v)}</td>' if num else f"<td>{_esc(v)}</td>")
        body.append(f'<tr class="{total}">' + "".join(tds) + "</tr>")
    more = (f'<p class="note">Showing {limit:,} of {len(rows):,} rows. The full table is in the Excel file.</p>'
            if len(rows) > limit else "")
    return f'<div class="wrap"><table><tr>{head}</tr>{"".join(body)}</table></div>{more}'


def _bars(rows: List[Dict[str, Any]], label: str, value: str, top: int = 12) -> str:
    rows = [r for r in rows if r.get(value)][:top]
    if not rows:
        return ""
    mx = max(r[value] for r in rows)
    h = 30 * len(rows) + 8
    out = [f'<div class="panel"><svg width="100%" viewBox="0 0 760 {h}" role="img" aria-label="{_esc(label)} by {_esc(value)}">']
    for i, r in enumerate(rows):
        y, w = 4 + i * 30, max(3.0, 470 * r[value] / mx)
        out.append(f'<text class="lbl" x="0" y="{y + 17}">{_esc(str(r[label])[:28])}</text>'
                   f'<rect class="bar" x="210" y="{y + 3}" width="{w:.1f}" height="17" rx="8.5"/>'
                   f'<text class="val" x="{218 + w:.1f}" y="{y + 17}">{_esc(r[value])}</text>')
    return "".join(out) + "</svg></div>"


def build_report(ds: Dataset, manifest: Dict[str, Any]) -> str:
    m = {**manifest, **ds.meta}
    cards = [("Elements" if ds.kind == "ifc" else "Entities", m.get("element_count", m.get("entity_count")))]
    if ds.kind == "ifc":
        cards += [("Storeys", m.get("storey_count")), ("IFC schema", m.get("schema"))]
    if m.get("qc_records_total"):
        cards.append(("Records passing QC", f"{100.0 * (m.get('qc_records_without_errors_or_warnings') or 0) / m['qc_records_total']:.0f}%"))
    if m.get("ids_requirements_total"):
        cards.append(("IDS requirements met", f"{m['ids_requirements_total'] - m['ids_requirements_failed']} of {m['ids_requirements_total']}"))
    if m.get("estimate_total") is not None:
        cards.append(("Estimate", f"{m.get('estimate_currency') or ''} {m['estimate_total']:,.0f}".strip()))
        cards.append(("Elements priced", f"{m.get('estimate_coverage_percent')}%"))
    cards = [c for c in cards if c[1] not in (None, "")]
    parts = [f'<header><div class="eyebrow">{_esc(ds.kind.upper())} report</div><h1>{_esc(m.get("source"))}</h1>'
             f'<div class="sub">Generated by {_esc(m.get("tool"))}</div>'
             '<div class="cards">' + "".join(f'<div class="card"><b>{_esc(v)}</b><span>{_esc(k)}</span></div>' for k, v in cards)
             + "</div></header>"]
    parts += [f'<div class="warn">{_esc(w)}</div>' for w in ds.warnings]
    if ds.tables.get("classes"):
        parts.append("<h2>Elements by class</h2>" + _bars(ds.tables["classes"], "ifc_class", "count"))
    elif ds.tables.get("layers"):
        parts.append("<h2>Entities by layer</h2>" + _bars(sorted(ds.tables["layers"], key=lambda r: -(r.get("entities") or 0)), "layer", "entities"))
    for name in ORDER:
        if ds.tables.get(name):
            parts.append(f"<h2>{TITLES.get(name, name)}</h2>" + _table(ds.tables[name]))
    parts.append(f"<footer>Source SHA-256 {_esc(m.get('source_sha256'))}<br>Quantities are in SI units (m, m², m³, kg). "
                 "Take-off and estimate figures are a check against the model, not a bid.</footer>")
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{_esc(m.get('source'))} · bim2data report</title><style>{CSS}</style><main>{''.join(parts)}</main></html>")
