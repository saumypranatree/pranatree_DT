# Research findings: customer business impact of store digital twins and in-store computer vision

Status: DRAFT for user validation. Nothing here goes into slides until validated.
Method: public sources only. "Fetched" = page was opened and the figure read there. "Snippet only" = seen in a search result, page not opened or blocked; do not use until re-checked.
Source types: peer-reviewed / preprint (arXiv, not peer reviewed) / vendor claim / analyst / press / retailer press release.
Regions: ME = Middle East, US, EU (incl. UK), Global.

## 0. PranaTree self-description (pranatree.ai, fetched 2026)

Fetched the page HTML and its JavaScript bundle (the site is a single-page app; plain text extraction returns only the title). Stated by PranaTree itself:
- Tagline: "Tomorrow's Solutions, Today." Meta description: "Enterprise AI, Physical AI and Quantum HPC, plus AWS migration and modernization. AWS Advanced Tier Services Partner."
- Footer: "Enterprise AI, Physical AI, Quantum/HPC and Professional Services, built for production."
- Industries named: automotive, construction, energy, financial services, healthcare, logistics, manufacturing (seven). Retail is NOT listed.
- Offices: Boston, Miami, Toronto, Dubai, Bangalore. Partnerships with AWS and NVIDIA.
- Customer stories are "measured before and after" (healthcare, energy, automotive, construction, engineering). No retail story found.
- Implication: a supermarket twin is a new vertical for the site; the retail claims below must come from third-party evidence, not PranaTree references.

## 1. Digital twins in retail (how retailers and vendors build and promote them)

| # | Claim | Figure and what it measures | Source title | URL | Publisher | Date | Type | Region | Verified |
|---|---|---|---|---|---|---|---|---|---|
| 1.1 | Lowe's tested store digital twins on NVIDIA Omniverse; used 3D heatmaps plus sales and traffic data to place frequently bought-together items, and AI-avatar simulations to estimate customer/associate walking distance per layout | No outcome figure. Context only: "more than 2,000 stores", "tens of millions of weekly transactions", pilots in Mill Creek WA and Charlotte NC, "over 600" free 3D assets | Reinventing Retail: Lowe's Teams With NVIDIA and Magic Leap to Create Interactive Store Digital Twins | https://blogs.nvidia.com/blog/lowes-retail-digital-twins-omniverse | NVIDIA blog | 20 Sep 2022 | vendor claim | US | Fetched |
| 1.2 | Kroger and NVIDIA announced an AI lab incl. digital-twin simulation of store layouts and operations | No outcome. Scope: nearly 2,800 US stores, nine DGX A100 systems at the lab | Kroger and NVIDIA to Reinvent the Shopping Experience... | https://ca.finance.yahoo.com/news/kroger-nvidia-reinvent-shopping-experience-163800650.html | GlobeNewswire via Yahoo Finance | 22 Mar 2022 | retailer/vendor press release | US | Fetched |
| 1.3 | VentureBeat GTC coverage: Lowe's and Kroger model store layouts, freshness and meat-cutting schedules as twins | No figures at all in the article | How retail is using digital twins | https://venturebeat.com/commerce/how-retail-is-using-digital-twins/ | VentureBeat | 4 Apr 2022 | press | US | Fetched |
| 1.4 | NVIDIA positions retail twins as "physically accurate" and used to model store layouts before real change | No digital-twin figures; only "more than 9 in 10" retail/CPG leaders "actively engaged with AI". No retailers named on the page | Retail Industry Solutions Powered by AI | https://www.nvidia.com/en-us/industries/retail/ | NVIDIA | accessed 2026 (undated) | vendor claim | Global | Fetched |
| 1.5 | Trigo builds a 3D digital representation of the store from ceiling cameras and shelf sensors for checkout-free stores | REWE Cologne store: 600 m2, ~13,000 SKUs; Trigo says it works with REWE, Tesco, ALDI Nord, Netto, "dozens of stores in Europe". No cost or sales figure | REWE and Trigo open Pick&Go store (Retail Insight Network) | https://www.retail-insight-network.com/news/rewe-trigo-supermarket | Retail Insight Network | 15 Mar 2023 | press | EU (DE) | Fetched (the "3D representation" wording is from search snippet, businesswire page blocked) |
| 1.6 | Carrefour/VusionGroup connected-store pilot: ESLs, cameras and rails for on-shelf availability, planogram compliance, product geolocation | Villabé hypermarket pilot: ~70,000 ESLs, 500 cameras, 7,000 EdgeSense rails; shelf cameras already in 35 stores; no measured results | Carrefour and VusionGroup test a new generation of connected stores with EdgeSense | https://retailtimes.co.uk/carrefour-and-vusiongroup-test-a-new-generation-of-connected-stores-with-edgesense/ | Retail Times | 12 Jun 2025 | press | EU (FR) | Fetched |
| 1.7 | Carrefour City+ (Mall of the Emirates): checkout-free store | 97 AI/ML cameras, 1,300+ items, max 10 shoppers at a time (Covid rules); "region's first", no outcome figure | Middle East's first cashier-less store: Majid Al Futtaim unveils AI-powered grab-and-go Carrefour City+ | https://imagesretailme.com/middle-easts-first-cashier-less-store-majid-al-futtaim-unveils-ai-powered-grab-and-go-carrefour-city | Images Retail ME | 6 Sep 2021 | press | ME (UAE) | Fetched |
| 1.8 | Sari Sandbox: photorealistic 3D retail store simulation for embodied AI agents | 250+ interactive grocery items, 3 store configurations; benchmark vs human shoppers (SariBench) | Sari Sandbox: A Virtual Retail Store Environment for Embodied AI Agents (arXiv:2508.00400) | https://arxiv.org/abs/2508.00400 | arXiv (cs.CV) | 1 Aug 2025 | preprint | Global (Philippines authors) | Fetched |

