# Deck validation report: PranaTree_Supermarket_Digital_Twin.pptx (13 slides)

Method: python-pptx extraction of every shape, text, font, colour and position; overflow checked by text-width calculation (Liberation Sans metrics, wider than Calibri, so conservative); embedded images extracted and viewed; docs/sim_store_day.png viewed; Vusion source and pranatree.ai JS bundle fetched. Slides were NOT rendered to images (no LibreOffice), so visual alignment is checked by coordinates only.

## Verdict: FAIL on 6 items (all small text fixes), PASS on the rest

## 1. Numbers vs validated_findings.md: PASS (labels need 2 wording fixes, see 3 and 5)
- S2, S7: 45%, "past six months", Kurv, self-reported, US, 30 Nov 2026 = finding 6. PASS.
- S5: ~30%, 35%, six weeks, control group, "vendor-reported, customer unnamed", 3 Feb 2026 = finding 4. Morrisons >2 pp, 498 stores = finding 3, labelled awards write-up. PASS.
- S8: 18% / 13%, one UK supermarket, simulation, 3 Jul 2020 = finding 7. PASS (framing, see 3).
- S11: Lowe's 2022, Kroger 2022, Carrefour 70,000 / 500 / 7,000 (2025), Morrisons 200,000 / 498 / eight months / >2 pp = findings 1, 2, 8, 3. PASS. No results claimed for pilots. PASS.
- S12: 76% and 27% (Honeywell 2025, sample size not published), 45% (Kurv 2026), ~70,000 (Vusion 2025), MAF 97 cameras / 1,300 items / "described by the publisher" (2021) = findings 5, 6, 8, 9. PASS.
- Staleness (older than 3 years at Dec 2026): Lowe's and Kroger (2022), MAF (2021), Imperial (2020). All carry the year on the slide, so PASS, but 2021 and 2020 items are weak evidence; keep labels.
- No unsourced numbers found. No uplift figure attached to a capability slide (S4, S6 explicitly decline).

