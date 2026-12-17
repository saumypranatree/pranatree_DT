"""Business-outcomes brochure for store managers -> docs/Business_Outcomes_Store_Managers.pdf (HTML + Chrome print).
Benchmarks = published figures verified on their page (source + year given). Twin analytics = SIMULATED model values.
The worked example is arithmetic on stated ASSUMPTIONS, not a promise. Run: python3 scripts/gen_business_outcomes_pdf.py"""
import base64, os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "exts/hover.extension.python/hover_extension_python_python"))
import store_day
OUT = os.path.join(ROOT, "docs")
logo = base64.b64encode(open(os.path.join(ROOT, "dashboard/public/pranatree-logo.png"), "rb").read()).decode()

# --- chart 1: simulated crowd through the store day (store_day.crowd_share, assumed typical day) ---
hrs = [h / 2 for h in range(12, 47)]
pts = [(h, store_day.crowd_share(h)) for h in hrs]
W, H, L, B = 640, 220, 40, 30
def X(h): return L + (h - 6) / 17 * (W - L - 10)
def Y(v): return H - B - v * (H - B - 15)
line = " ".join(f"{X(h):.1f},{Y(v):.1f}" for h, v in pts)
area = f"{X(6):.1f},{Y(0):.1f} " + line + f" {X(23):.1f},{Y(0):.1f}"
ticks = "".join(f'<text x="{X(h):.0f}" y="{H-10}" text-anchor="middle">{(h-1)%12+1}{"AM" if h<12 else "PM"}</text>' for h in (6, 9, 12, 15, 18, 21))
grid = "".join(f'<line x1="{L}" x2="{W-10}" y1="{Y(v):.0f}" y2="{Y(v):.0f}" stroke="#ddd"/><text x="{L-6}" y="{Y(v)+4:.0f}" text-anchor="end">{int(v*100)}%</text>' for v in (0, .5, 1))
crowd = f'<svg viewBox="0 0 {W} {H}" class="ch">{grid}<polygon points="{area}" fill="#FFB800" opacity=".35"/><polyline points="{line}" fill="none" stroke="#C98A00" stroke-width="3"/>{ticks}</svg>'

# --- chart 2: worked example, annual value per lever (USD), assumptions below ---
SALES = 20_000_000            # ASSUMED annual store sales
waste = SALES * 0.03 * 0.086  # ReFED surplus 3 % of sales x 8.6 % loss cut (single vendor case)
labour = 40 * 52 * 18         # Simbe 'up to 40 h/store/week' x 52 weeks x ASSUMED $18/h
levers = [("Cold-chain alerts (less spoiled stock)", waste), ("Automated shelf checks (labour hours)", labour)]
mx = max(v for _, v in levers)
bars = "".join(f'<text x="0" y="{22+i*46}" class="bl">{n}</text><rect x="0" y="{30+i*46}" width="{v/mx*420:.0f}" height="16" fill="#FFB800"/><text x="{v/mx*420+8:.0f}" y="{43+i*46}" class="bv">${v:,.0f} / year (upper bound)</text>' for i, (n, v) in enumerate(levers))
ex = f'<svg viewBox="0 0 640 110" class="ch">{bars}</svg>'

tiles = [
 ("1 in 5", "items shoppers planned to buy were out of stock", "IHL Group via Supermarket News, 2022"),
 ("45 %", "of US shoppers bought at another store because of out-of-stocks (60 % with children)", "Ipsos via Supermarket News, 2021"),
 ("Up to 40 %", "of a grocery store's energy goes to refrigeration", "ENERGY STAR (current page)"),
 ("$26.9 bn", "retail surplus food in the US, about 3 % of food and beverage retail sales", "ReFED fact sheet, 2024 data"),
 ("Up to 40 h", "per store per week of aisle-walking checks redeployed (vendor case study)", "Simbe Robotics case study"),
 ("> 50 %", "of shoppers would spend less or walk away to avoid a slow checkout", "Forrester / Digimarc via NACS, 2018"),
]
tl = "".join(f'<div class="t"><b>{a}</b><span>{b}</span><i>{c}</i></div>' for a, b, c in tiles)
maps = [
 ("Out-of-stock shelves", "Empty-space detection shows which shelf rows are empty; the shelf page lists stock % and low-stock alerts (under 30 %).", "Fewer lost sales and switching shoppers"),
 ("Fridge temperature", "Sensor feed per cabinet, red alert and a camera fly-to when a fridge leaves its safe range.", "Less spoiled stock, faster reaction"),
 ("Store air and CO2", "Temperature, humidity and CO2 trends over 30 minutes, linked to how many people are inside.", "Comfort and ventilation on demand"),
 ("Checkouts and queues", "Open tills, people waiting and waiting time per checkout, with zone traffic.", "Open a till before the line grows"),
 ("Layout and aisles", "Live and static heatmaps, aisle ranking from visits and sales, store-day replay.", "Place promotions where people walk"),
 ("Lighting power", "Store lights dimmer with power estimate (lamps x 60 W).", "Energy visibility"),
]
mp = "".join(f"<tr><td><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>" for a, b, c in maps)