Not found: public Walmart or Microsoft store-digital-twin outcome figures (Walmart items found are shelf-scanning only, see 3.x). Standard AI and Zebra: no usable page found (the search returned only Trigo). Walmart digital twin: "no public evidence found".

## 2. People counting, footfall, conversion, staffing

| # | Claim | Figure and what it measures | Source title | URL | Publisher | Date | Type | Region | Verified |
|---|---|---|---|---|---|---|---|---|---|
| 2.1 | Data-driven labour scheduling (footfall is a key input) cuts store labour cost | 4-12% cost savings, plus shorter checkout queues and more floor staff; up to 30% labour-cost difference between stores with equal sales | Smarter schedules, better budgets: How to improve store operations | https://www.mckinsey.de/industries/retail/our-insights/smarter-schedules-better-budgets-how-to-improve-store-operations | McKinsey | undated | analyst | Global | Snippet only (page timed out) |
| 2.2 | AI people counting vs traditional footfall counters, DFS Wednesbury store | Counts 24% more accurate than traditional counters; dwell time +12%; revenue uplift shown only as placeholder "GBP X.XM" (not disclosed) | DFS x Aura Vision | https://auravision.ai/case-studies/dfs-x-aura-vision | Aura Vision | Jan 2023 | vendor claim | EU (UK) | Fetched |
| 2.3 | Pose-based privacy-preserving video analytics in a public market: directional flow, dwell, movement | 18 days of data incl. a festival; most visits 3-4 min, peak-period mean about 22 min; over 60% of foot traffic in about 30% of the space | A Case Study in Responsible AI-Assisted Video Solutions: Multi-Metric Behavioral Insights in a Public Market Setting (arXiv:2603.04607) | https://arxiv.org/abs/2603.04607 | arXiv (cs.CY), UNC Charlotte | 4 Mar 2026 | preprint | US | Fetched |
| 2.4 | Supermarket tracking with head detection and track heatmaps | 24 h supermarket dataset; 98% accuracy in training, 93% in evaluation (customer vs staff classification) | Towards in-store multi-person tracking using head detection and track heatmaps (arXiv:2005.08009) | https://arxiv.org/abs/2005.08009 | arXiv (cs.CV) | 16 May 2020 (v2 2 Jul 2020) | preprint | Global | Fetched |
| 2.5 | Honeywell survey: Middle East retailers on AI and camera vision | 76% invested in AI; 44% plan more in 2 years; 44% cite computer vision for store operations as main motivator; only 27% currently use machine/camera vision (privacy/regulation); sample size and method not stated | From Data to Delight: Retail Innovations Shaping the Middle East | https://www.honeywell.com/us/en/news/featured-stories/2025/10/from-data-to-delight-retail-innovations-shaping-the-middle-east | Honeywell (GITEX 2025) | 15 Oct 2025 | vendor claim (survey) | ME | Fetched |
| 2.6 | MAF Precision Media + Advertima: 3D visual-spatial sensors segment shoppers (families, young professionals...) for in-store screens in UAE Carrefour hypermarkets | No performance figures; expansion to UAE supermarkets "in coming months"; Carrefour 390+ stores in 12 markets, 700,000+ customers daily (company facts) | MAF Precision Media and Advertima set new retail media benchmark with AI rollout in Carrefour stores | https://www.zawya.com/en/press-release/companies-news/majid-al-futtaims-precision-media-and-advertima-set-new-retail-media-benchmark-with-ai-rollout-in-carrefour-stores-uki4vfpc | Zawya (press release) | undated (2026 copyright) | retailer/vendor press release | ME (UAE) | Fetched |

