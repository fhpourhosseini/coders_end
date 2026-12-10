"""Builds the wildfire audit dashboard from analysis/out/facts_wildfire.json."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from PIL import Image

OUT = Path(__file__).parent / "out"
facts = json.loads((OUT / "facts_wildfire.json").read_text(encoding="utf-8"))

SECTIONS = [
    ("19_wildfire_scorecard.png", "Readiness scorecard", None),
    ("13_wildfire_class_balance.png", "Class balance",
     "4,049 fire series against 97,063 controls: one fire per 24 sequences."),
    ("14_wildfire_season_confound.png", "Season confound",
     "Controls are drawn uniformly over the year, fires are not. A model can read the calendar and beat a weather model."),
    ("16_wildfire_label_conflict.png", "Contradictory labels",
     "77,893 station-days appear in both classes. The same 14 weather days carry label 0 and label 1 depending on which series drew them."),
    ("18_wildfire_sentinels.png", "Missing values disguised as numbers",
     "rr_iii = -1 is a missing sentinel, present on 72% of fire rows and 63% of control rows. It was never converted to NULL."),
    ("17_wildfire_feature_overlap.png", "Feature overlap",
     "The two classes share almost the whole temperature range, so the signal has to come from season and precipitation, not from warmth alone."),
    ("15_wildfire_by_year.png", "Series per year",
     "Coverage differs per year and per class, which makes a random split optimistic."),
]


def embed(path: Path, width: int = 1100) -> str:
    image = Image.open(path)
    if image.width > width:
        image = image.resize((width, int(image.height * width / image.width)))
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=82, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def blocks() -> str:
    parts = []
    for name, title, caption in SECTIONS:
        path = OUT / name
        if not path.exists():
            continue
        cap = f"<p class='muted'>{caption}</p>" if caption else ""
        parts.append(
            f"<section><h2>{title}</h2>"
            f"<img src='data:image/jpeg;base64,{embed(path)}' alt='{title}'/>{cap}</section>"
        )
    return "\n".join(parts)


rows = "\n".join(
    f"<tr><td>{c['check']}</td><td class='muted'>{c['detail']}</td>"
    f"<td class='{'pass' if c['pass'] else 'warn'}'>"
    f"{'PASS' if c['pass'] else 'ATTENTION'}</td></tr>"
    for c in facts["checks"]
)

shape = facts["shape"]
leak = facts["label_conflict"]
funnel = facts["funnel"]
fire = next(f for f in facts["features"] if f["class_label"] == 1)
control = next(f for f in facts["features"] if f["class_label"] == 0)

html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Audit · v_wildfires_mv06_full_14</title>
<style>
  body {{ color: var(--foreground); font-family: var(--app-font, system-ui); margin: 0; padding: 4px 0 32px; }}
  h1 {{ font-size: 22px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; margin: 26px 0 8px; }}
  p {{ line-height: 1.5; margin: 8px 0; }}
  .muted {{ color: var(--muted-foreground); }}
  .banner {{ display: flex; gap: 18px; flex-wrap: wrap; border: 1px solid var(--border);
             border-radius: 10px; padding: 12px 16px; margin: 12px 0 4px; }}
  .kpi {{ min-width: 112px; }}
  .kpi b {{ display: block; font-size: 19px; font-variant-numeric: tabular-nums; }}
  .kpi span {{ font-size: 11px; color: var(--muted-foreground); text-transform: uppercase; letter-spacing: .06em; }}
  img {{ width: 100%; height: auto; border: 1px solid var(--border); border-radius: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
  th, td {{ text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--border); }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted-foreground); }}
  .pass {{ color: #1a7f4b; font-weight: 600; }}
  .warn {{ color: #b3261e; font-weight: 600; }}
  ul {{ padding-left: 20px; line-height: 1.55; }}
  code {{ background: var(--accent); padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
</style></head>
<body>
<h1>Is v_wildfires_mv06_full_14 ready for an LSTM?</h1>
<p class="muted">Audited against the live view and the four tables behind it. Not ready as built: five structural problems, all fixable upstream.</p>

<div class="banner">
  <div class="kpi"><b>{int(shape['rows']):,}</b><span>rows</span></div>
  <div class="kpi"><b>{int(shape['series']):,}</b><span>series</span></div>
  <div class="kpi"><b>{shape['steps']}</b><span>steps per series</span></div>
  <div class="kpi"><b>{facts['imbalance']:.0f}:1</b><span>class ratio</span></div>
  <div class="kpi"><b>{leak['both']:,}</b><span>contradictory station-days</span></div>
</div>

<table>
<tr><th>Check</th><th>Evidence</th><th>Verdict</th></tr>
{rows}
</table>

{blocks()}

<section>
<h2>Fix before training</h2>
<ul>
  <li><b>Sentinels.</b> <code>rr_iii = -1</code> is missing data, not rain. It appears on {fire['rain_missing_share']*100:.0f}% of fire rows and {control['rain_missing_share']*100:.0f}% of control rows, so the flag itself is predictive. Convert to NULL, then drop the column or impute and keep measured-missingness out of the model.</li>
  <li><b>Contradictory labels.</b> {leak['both']:,} station-days are in both classes, which is {facts['label_conflict']['share_of_fire_days']*100:.0f}% of all fire days. Rebuild negatives excluding every station-day inside a fire window, and drop the three fire series that span two stations.</li>
  <li><b>Season confounding.</b> Controls are uniform across months, fires are not. Sample controls stratified by station, year and month, or the model learns the calendar and looks excellent in validation.</li>
  <li><b>Coverage loss.</b> Only {funnel['fire_series_kept']:,} of {funnel['fire_series_raw']:,} fires survive the join to non-null climate data, and {funnel['control_series_raw']:,} control series shrink to {funnel['control_series_kept']:,}. Check which stations and years disappear before trusting recall.</li>
  <li><b>Time is gone.</b> The view keeps <code>num</code> and <code>y_r</code>, not the date the window ends. Join that back, or a temporal split and any leakage check are impossible.</li>
</ul>

<h2>During training</h2>
<ul>
  <li>Split by year and by station, never randomly by <code>serie_id</code>: adjacent windows share 13 of 14 days, so a random split puts near-duplicates on both sides.</li>
  <li>Fourteen steps is short for an LSTM. Either keep the model small (one layer, 32 to 64 units, dropout 0.2 to 0.4) or aggregate the window and use gradient boosting, which is the stronger baseline on this shape.</li>
  <li>Report PR-AUC and recall at fixed precision. At {shape['pos_rows']/shape['rows']*100:.0f}% positive, accuracy and ROC-AUC both flatter the model.</li>
  <li>Use class weights or focal loss; without them the network predicts "no fire" everywhere and still reaches 96% accuracy.</li>
  <li><code>y_r</code> is the year. Keep it for splitting, never as input: it separates train from test by construction.</li>
  <li>The view has no station id, latitude or longitude. Regional effects can only arrive through <code>st_alt</code>, so add station metadata before comparing model families.</li>
  <li>Build a naive baseline on month and precipitation. If the LSTM cannot beat it, the labels are the problem, not the architecture.</li>
</ul>
</section>
</body></html>
"""

target = OUT / "dashboard_wildfire.html"
target.write_text(html, encoding="utf-8")
print(f"wrote {target} ({target.stat().st_size/1024:.0f} KB)")
