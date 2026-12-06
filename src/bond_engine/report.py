"""Pricing sheet. One self-contained HTML file, no network, no frontend app."""

from __future__ import annotations

import html


def render_report(payload: dict) -> str:
    checks = payload["checks"]
    status = "PASSED" if checks["passed"] else "FAILED"
    rows = "\n".join(_summary_row(bond) for bond in payload["bonds"])
    sections = "\n".join(_bond_section(bond) for bond in payload["bonds"])
    violations = "".join(f"<li>{html.escape(item)}</li>" for item in checks["violations"][:20])
    benchmark = payload["benchmark"]
    demand = payload["demand"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Bond pricing sheet — {html.escape(payload["candidate"])}</title>
<style>
  :root {{
    --ink: #1c1915;
    --muted: #5c564c;
    --rule: #d9d0c3;
    --paper: #f6f3ec;
    --card: #fffdf8;
    --green: #0f3d32;
    --bad: #8c2f2f;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--paper); color: var(--ink);
    font: 15px/1.45 Georgia, "Iowan Old Style", Palatino, serif;
  }}
  main {{ max-width: 1080px; margin: 0 auto; padding: 32px 24px 64px; }}
  h1 {{ font-weight: 500; font-size: 28px; margin: 0 0 4px; }}
  h2 {{ font-size: 18px; font-weight: 500; margin: 28px 0 8px; }}
  p, li {{ color: var(--muted); }}
  .kicker {{ letter-spacing: 0.08em; text-transform: uppercase; font: 11px/1.4 ui-sans-serif, sans-serif; color: var(--green); }}
  .status {{ font: 12px/1.4 ui-sans-serif, sans-serif; padding: 2px 8px; border-radius: 999px; }}
  .ok {{ background: #e5f2ec; color: var(--green); }}
  .bad {{ background: #f8e8e4; color: var(--bad); }}
  table {{ width: 100%; border-collapse: collapse; background: var(--card); }}
  th, td {{ text-align: right; padding: 7px 8px; border-bottom: 1px solid var(--rule); font-variant-numeric: tabular-nums; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ font: 11px/1.3 ui-sans-serif, sans-serif; letter-spacing: 0.04em; text-transform: uppercase; color: var(--muted); }}
  .metrics {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }}
  .metric {{ background: var(--card); border: 1px solid var(--rule); padding: 12px; }}
  .metric b {{ display: block; font-size: 20px; font-weight: 500; }}
  .metric span {{ font: 11px/1.3 ui-sans-serif, sans-serif; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
  section.bond {{ background: var(--card); border: 1px solid var(--rule); padding: 16px 16px 8px; margin-top: 14px; }}
  .warn {{ color: var(--bad); font: 13px/1.4 ui-sans-serif, sans-serif; }}
</style>
</head>
<body>
<main>
  <div class="kicker">{html.escape(payload["problem"])}</div>
  <h1>Pricing sheet</h1>
  <p>{html.escape(payload["candidate"])} · {html.escape(payload["institution"])}
     · curve as of {html.escape(payload["curve_as_of"])}
     <span class="status {'ok' if checks['passed'] else 'bad'}">{status}</span></p>
  <div class="metrics">
    <div class="metric"><span>Exact p50</span><b>{benchmark.get("exact_hot_p50_us")} µs</b></div>
    <div class="metric"><span>Fast p50</span><b>{benchmark.get("fast_hot_p50_us")} µs</b></div>
    <div class="metric"><span>Hot-path speedup</span><b>{benchmark.get("hot_path_speedup")}×</b></div>
    <div class="metric"><span>Demand slope</span><b>{demand["slope_per_bp"]} /bp</b></div>
  </div>
  <p>Quantity changes about {html.escape(str(demand["quantity_percent_change_per_bp"]))} percent per basis point of spread.
     R² {html.escape(str(demand["r_squared"]))} on {demand["observations"]} observations.
     Stress book {checks["stress_bonds"]} bonds, seed {checks["stress_seed"]}.</p>
  {('<ul>' + violations + '</ul>') if violations else ''}
  <h2>Book</h2>
  <table>
    <thead><tr><th>Bond</th><th>Clean / 100</th><th>Accrued / 100</th><th>Yield</th><th>Mod dur</th><th>DV01</th><th>Z-spread</th><th>Elasticity</th></tr></thead>
    <tbody>
    {rows}
    </tbody>
  </table>
  {sections}
</main>
</body>
</html>
"""


def _summary_row(bond: dict) -> str:
    cells = [
        bond["id"],
        bond.get("clean_per_100"),
        bond.get("accrued_per_100"),
        bond.get("yield"),
        bond.get("modified_duration"),
        bond.get("dv01"),
        bond.get("z_spread"),
        bond.get("price_elasticity"),
    ]
    rendered = "".join(f"<td>{html.escape(str(cell))}</td>" for cell in cells)
    return f"<tr>{rendered}</tr>"


def _bond_section(bond: dict) -> str:
    warnings = "".join(f"<p class='warn'>{html.escape(item)}</p>" for item in bond.get("warnings") or [])
    if bond.get("error"):
        warnings += f"<p class='warn'>{html.escape(bond['error'])}</p>"
    flows = bond.get("cashflows") or []
    body = "\n".join(
        "<tr>"
        + "".join(
            f"<td>{html.escape(str(flow[key]))}</td>"
            for key in ("payment_date", "amount", "period_exponent", "discount_factor", "present_value")
        )
        + "</tr>"
        for flow in flows
    )
    offer = ""
    if bond.get("quantity_at_offer") is not None:
        offer = (
            f"<p>Offer spread {html.escape(str(bond.get('offer_spread_bps')))} bp, "
            f"fitted demand {html.escape(str(bond.get('quantity_at_offer')))} face.</p>"
        )
    return f"""
<section class="bond">
  <h2>{html.escape(bond["id"])}</h2>
  {warnings}
  {offer}
  <table>
    <thead><tr><th>Payment</th><th>Amount</th><th>Exponent</th><th>DF</th><th>PV</th></tr></thead>
    <tbody>{body}</tbody>
  </table>
</section>
"""