Gap: no independent public figure found linking people counting to conversion rate lift in grocery. "No public evidence found" (FootfallCam supermarket page says "conversion improved" but gives no number, see 4.x).

## 3. Empty shelves and out-of-stocks (lost sales, on-shelf availability)

| # | Claim | Figure and what it measures | Source title | URL | Publisher | Date | Type | Region | Verified |
|---|---|---|---|---|---|---|---|---|---|
| 3.1 | Baseline cost of out-of-stocks in US grocery | 92.6% average on-shelf availability, top 25 categories (7.4% not on shelf); about 40% of shoppers postpone or buy elsewhere, about 20% would not buy at that store; almost 3% of sales at risk, about USD 200,000 per average supermarket per year. Sample: 1,600 items, 7 DSD categories, 20 stores, 14 days; 1,000 shopper interviews; 500 more stores daily data | New GMA study shows rising incidence of out-of-stocks (Roland Berger for GMA) | https://www.supermarketnews.com/mergers-acquisitions/new-gma-study-shows-rising-incidence-of-out-of-stocks | Supermarket News | 10 Jun 2002 | analyst (industry study, old) | US | Fetched |
| 3.2 | Often-cited Gruen and Corsten out-of-stock numbers | Retailers lose about 4% of annual sales, manufacturers about 2.3%; industry average out-of-stock about 8.3% | A Comprehensive Guide to Retail Out-of-Stock Reduction in the FMCG Industry (Gruen and Corsten) | https://www.fmi.org/forms/store/ProductFormPublic/a-comprehensive-guide-to-retail-out-of-stock-reduction-in-the-fast-moving-consumer-goods-industry-pdf-download | FMI / GMA | 2002 study; guide 2008 (sources conflict on year) | analyst | Global | Snippet only (FMI news page failed to load; do not cite until original opened) |
| 3.3 | Simbe robotic shelf scanning, unnamed large US grocer | Pilot 2 = 35 stores; ~30% OSA increase in six weeks; 35% reduction in controllable OOS; "USD 200K+ per store" annualised sales lift; "statistically significant vs control" (control size not given); 99% task completion, associates rate 4.1/5 | How a leading grocer improved on-shelf availability and drove store profitability | https://www.simberobotics.com/resources/insights/how-a-leading-grocer-improved-on-shelf-availability-and-drove-store-profitability | Simbe Robotics | 3 Feb 2026 | vendor claim | US | Fetched |
| 3.4 | Simbe at a "leading European food retailer" | "Multiple large-format stores"; OOS -25% within first 60 days (body: -20 to -25%); controllable OOS -30%+ (body: 25-35%); 60%+ of detected outs restocked weekly; pricing accuracy +70% (paper-tag environment) | A Leading European Retailer Reduces Out-of-Stocks and Improves Pricing Accuracy | https://www.simberobotics.com/resources/customer-stories/a-leading-european-food-retailer-reduces-out-of-stocks-and-improves-pricing-accuracy-with-real-time-shelf-intelligence | Simbe Robotics | 24 Mar 2026 | vendor claim | EU | Fetched |
| 3.5 | Simbe independent study at a regional grocery partner (quoted in Carrefour UAE release) | Detected up to 10x more OOS than manual audits; 20% average OOS reduction at store level; more than 2% annual sales lift; "paid for itself as early as first month" | Carrefour employs more Tally inventory robots across its stores | https://www.simberobotics.com/news/carrefour-employs-more-tally-inventory-robots-across-its-stores | Simbe Robotics | 23-25 Feb 2021 | vendor claim | ME (UAE release; study is a US-region grocer, "independent" label is Simbe's) | Fetched |
| 3.6 | Carrefour UAE (MAF) Tally robots | 11 additional UAE stores (first live Sep 2019, Mall of the Emirates); scans about 3x per day; Simbe CEO says Carrefour "significantly reduced out-of-stocks" with no number | Majid Al Futtaim Retail expands Tally robot deployment... (via Retail Insight Network) | https://www.retail-insight-network.com/news/carrefour-uae-majid-al-futtaim-tally | Retail Insight Network | 26 Feb 2021 | press | ME (UAE) | Fetched |
| 3.7 | Morrisons + Focal Systems shelf-edge cameras | 200,000+ cameras in 498 stores in 8 months; customer availability improved by more than 2 percentage points across the estate; replenishment times fell "significantly" (no figure); won Grocer Gold 2025 | Shelf-edge AI cams boost availability at Morrisons | https://www.thegrocer.co.uk/events/shelf-edge-ai-cams-boost-availability-at-morrisons/706399.article | The Grocer | 8 Jul 2025 | press (award write-up) | EU (UK) | Fetched |
| 3.8 | Morrisons / Focal: scale and framing | 400-600 cameras per store; full shelf survey every hour; ~500 stores in 6 months; sponsored content paid for by Focal, no waste or sales numbers | How retailers zoom in on success with in-store AI cameras | https://www.thegrocer.co.uk/the-grocer-vision/how-retailers-zoom-in-on-success-with-in-store-ai-cameras/709673.article | The Grocer (sponsored) | 14 Oct 2025 | vendor claim | EU (UK) | Fetched |
| 3.9 | Walmart Canada chain-wide rollout of Focal Systems after 70-store pilot | No outcome numbers; real-time out-of-stock and low-stock alerts to associates | Walmart Canada Rolls Out AI-Powered Out-of-Stock Detection to All Locations | https://www.retailtouchpoints.com/topics/inventory-merchandising/walmart-canada-rolls-out-ai-powered-out-of-stock-detection-to-all-locations | Retail TouchPoints | 20 Sep 2022 | press | US/Canada (North America) | Fetched |
| 3.10 | Yango Tech Retail "AInventory" for Middle East retailers | Scans every 15 min; shelf availability "up to 10%"; operational efficiency +30%; sales "up to 5%". All vendor-stated, unverified | Yango Tech Retail introduces AInventory to empower Middle East retailers | https://www.zawya.com/en/press-release/companies-news/yango-tech-retail-introduces-ainventory-to-empower-middle-east-retailers-with-ai-driven-inventory-management-c1bex6vs | Zawya (press release) | undated (2026) | vendor claim | ME (KSA/UAE) | Fetched |
| 3.11 | Deep-learning OOS detection from shelf images | +1.8% mAP over prior state of the art; auxiliary tasks +3.7% mAP; depth normalisation +4.2% mAP (in-house dataset) | OOS-DSD: Improving Out-of-stock Detection in Retail Images using Auxiliary Tasks (arXiv:2510.16508) | https://arxiv.org/abs/2510.16508 | arXiv (cs.CV) | 18 Oct 2025 | preprint | EU (Croatia) | Fetched |

