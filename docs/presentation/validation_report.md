# Validation report: research_findings.md (step 1, Research check)

Checked 2026-12-09. Method: every URL re-opened with WebFetch; where a page failed, one or more alternative sources were tried (WebSearch, mirror URLs, the downloaded PDF). "Stale" = older than 3 years (before 9 Dec 2023). The research file was not edited.

Status legend: VERIFIED = page opened, figure/date/context match. MISMATCH = page opened, differs from the claim. UNREACHABLE = could not open the original page. VENDOR-CLAIM-ONLY = figure confirmed on the page but it is a vendor or vendor-commissioned statement with no independent evidence.

Rows for this repo's research file keep the original numbering.

## 0. PranaTree self-description
Not re-checked (pranatree.ai is a single-page app; out of scope for URL verification). Treat as UNVERIFIED by this report. Use only what the user confirms about PranaTree.

## 1. Digital twins in retail

| # | Status | What I saw on the page | Notes |
|---|---|---|---|
| 1.1 Lowe's / NVIDIA | VERIFIED | 20 Sep 2022. "more than 2,000 stores", "tens of millions of weekly transactions", testing digital twins in Mill Creek, Wash. and Charlotte, N.C. "over 600" = photorealistic 3D product assets (NOT stores). 3D heatmaps described as a capability to help associates place items bought together. No outcome figure. | STALE (>3 yrs). Vendor blog. Capability, not result. |
| 1.2 Kroger / NVIDIA | VERIFIED | 22 Mar 2022. "nearly 2,800 stores", "nine NVIDIA DGX A100 systems", "digital twin simulations ... virtual models designed to accurately reflect store layouts". | STALE. Press release; no outcome. |
| 1.3 VentureBeat | VERIFIED | 4 Apr 2022. No figures. Lowe's planograms vs actual layout; Kroger digital twin may show traffic jams from a new layout. | STALE. |
| 1.4 NVIDIA retail page | VERIFIED | "physically accurate digital twins"; "more than 9 in 10 retail and CPG leaders now actively engaged with AI"; no source named for the 9-in-10 figure. | Undated; the statistic is unsourced on the page, so do not use it. |
| 1.5 Trigo / REWE | VERIFIED (partly) | 15 Mar 2023. 600 m2, "around 13,000 stock-keeping units", "partnerships like REWE, Tesco, ALDI Nord and Netto", "dozens of stores in Europe". "3D representation" wording NOT on the page. | STALE (Mar 2023). Drop the "3D representation" wording. |
| 1.6 Carrefour / VusionGroup | VERIFIED | 12 Jun 2025. About 70,000 ESLs, 500 cameras, 7,000 EdgeSense rails at Villabe. "already deployed in 35 stores" refers to VusionGroup shelf cameras generally, not the pilot. Only result: "gaining valuable insights from shelf cameras that detect out-of-stock items". | Research row says "shelf cameras already in 35 stores" without saying it is not specific to the pilot: clarify. |
| 1.7 Carrefour City+ | VERIFIED | 6 Sep 2021. "97 AI/ML cameras", "over 1,300 items", "10 shoppers at any given point in time" (Covid rules), "region's first AI-powered check-out free Carrefour City+ store". | STALE (2021). Press. "First" is the publisher's wording. |
| 1.8 Sari Sandbox | VERIFIED | arXiv 2508.00400, 1 Aug 2025, ICCV 2025 RetailVision Workshop. Over 250 interactive grocery items, three store configurations, SariBench. | Preprint/workshop; research label "preprint" is fine. |

## 2. People counting, footfall, staffing