html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
@page{{size:A4;margin:0}}*{{box-sizing:border-box}}body{{margin:0;font:12.5px/1.45 Helvetica,Arial,sans-serif;color:#1c1c1c}}
.p{{width:210mm;height:297mm;padding:16mm 15mm;page-break-after:always;position:relative;overflow:hidden}}
.hd{{display:flex;align-items:center;gap:12px;border-bottom:3px solid #FFB800;padding-bottom:8px;margin-bottom:14px}}.hd img{{height:42px}}
h1{{font-size:26px;margin:0 0 4px}}h2{{font-size:17px;margin:14px 0 6px;border-left:6px solid #FFB800;padding-left:8px}}
.sub{{color:#555}}.g{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}}
.t{{background:#fafafa;border:1px solid #e3e3e3;border-top:4px solid #FFB800;padding:10px;display:flex;flex-direction:column;gap:4px}}
.t b{{font-size:24px}}.t i{{color:#777;font-size:10.5px}}table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #e3e3e3;padding:6px 6px;text-align:left;vertical-align:top}}th{{background:#111;color:#FFB800}}
.ch{{width:100%;font-size:10px}}.bl{{font-size:12px}}.bv{{font-size:12px;font-weight:bold}}
.note{{background:#fff8e0;border:1px solid #FFB800;padding:8px 10px;margin-top:10px;font-size:11px}}
.ft{{position:absolute;left:15mm;right:15mm;bottom:9mm;font-size:10px;color:#666;border-top:1px solid #ddd;padding-top:5px}}</style></head><body>
<div class="p"><div class="hd"><img src="data:image/png;base64,{logo}"><div><h1>Supermarket Digital Twin</h1><div class="sub">Business outcomes for store managers</div></div></div>
<p>One live 3D model of your store, joined to the data you already have: shelf stock, fridge sensors, store air, checkouts and cameras. Managers see what is happening, where, and what to do next, in a web dashboard.</p>
<h2>What it shows today</h2><table><tr><th>Capability</th><th>What the manager sees</th><th>Outcome</th></tr>{mp}</table>
<h2>Built on NVIDIA technology</h2><p>NVIDIA Isaac Sim and Omniverse render and stream the store; OpenUSD is the scene format. Planned: NVIDIA PeopleNet and DeepStream for real camera detection.</p>
<div class="note"><b>Demo status:</b> the demo runs on simulated data (shoppers, sensors, cameras). Every number in this brochure is either a published benchmark with its source, a simulated twin value, or arithmetic on stated assumptions, and is labelled as such.</div>
<div class="ft">pranatree.ai</div></div>
<div class="p"><div class="hd"><img src="data:image/png;base64,{logo}"><div><h1>Business outcomes in numbers</h1><div class="sub">Published benchmarks for the problems the twin addresses</div></div></div>
<div class="g">{tl}</div>
<h2>What these numbers mean for a store</h2>
<p><b>Missing items cost sales and loyalty.</b> About one in five items shoppers plan to buy is missing, and 45 % of US shoppers have bought elsewhere because of it. Finding empty shelf space early is the first lever.</p>
<p><b>Refrigeration is the biggest energy and spoilage exposure.</b> It can take up to 40 % of a store's energy, and surplus food is about 3 % of retail sales. Early fridge alerts act on both.</p>
<p><b>Staff time.</b> One retailer redeployed up to 40 hours per store per week from manual aisle checks with automated shelf scanning (vendor case; the twin's empty-space detection is a simulated equivalent).</p>
<p><b>Queues.</b> More than half of shoppers say they would spend less or leave to avoid a slow checkout.</p>
<div class="note"><b>Limits.</b> Figures come from different years, regions and sectors and are not PranaTree results. We found no independent number for sales uplift from heatmap-driven layout changes, so none is quoted. The research also found no supermarket-specific figure for lighting dimming savings, so none is claimed.</div>
<div class="ft">Sources: Supermarket News (IHL 2022; Ipsos 2021), ENERGY STAR grocery page, ReFED 2024 fact sheet, Simbe Robotics case study, NACS (Forrester/Digimarc 2018). Pages read on their sites.</div></div>
<div class="p"><div class="hd"><img src="data:image/png;base64,{logo}"><div><h1>Analytics and worked example</h1><div class="sub">What the dashboard measures, and an illustrative value estimate</div></div></div>
<h2>Analytics: crowd through the store day (simulated)</h2>{crowd}
<p class="sub">Share of peak shoppers by hour, from the twin's store-day model (an assumed typical day, not measured footfall). The twin uses it to drive the live heatmap, queues and air quality; with real camera counts the same chart shows your actual day.</p>
<h2>Worked example (illustrative)</h2>{ex}
<table><tr><th>Assumption</th><th>Value</th><th>Basis</th></tr>
<tr><td>Annual store sales</td><td>${SALES:,}</td><td>Assumed. Replace with your store.</td></tr>
<tr><td>Spoilage lever</td><td>3 % of sales x 8.6 % reduction = ${waste:,.0f}</td><td>ReFED surplus share; 8.6 % is one vendor's single case (SmartSense)</td></tr>
<tr><td>Labour lever</td><td>40 h x 52 weeks x $18/h = ${labour:,.0f}</td><td>Simbe "up to 40 h"; $18/h assumed</td></tr></table>
<div class="note"><b>Read this as an upper-bound sketch, not a promise.</b> It adds no value for lost-sales recovery, energy or queues because we have no independent figure we can defend. A pilot with your own sales, stock and sensor data replaces every assumption above with a measured number.</div>
<h2>Next step</h2><p>Book a pilot: we connect one store's stock and sensor feeds, then report the measured numbers above for your store.</p>
<div class="ft">pranatree.ai</div></div></body></html>"""
h = os.path.join(OUT, "Business_Outcomes_Store_Managers.html")
open(h, "w", encoding="utf-8").write(html)
subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={h[:-5]}.pdf", "file://" + h], check=True, capture_output=True)
print("wrote", h[:-5] + ".pdf")