## 4. Heatmaps, dwell time, layout and promo placement uplift

| # | Claim | Figure and what it measures | Source title | URL | Publisher | Date | Type | Region | Verified |
|---|---|---|---|---|---|---|---|---|---|
| 4.1 | Supermarket aisle conversion after layout change (three unnamed cases) | Snack aisle conversion 6.8% to 12.5%, aisle sales contribution +28%; moving high-margin categories to stronger zones +19% sales; replicating best layouts across 15 stores +14% category conversion. No periods or method given | Supermarket Aisle Conversion | https://www.footfallcam.com/Industries/SupermarketsAisleConversion | FootfallCam | undated | vendor claim | Global (Malaysia/UK vendor) | Fetched |
| 4.2 | FootfallCam supermarket page: "queue time reduced within 4 weeks", "conversion improved after layout changes" | No numbers, no baseline; ROI "on request" | Supermarket Store Intelligence | https://www.footfallcam.com/Industries/Supermarkets | FootfallCam | undated | vendor claim | Global | Fetched |
| 4.3 | Heat mapping of customer paths plus staffing changes, apparel retailer | +8% sales per shopper, about USD 750K more revenue per store per year (apparel, not grocery) | StrataVision large apparel retailer case study | https://cdn.featuredcustomers.com/CustomerCaseStudy.document/stratavision_large-apparel-retailer_970205.pdf | StrataVision via FeaturedCustomers | undated | vendor claim | US | Snippet only |
| 4.4 | Reinforcement-learning shopper trajectories on a store grid, with a 3D digital twin | Real customer paths deviate on average 28% from shortest paths (abstract); RL trajectories match real behaviour better than heuristics for impulse-purchase rates and shelf traffic | Modelling Customer Trajectories with Reinforcement Learning for Practical Retail Insights (arXiv:2605.18449) | https://arxiv.org/abs/2605.18449 | arXiv, Lee, Barde, Cohen, Nowrouzezahrai | 18 May 2026 | preprint | Global (Canada) | Fetched (match claim from search summary; abstract figure only 28%) |
| 4.5 | DFS: AI vision dwell-time measure | Dwell +12% (see 2.2) | see 2.2 | | | | vendor claim | EU (UK) | Fetched |

