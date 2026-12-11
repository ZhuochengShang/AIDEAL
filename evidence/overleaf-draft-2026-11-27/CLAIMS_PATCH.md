# Overleaf claim corrections

Updated on December 10, 2026. These replacements use only completed,
protocol-compatible evidence. The corresponding abstract, introduction,
experiment setup, results, and tables were applied to the live Overleaf project
and compiled there with zero errors on December 10.

## Live files synchronized

1. `main.tex`: current abstract installed.
2. `introduction.tex`: system positioning and empirical contributions updated;
   the long model identifier was rewritten as prose to avoid an overfull line.
3. `experiment.tex`: current subjects, protocol, eight-condition design, and
   evidence boundaries installed.
4. `experiment_results.tex`, `results_repair.tex`, and the current table inputs:
   completed Original/D1 and treatment results installed.
5. `relatedwork.tex`: the callable-interface comparison now states precisely
   that AIDEAL changes shipped aliases and native diagnostic guidance.

The live build reports zero LaTeX errors. Its remaining warnings are pre-existing
ACM image-description, bibliography-metadata, and underfull-box warnings; the
new introduction overfull warning was removed.

## Why the current claims are stale

The stale abstract and introduction describe a 2,823-target comparison. The
current matched Original/D1 evidence covers 2,814 targets across six libraries
and seven language or interface banks after the qualified-bank corrections.
Twenty-six condition rows now have complete receipts, but not every pair is a
valid treatment contrast. RDPro Java alias conditions use a different repair
prompt protocol from their cited baselines, so their cross-condition comparison
is limited to $R_0$ pending reconciliation.

Thumbnailator V4 preserves all 221 API IDs and reuses 215 task-compatible v2
chains per condition. It freshly reruns six inherited APIs whose task metadata
now contains compiled concrete receiver routes. Validation confirms that every
fresh prompt contains the exact invocation and that no request falls outside
the six-ID allowlist. V3 remains rejected because its delivered prompt omitted
the invocation.

The stale abstract also claims that D1 improves four of seven language banks
without distinguishing the evaluation stage. The current matched evidence is
mixed. At $R_0$, D1 improves SedonaDB, mir\_eval, MDAnalysis, and tslearn. At
$R_2$, only the SedonaDB and MDAnalysis gains remain; D1 trails Original in the
other five banks. The replacement abstract reports this narrower result and
preserves the boundary between native acceptance and independent output
accuracy.

## Related live result files

The same update should install the prepared replacements for
`experiment_setup_current.tex`, `experiment_results.tex`, `results_repair.tex`,
`tables/corrected_native_r0.tex`, and
`tables/completed_treatments.tex`. The result presentation now separates
the README comparison, completed treatment conditions, and repair gains.
Updating the abstract and introduction while leaving the old result section
would create an internal contradiction.