| # | Status | What I saw | Notes |
|---|---|---|---|
| 2.1 McKinsey labour scheduling | UNREACHABLE (original) / partly VERIFIED via search | mckinsey.de timed out twice; mckinsey.com.br timed out. A search summary of the McKinsey page confirms "labor-cost differences of up to 30 percent, even if the stores' sales are equal". The "4-12%" saving is attributed to McKinsey only second-hand (Dayforce blog). "Shorter checkout queues" not confirmed. | Undated in research file; page date unknown (appears older than 3 yrs). Do not use 4-12% or the queue claim; 30% is the only safe figure and only with the wording below. |
| 2.2 DFS / Aura Vision | VENDOR-CLAIM-ONLY | Jan 2023. "24% more accurate" than traditional footfall counters. The 12% is time shoppers spent in store after relocating high-engagement products away from the entrance (it is a dwell time rise tied to a layout change, not a counter result). Revenue uplift is a placeholder "GBP X.XM". | STALE (Jan 2023). Vendor case study; research row mixes the two figures: separate them. |
| 2.3 Public-market pose analytics | VERIFIED | arXiv 2603.04607, 4 Mar 2026. 18 days incl. festival 2-4 May; most visits about 3-4 min; peak mean about 22 min; over 60% of traffic in about 30% of venue. | Preprint, public market, not a supermarket. |
| 2.4 Supermarket head detection | VERIFIED | arXiv 2005.08009, 16 May 2020. 24 h of footage; 98% training / 93% evaluation accuracy at classifying customers vs staff. | STALE (2020). Preprint. Accuracy is customer/staff classification, not counting. |
| 2.5 Honeywell ME survey | VENDOR-CLAIM-ONLY | 15 Oct 2025. 76% invested in AI; 44% plan more within two years; 44% name computer vision for store operations as main motivator; 27% use machine/camera vision. Attributed only to "Honeywell research"; no sample size or method. | Vendor survey, methodology absent. |
| 2.6 MAF / Advertima | VERIFIED (no performance figures) | No publication date (only (c) Zawya 2026). "over 390 stores", 12 markets, "over 700,000 customers" daily. No results. | Undated. Company facts only. |

## 3. Empty shelves and out-of-stocks

| # | Status | What I saw | Notes |
|---|---|---|---|
| 3.1 GMA / Roland Berger | VERIFIED | Supermarket News, 10 Jun 2002. 92.6% availability in top 25 categories; 40% postpone or buy elsewhere; "Twenty percent of the time, they won't buy at that store"; "almost 3% of supermarket sales at risk"; "almost $200,000 in annual sales per average supermarket". 1,000 shoppers, 1,600 items, 7 DSD categories, 20 stores, 14 days. | STALE by 24 years. Do not use as a current figure. Also note the page says "20% of the time" (of those out-of-stock events), not 20% of shoppers. |
| 3.2 Gruen and Corsten | UNREACHABLE (FMI store page, socket hang up) / secondary only | Alternative: search summaries describe a 2002 GMA study (Corsten and Bharadwaj) giving a world average 8.3% out-of-stock, 661 outlets, 71,000 consumers, 29 countries; the "4% sales loss" is described only as "research indicates". The FMI news-archive URL also failed. The "2.3% manufacturers" figure not confirmed. | STALE (2002/2008). 8.3% is a 2002 global figure; 4% and 2.3% unconfirmed. Do not use. |
| 3.3 Simbe unnamed US grocer | VENDOR-CLAIM-ONLY | 3 Feb 2026. Second pilot phase 35 additional stores (after a four-store phase); roughly 30% OSA increase in six weeks; 35% reduction in controllable OOS; "more than $200K in annual sales lift per store"; "consistently outperformed the control group with statistically significant gains". | Vendor case study, customer unnamed, control group not described. "35 stores" is the second phase only. |
| 3.4 Simbe European retailer | VENDOR-CLAIM-ONLY | 24 Mar 2026. OOS fell 25% within first 60 days; 20-25% across proof-of-technology stores; controllable OOS 30%+ (summary) vs 25-35% (results); more than 60% of detected outs restocked weekly. | Vendor, unnamed. Internal inconsistency in the page itself (headline vs body). |
| 3.5 Simbe "independent" study | VENDOR-CLAIM-ONLY | 25 Feb 2021 (also lists 23 Feb). Unnamed "top-three consulting firm" studied Tally at a regional grocery partner: up to ten times more OOS than manual audits; about 20% store-level OOS reduction; more than 2% annual sales lift; can pay for itself by first month. | STALE (2021). Vendor-quoted; study not published. The wording is "up to"/"can". |
| 3.6 Carrefour UAE Tally | VERIFIED (one detail not) | 26 Feb 2021. 11 additional stores; first launched Sep 2019; checks shelves three times a day; Simbe CEO quote "they've significantly reduced out-of-stocks". Mall of the Emirates is NOT named on this page (the Simbe page names Mall of Emirates). | STALE. Quote is from the vendor CEO, no figure. |
| 3.7 Morrisons / Focal | VERIFIED | The Grocer, 8 Jul 2025, Gold Awards. 200,000+ cameras, 498 stores, eight months; "raised customer availability by more than 2 percentage points across the estate"; Morrisons also reported higher sales and less waste, no figures. | Award write-up; availability metric not defined independently. |
| 3.8 Morrisons sponsored feature | VENDOR-CLAIM-ONLY | 14 Oct 2025. Marked "Paid for by Focal Systems". 400-600 cameras per store, hourly shelf survey, about 500 stores in six months. | Sponsored content: not independent. Camera count per store is the only new figure. |
| 3.9 Walmart Canada / Focal | VERIFIED | 20 Sep 2022. 70-store pilot, then chain-wide rollout; real-time OOS/low-stock flags; no outcome metrics. | STALE. |
| 3.10 Yango Tech AInventory | VENDOR-CLAIM-ONLY | Undated (c Zawya 2026). "scan shelves every 15 minutes"; "boosting shelf availability by up to 10%"; "30% increase in operational efficiency"; "up to a 5% increase in sales". | Press release, undated, "up to". Do not use as a typical result. |
| 3.11 OOS-DSD | VERIFIED | arXiv 2510.16508, 18 Oct 2025. +1.8% over state of the art; +3.7% from auxiliary learning; +4.2% from depth normalisation (mAP). | Preprint; model-benchmark metric, not business impact. |