Sales-per-shopper and conversion lifts above are almost all vendor-reported on non-grocery or unnamed retailers. No independent grocery study found.

## 5. Checkout and queue impact

| # | Claim | Figure and what it measures | Source title | URL | Publisher | Date | Type | Region | Verified |
|---|---|---|---|---|---|---|---|---|---|
| 5.1 | Long lines make shoppers leave | 45% of American consumers say they left a store because of long lines in the past six months; sample size not stated | Long Checkout Lines Drive Away 45% of Consumers: Kurv Research | https://retail-insider.com/retail-insider/2026/11/long-checkout-lines-drive-away-45-of-consumers-kurv-research/ | Retail Insider (report by payments firm Kurv) | 30 Nov 2026 | vendor claim (survey) | US | Fetched |
| 5.2 | Reported 12-minute average tipping point where shoppers abandon a line | Seen in search snippet only; the fetched article did not confirm it | same | same | same | same | vendor claim | US | Snippet only, do not use |
| 5.3 | Labour scheduling with footfall inputs also shortens checkout queues | see 2.1 | McKinsey | see 2.1 | | | analyst | Global | Snippet only |
| 5.4 | Checkout-free formats (Trigo with REWE, Tesco, ALDI Nord, Netto; MAF Carrefour City+) | See 1.5, 1.7: no wait-time figures published | | | | | press | EU / ME | Fetched |