## 2. Europe column, slide 12: PASS (location correct), one wording note
Vusion press release (12 Jun 2025, https://www.vusion.com/newsroom/carrefour-vusiongroup-test-new-generation-connected-stores-edgesense/) places the hypermarket in Villabe (Essonne, 91), France, and calls Carrefour the first major grocer in Europe to adopt EdgeSense. "Europe" is correct. Note: the hardware is shelf labels plus cameras; the column is a single pilot, so "demand" in the S12 title is overclaimed (see 3). Optional fix: label the column "Europe (France)".

## 3. Overclaiming
- S5 title "Find empty shelves before shoppers do": FAIL. The feature is an on-demand scan/snapshot of simulated shelves (see CLAUDE.md), not a proactive real-time warning, and no finding supports "before". Fix: "Find empty shelves faster" or "See which shelves are empty, and for how long".
- S11 title "Big retailers already pilot twins and shelf cameras": FAIL (minor). Morrisons/Focal is an estate-wide rollout (498 stores), not a pilot; Lowe's/Kroger are twins, Carrefour/Morrisons are cameras. Fix: "Big retailers are already testing or rolling out store twins and shelf cameras".
- S8 title "Catch cold-chain faults, find energy savings" and 18% / 13% panel: FAIL. The 18% / 13% came from heat recovery with thermal storage in an academic simulation, not from a digital twin or camera system, so the slide implies the twin delivers it. Fix: title "Catch cold-chain faults early and test energy changes first"; caption under the numbers: "Heat recovery with thermal storage (hardware change), not a twin result. Academic simulation, not a PranaTree result."
- S12 title "Each region already shows demand for store vision": FAIL (minor). US column is a consumer queue complaint, Europe is one pilot. Fix: "Each region is already investing in store technology" or "Signals from each region".
- S12 column header "Dubai / GCC": FAIL. Honeywell figures are "Middle East", MAF store is UAE only. Fix: "Middle East".

## 4. Slide 10 caption "shown at two moments": FAIL (unverifiable)
docs/sim_store_day.png (identical to the slide image) is two side-by-side top-down heatmaps of the same store, the right one with more shoppers and hotter spots. There is no clock, hour label or caption in the image, so "two moments" cannot be confirmed as times of day. Fix: either add visible labels (for example "quiet hour" / "busy hour", taken from the sim state that produced them) or change the caption to "Heatmap of simulated shopper traffic on the store floor plan, shown for two simulated store states."

## 5. Numbers / ID labels in screenshots not in findings
- S9 left screenshot: orange gap boxes labelled "~1", "~2", "~3" and shelf-end "3" markers. Simulated empty-space estimates (items); not in findings. Acceptable only because slide is labelled "Simulated data" (it is). Prefer cropping or noting "~n = estimated items missing".
- S9 right screenshot: tracker IDs "#7198", "#7263". Internal-tech-looking IDs, not in findings. Fix: crop them out or blur, or caption "IDs are simulated".
- S3 and S10 images: no numbers visible. S10 text boxes "1 2 3" are rank badges, not data. PASS.
- No real customer data claimed anywhere; "Simulated data" tags on S1, S3, S9 (both), S10 plus footers. PASS.

## 6. pranatree.ai call to action (S13): FAIL
Site (single-page app, bundle /assets/index-TzzxZ8BM.js) wording: "Book a demo" (product cards, link to #contact), "Talk to us about your project", "Send message", email info@pranatree.ai; route /contact; the products list "NeoVizion: Physical AI, Robotics & Simulation". It does not say "walkthrough" and has no store digital twin page. Deck line "Book a walkthrough with PranaTree. pranatree.ai" is not site wording and the bare domain gives no route. Fix: "Talk to us about your project: pranatree.ai/contact or info@pranatree.ai" (or "Book a demo"). Also S13 step 3 "Walk through the twin" is fine as a deck term.

## 7. Palette and logo
- Colours used: FFC001, 000000, 48A823, F4F4F2, 171719 (theme --surface-2), B9B9B4 (theme --text-2): PASS.
- FAIL: 5CC337 (lighter green, 7 uses: year / source labels on S11 x4, S12 x3). Not in palette. Fix: change to 48A823 (contrast 5.88:1 on 171719, passes AA).
- Contrast: B9B9B4 on black 10.7:1, F4F4F2 on 171719 16.3:1, black on FFC001 12.8:1, black on 48A823 6.9:1. PASS.
- Logo: present on all 13 slides (S1 top left 1.30 x 0.59 in, S13 top right 1.00 x 0.46, S2-12 bottom right 0.73 x 0.33). Aspect ratio equals the image (2.20), no crop: PASS. Footer logo is small (0.73 in); consider 0.9 in. Note: image-1-1.png differs byte-wise from docs/pranatree_logo.png (resized/re-encoded), not a distortion.
- Fonts: Arial titles, Calibri body, consistent on every slide. PASS.
- Overflow / overlap by calculation: no text box overflows; S5/S7/S8 three-row stacks (1.78, 3.43, 5.08, each 1.34 high) do not overlap and end at 6.42 before the footer at 6.75; S12 column boxes stack without overlap; all pictures inside the 13.33 x 7.5 in slide. PASS (visual render not done).
- No NVIDIA or partner logo image in the deck (media = PranaTree logo + 7 store screenshots). PASS.
- Informational: pranatree.ai JS uses #0B0B10 / #C6F432 for its contact button, so the live site accent differs from the brand colours in theme.css; deck follows theme.css as instructed.

## 8. Business impact on capability slides: PASS
S4, S5, S6, S7, S8 each have "The twin measures / The business question / The manager decides" blocks. S3 (live view), S9 (detection) and S10 (heatmap vs spreadsheet) state the benefit in the title or body ("Decide from the twin, not the spreadsheet"); S9 has no explicit manager decision line: optional fix, add "Send staff to the empty shelf; see where customers are waiting".

## Internal technology detail
- S1 and S13: "Built on NVIDIA Omniverse and computer vision" names a vendor platform in text (no logo). Rule is no NVIDIA logo without approval; the text is allowed only if the user is happy to name it. Flag for user decision; otherwise replace with "Built on 3D simulation and computer vision".
- S9 "virtual cameras" is acceptable.

## Exact fix list
1. S5 title. 2. S8 title and 18% / 13% caption. 3. S10 caption or add time labels. 4. S11 title. 5. S12 title and "Dubai / GCC" -> "Middle East". 6. S13 CTA wording. 7. 5CC337 -> 48A823 on S11, S12. 8. Crop or label "#7198 / #7263" and "~n" on S9. 9. Decide on "NVIDIA Omniverse" text (S1, S13).