## 4. Heatmaps, dwell, layout

| # | Status | What I saw | Notes |
|---|---|---|---|
| 4.1 FootfallCam aisle conversion | VENDOR-CLAIM-ONLY | Undated. Case 1 (8,500 sq ft mall-based): snack aisle conversion 6.8% to 12.5%, sales contribution improved by 28%. Case 2 (12,000 sq ft): +19% sales for high-margin categories moved to stronger zones. Case 3 (15 stores): best layouts improved average category conversion by 14%. All anonymous. | Undated, anonymous, no method. +28% is a contribution share, not sales growth. |
| 4.2 FootfallCam supermarkets | VERIFIED (no numbers) | "Queue time reduced within 4 weeks", "Conversion improved after layout changes"; no values; ROI on request. | Do not cite as evidence. |
| 4.3 StrataVision apparel | VENDOR-CLAIM-ONLY | Original PDF was machine-read (pdftotext): "8% increase in sales-per-shopper, resulting in an additional $750K in annual revenue per store", apparel retailer, unnamed, cameras + heat mapping + staffing. Upgraded from snippet-only. | Undated, apparel not grocery, vendor-supplied. |
| 4.4 RL shopper trajectories | VERIFIED (partly) | arXiv 2605.18449, 18 May 2026, AAMAS 2026. Abstract summary: RL paths match real customer behaviour better than TSP and nearest-neighbour heuristics, give better impulse-purchase and shelf-traffic estimates, similar estimated profit gains from shelf repositioning. Data from a CONVENIENCE store. I could not re-confirm the "28%" figure (the summary I received did not include it). | 28% UNCONFIRMED this pass. Preprint; do not use the 28%. |
| 4.5 DFS dwell | see 2.2 | | |

## 5. Checkout and queues

| # | Status | What I saw | Notes |
|---|---|---|---|
| 5.1 Kurv / Retail Insider | VENDOR-CLAIM-ONLY | 30 Nov 2026. "Nearly half of American consumers (45%) say they've left a store because of long lines in the past six months." Sample size not stated. | Vendor survey (payments firm Kurv); self-reported. |
| 5.2 12-minute tipping point | MISMATCH (research file wrong) | The article DOES state it: Kurv's research says the average consumer leaves after 12 minutes in line, "Twelve minutes is an average, not a guaranteed window". No methodology. | The research file says the article did not confirm it; it does. Still vendor, no method. |
| 5.3 McKinsey queues | UNREACHABLE | See 2.1. | Do not use. |
| 5.4 Checkout-free formats | VERIFIED (no wait-time figures) | See 1.5, 1.7. | |
| Gap: Chain Store Age 61% | UNREACHABLE | 403. No alternative source found. | Do not use. |