Gap: Chain Store Age "retail wait times surged 61%" (https://chainstoreage.com/store-wait-times-have-surged-61-2022) returned 403; not verified.

## 6. Energy and cold-chain monitoring

| # | Claim | Figure and what it measures | Source title | URL | Publisher | Date | Type | Region | Verified |
|---|---|---|---|---|---|---|---|---|---|
| 6.1 | Refrigeration heat recovery with thermal storage in a supermarket (one year of metered data, northern England store) | Emissions -13%; energy consumption -18% (vs the study's reference baseline) | Research suggests fridges could reduce supermarket emissions (paper in Applied Energy, 15 Apr 2020) | https://imperial.ac.uk/news/197495/research-suggests-fridges-could-reducing-supermarket | Imperial College London | 3 Jul 2020 | peer-reviewed (university news on journal paper) | EU (UK) | Fetched |
| 6.2 | Outsourced 24/7 refrigeration alarm triage, 55 stores | Food-loss expense -67% over 8 months, saving USD 31,891 vs control stores (as quoted by search summary) | Emerson alarm management case study | https://climate.emerson.com/documents/alarm-management-case-study-en-gb-3619622.pdf | Emerson | undated | vendor claim | US/global | Snippet only (both PDF links returned 404) |
| 6.3 | IoT monitoring of retail refrigeration | Refrigeration problems about 15% (USD 300 million) of one retailer's cost (unnamed); no measured savings | IoT solution for retail refrigeration | https://www.cognizant.com/case-studies/iot-solution-retail-refrigeration | Cognizant | undated | vendor claim | US | Snippet only |
| 6.4 | Danfoss connected monitoring savings | Danfoss page returned 403 | 5 ways connected monitoring... | https://www.danfoss.com/en-gb/about-danfoss/articles/dcs/5-ways-connected-monitoring-and-management-systems-can-save-food-retailers-money-right-now | Danfoss | undated | vendor claim | Global | Not verified |
| 6.5 | Honeywell Middle East article does not address energy | n/a | see 2.5 | | | | | ME | Fetched |

Gap: no Middle East (GCC) cold-chain or store-energy figure found. "No public evidence found" for GCC.

## 7. Academic work and metrics we could add (see also 2.3, 2.4, 3.11, 4.4, 1.8)

All four preprints above were opened and abstracts read. Additional leads seen in search results but not opened: MDPI Electronics 13(23):4730 (retail tracking), Sensors 2024 24(2):693 "Enhanced Out-of-Stock Detection in Retail Shelf Images Based on Deep Learning" (PMC10819825), Bristol "Enhancing store layout decision with agent-based simulations of consumers' density". Treat as leads only.

### Metrics we could add (candidates, each tied to evidence above)
- On-shelf availability % per aisle/shelf (basis: 3.1, 3.3, 3.7 report OSA and OOS %).
- Out-of-stock duration (time from gap detected to restocked; 3.4 reports "60%+ of outs restocked weekly", "30% of gaps resolved in 12 h").
- Lost-sales estimate = OOS time x sales rate (3.1 gives about 3% of sales at risk; baseline is old).
- Zone conversion (aisle visitors to buyers; 4.1 uses this metric).
- Dwell-time distribution rather than mean (2.3 shows right-skewed dwell, mean 22 min vs typical 3-4 min).
- Space concentration index: share of traffic in x% of area (2.3: 60% of traffic in 30% of space).
- Path directness vs shortest path (4.4: 28% average deviation).
- Customer vs staff separation (2.4) so counts exclude employees.
- Queue length and abandonment rate (5.1 context).
- Labour-hours vs footfall mismatch (2.1 / McKinsey, when verified).
- Fixture temperature excursion minutes and food-loss risk (6.2, when verified).
- Walking distance per basket for layout what-ifs (1.1 Lowe's used this in simulation).

## 8. How competitors position and demo these products

- NVIDIA / Lowe's / Kroger (US): story-led, pilots with no published outcome numbers. Message: "simulate before you change the store", AR headset for associates, layout what-ifs with simulated avatars (1.1-1.4).
- Simbe (US/ME/EU): outcome-led case studies with specific percentages (OSA +30%, OOS -35%, USD 200K per store, 3.3-3.5), always vendor-reported; control group mentioned but not described. Customer often unnamed.
- Focal Systems (US/EU): scale-led (200,000 cameras, 498 stores in 8 months) and awards (Grocer Gold) rather than sales numbers (3.7, 3.8).
- Trigo (EU): "frictionless" store openings with named grocers, press-release driven, no performance data (1.5).
- VusionGroup (EU): connected-store narrative around ESLs, cameras and rails with named retailer pilots (Carrefour, Walmart rollout reference) and no results yet (1.6).
- FootfallCam / Aura Vision (UK/Global): analytics dashboards: conversion, dwell, queue, aisle; small number of "before/after" cases with numbers but no methodology (2.2, 4.1, 4.2).
- Regional angle, GCC: firsts and flagship stores ("first in the region", 1.7, 3.6), retail media (2.6), AI-readiness surveys (2.5; Al-Futtaim white paper in Khaleej Times, 22 Apr 2025: about 93% cite skills gaps as barrier, 70%+ data preparation, nearly half lack of executive support; https://www.khaleejtimes.com/business/ai-gcc-retail-hurdles, fetched). Privacy is a recurring message (City+ says no facial recognition or biometrics; 2.5 shows only 27% use camera vision, partly due to privacy).
- Common pattern: the demo is a headline percentage plus a dashboard screenshot. Very few cite sample, period or control. A presentation that states sample, period and "vendor claim" would be more credible than competitors.

## Summary

Counts of rows (including snippet-only rows, which are marked): area 1 digital twins 8; area 2 people/footfall 6; area 3 out-of-stock 11; area 4 heatmap/layout 5; area 5 queues 4 (1 firm figure); area 6 energy/cold chain 5 (1 firm figure); area 7 academic: 5 arXiv items (1.8, 2.3, 2.4, 3.11, 4.4) plus 1 peer-reviewed (6.1). Total: about 39 rows, of which about 30 were fetched and confirmed.
By region (fetched rows): Middle East 9 (1.7, 2.5, 2.6, 3.5, 3.6, 3.10, plus the Khaleej/Al-Futtaim item and regional tie-ins), US 8 (1.1-1.4, 2.3, 3.1, 3.3, 5.1), Europe/UK 8 (1.5, 1.6, 2.2, 3.4, 3.7, 3.8, 3.11, 6.1).

Strong: out-of-stock cost and OSA gain (3.1 sample is well described but from 2002; 3.3, 3.4, 3.7 recent but vendor or award write-ups); Morrisons +2 percentage points availability across 498 stores (3.7) is the most credible large-scale figure; arXiv 2603.04607 gives real dwell and space-concentration data; Imperial energy figures are peer-reviewed.
Weak: every uplift percentage for heatmaps, conversion and queues is vendor claim; Simbe 20% / 35% figures have no independent audit; Yango figures are marketing.
Missing: any published Walmart, Microsoft, Standard AI or Zebra twin outcome; independent grocery conversion lift from people counting; queue wait reduction figures; GCC energy or cold-chain data; GCC retailer outcome numbers (Lulu, Spinneys, Panda found nothing). Snippet-only items (2.1, 3.2, 4.3, 5.2, 6.2, 6.3, 6.4) must be opened before any use. Some fetched pages carry odd dates (2026) as shown by the sites; recheck dates before citing.
