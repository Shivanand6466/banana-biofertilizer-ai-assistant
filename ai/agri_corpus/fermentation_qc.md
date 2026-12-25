# Submerged Aqueous Fermentation & Liquid Bio-Fertilizer Quality Control

Source focus: Experimental submerged aqueous fermentation principles for plant-residue liquids. Always treat batch recipes as experimental until verified by laboratory analysis.

## Submerged Aqueous Fermentation (NOT Osmosis)
Banana2Bio IoT uses **submerged aqueous fermentation** — **not** dry osmosis or osmotic sap extraction. Chopped banana residues (leaves, pseudostem, stalks, flower buds, or peels) are kept **fully submerged in water** with dissolved **jaggery** inside a clean food-grade vessel for **12–15 days** (completely distinct from the plant's target crop stage of Months 1–10).
- The water phase allows soluble ions and organic compounds to dissolve and diffuse into the liquid while limiting direct air exposure on the plant pieces.
- Keeping solids pushed below the liquid surface reduces surface oxygen contact and discourages raised fuzzy molds.

## Role of Jaggery
Jaggery (10 g per 500 mL experimental batch) is **NOT an NPK fertilizer source**. Its role in submerged aqueous fermentation is:
1. Providing simple sugars as **microbial carbon fuel** for Lactic Acid Bacteria (LAB) and native fermenting microbes.
2. Driving production of organic acids (mainly lactic acid and small amounts of acetic acid).
3. Supporting a **natural pH drop (typically ~3.8–5.0)**, which helps preserve the batch and suppress putrefactive spoilage microbes.

## Role of Wood Ash (Batch M7–8)
Clean hardwood ash (5 g in Batch M7–8) supplies **potassium (K) and calcium (Ca) with zero nitrogen (0 N)**. Because wood ash is strongly alkaline, it **raises pH** and must be carefully measured so the batch stays within safe pH limits. It should not be recommended on alkaline soils (pH > 7.5).

## Typical Fermentation Stages & Structured QC Tags
- **Days 1–4 (Sweet / Yeasty):** Active sugar breakdown, light foaming or CO2 bubbles, sweet-yeasty aroma.
- **Days 5–10 (Tangy / Pickled / LAB):** Lactic Acid Bacteria dominate, organic acids accumulate, pH tends to decline toward ~3.8–5.0.
- **Days 11–15 (Earthy / Mature):** Bubbling slows, liquid clears slightly, aroma softens to tangy-earthy.
- **Thin White Kahm Film (Skimmed & Submerged):** Flat, dryish white surface film from aerobic yeasts (**Safe / Active** tag). Skim it off cleanly and keep plant pieces submerged under the liquid level.

## Auto-Reject Spoilage Signs (Mandatory Bottling Lock)
If ANY of the following occur, fermentation has shifted to undesirable putrefaction or mold growth:
- **Rotten Egg / Sulfur** (hydrogen sulfide / sulfate reduction)
- **Sharp Ammonia** (excess nitrogen loss / high-pH breakdown)
- **Sewage / Butyric** (butyric acid spoilage)
- **Fuzzy Colored Mold (Green / Black / Blue)** (raised fuzzy fungal colonies — distinct from flat white Kahm film)

In Banana2Bio IoT, selecting any Auto-Reject tag immediately sets **`qc_status = REJECTED`** and **locks bottling (GPIO 18)** even if pH looks normal.

## Honest Scientific Claims & NPK Verification
Do **NOT** claim exact NPK percentages or commercial fertilizer bag ratios (such as `19-19-19`) from pH, TDS/EC, or fermentation duration alone. Describe profiles honestly as **N/K-leaning, low soluble P** until verified by an accredited laboratory ion assay (Nitrate/Ammonium N, Soluble P, K+, Na+, Cl− in mg/L).