## 6. Energy and cold chain

| # | Status | What I saw | Notes |
|---|---|---|---|
| 6.1 Imperial / Applied Energy | VERIFIED | 3 Jul 2020 (paper 15 Apr 2020). Emissions -13% and energy -18% for the best system (heat recovery + thermal storage). A computer SIMULATION on one year of data from ONE supermarket in northern England vs a baseline and five configurations. | STALE. Simulation, one store; the research row omits that it is simulated. |
| 6.2 Emerson alarm triage | UNREACHABLE (404 on en-gb and en-ca PDF) / partly via search | Search results confirm Emerson took over monitoring/triaging refrigeration alarms for 55 stores (test case). The -67% and USD 31,891 were not seen on any page. | Do not use the figures. |
| 6.3 Cognizant IoT refrigeration | UNREACHABLE / MISMATCH | Case-studies landing page opened; neither "15%" cost nor "USD 300 million" found. | Do not use. |
| 6.4 Danfoss | UNREACHABLE (403 on both URLs) / secondary via search | Search summaries only: Alsense food waste reduction "up to 30%" (Microsoft story says 40%), refrigeration energy "up to 15%" (another source "up to 30% energy cost"). Figures conflict. | Vendor, conflicting, not seen on page. Do not use. |
| 6.5 Honeywell ME article | VERIFIED | See 2.5; no energy content. | |

## Gaps confirmed
No independent grocery study found linking footfall or heatmaps to conversion lift; no GCC cold-chain or energy figure. Nothing found to close either gap in this pass.

## Safe for a customer slide (with source-supported wording)

Always label as "vendor-reported" where noted; no real-customer or PranaTree retail result is implied. Add source and date on the slide.

1. Context, not outcomes (NVIDIA, 20 Sep 2022): "Lowe's is testing digital twins in Mill Creek, Wash., and Charlotte, N.C." Use as: "Large retailers are piloting store digital twins." No result claim.
2. Kroger / NVIDIA (22 Mar 2022): "digital twin simulations ... virtual models designed to accurately reflect store layouts and other operations." Pilot announcement only. Slight staleness; label 2022.
3. Morrisons / Focal Systems (The Grocer, 8 Jul 2025): "Focal Systems installed more than 200,000 shelf-edge cameras across 498 Morrisons stores in eight months, raising customer availability by more than 2 percentage points across the estate." Source: Grocer Gold Awards write-up (not independent audit).
4. Simbe (vendor, 3 Feb 2026): "In a pilot at a US grocer, Simbe reports about a 30% increase in on-shelf availability within six weeks and a 35% reduction in controllable out-of-stocks versus a control group." Label: vendor-reported, customer unnamed. Do not quote USD 200K per store without the label.
5. Honeywell (15 Oct 2025): "Honeywell research: 76% of Middle East retailers have invested in AI; only 27% currently use machine or camera vision." Label: Honeywell survey, sample size not published.
6. Kurv (Retail Insider, 30 Nov 2026): "Nearly half of American consumers (45%) say they've left a store because of long lines in the past six months." Label: Kurv survey, self-reported, US.
7. Imperial College (3 Jul 2020, Applied Energy): "In a simulation of one UK supermarket, heat recovery with thermal storage cut energy use by 18% and emissions by 13%." Label: simulation, 2020.
8. Carrefour / VusionGroup (12 Jun 2025): "Carrefour is piloting about 70,000 electronic shelf labels, 500 cameras and 7,000 rails in one hypermarket." No results claimed.
9. MAF Carrefour City+ (6 Sep 2021): "97 AI/ML cameras, over 1,300 items; the region's first AI-powered checkout-free Carrefour City+ store." Label 2021 and attribute "first" to the publisher.

Not safe (do not put on a slide): 1.4 NVIDIA 9-in-10 figure (no source), 1.5 "3D representation" wording, 2.1 4-12% and queue claims, 2.2 DFS 24% / 12% (vendor, early 2023, ambiguous), 3.1 / 3.2 (2002 data), 3.5 (stale, unpublished study), 3.10 (up to claims, undated), 4.1 / 4.3 (anonymous or apparel, undated), 4.4 "28%", 5.1 is usable only with label, 6.2-6.4 (unverified figures), Chain Store Age 61%.
