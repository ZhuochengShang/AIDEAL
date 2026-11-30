# Overleaf claim corrections

Prepared on November 27, 2026. These replacements use only completed,
protocol compatible evidence. They do not modify the live Overleaf project.

## Live files that require correction

1. `main.tex`, lines around the abstract. Replace the complete
   `abstract` environment with `main_abstract.tex` in this folder.
2. `introduction.tex`, contribution item around line 122. Replace the item
   that claims a completed six library, 2,823 target study with
   `introduction_empirical_contribution.tex` in this folder.

## Why the current claims are stale

The live abstract and introduction describe a completed comparison across six
libraries and 2,823 targets. The current verified evidence contains twelve
completed bank condition rows. They cover Original and D1 for RDPro Java,
RDPro Scala, Thumbnailator, SedonaDB, and mir\_eval, plus Alias only for RDPro
Java and Error hints only for mir\_eval. All other libraries and treatment
conditions remain pending.

Thumbnailator V4 preserves all 221 API IDs and reuses 215 task-compatible v2
chains per condition. It freshly reruns six inherited APIs whose task metadata
now contains compiled concrete receiver routes. Validation confirms that every
fresh prompt contains the exact invocation and that no request falls outside
the six-ID allowlist. V3 remains rejected because its delivered prompt omitted
the invocation.

The live abstract also claims that D1 improves four of seven language banks.
That statement comes from the earlier R0 cohort. The current matched R0 through
R2 evidence shows mixed effects. D1 improves SedonaDB at both reported stages.
It improves mir\_eval at R0 but trails Original at R2, and it lowers native
acceptance for the two RDPro banks and Thumbnailator. The replacement abstract
reports this narrower result and preserves the boundary between native
acceptance and independent output accuracy.

## Related live result files

The same update should install the prepared replacements for
`experiment_results.tex`, `results_repair.tex`,
`tables/corrected_native_r0.tex`, and
`tables/completed_single_factor.tex`. The result presentation now separates
the README comparison, completed single-factor ablations, and repair gains.
Updating the abstract and introduction while leaving the old result section
would create an internal contradiction.
