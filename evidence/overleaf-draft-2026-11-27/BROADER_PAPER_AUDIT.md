# Broader paper consistency audit

Updated on December 10, 2026. This audit applies to the local paper snapshot at
`paper/source`; it does not claim that the live Overleaf project has identical
line numbers. The local snapshot should not be copied wholesale to Overleaf.

## Required main-paper replacements

1. In `main.tex`, replace the complete abstract with `main_abstract.tex`.
2. In `introduction.tex`, replace the system-positioning paragraphs before the
   contribution list with `introduction_system_claims.tex`, and replace the
   empirical contribution item with `introduction_empirical_contribution.tex`.
   Source compatibility validation and audience evaluation are separate checks;
   not every completed condition demonstrates that the audience exercised the
   treatment.
3. In `experiment.tex`, replace the stale subjects, protocol, and five-arm
   design subsections with `experiment_setup_current.tex` and its two table
   inputs. Then insert `experiment_results.tex`.
4. Remove `\input{case}` from the main-paper sequence or move it to a clearly
   marked historical appendix. It reports a 661-entry MDAnalysis cohort and
   five repair rounds, which duplicates and conflicts with the current
   1,514-target, two-repair study.

## Stale or unsupported material in the local snapshot

- `experiment.tex:23--30` lists historical 148/149/235/171/161/1,032 cohorts
  as current subjects. The matched study instead contains 2,814 targets across
  seven banks.
- `experiment.tex:41--56` uses A1/A2/B2 terminology and a five-repair protocol.
  The current matched study uses resource conditions $O,R,A,H,RA,RH,AH,RAH$
  and audience rounds $R_0,R_1,R_2$.
- `experiment.tex:58--138` contains historical documentation tables that use
  different models, manifests, and repair policies. They should be moved to an
  appendix rather than displayed beside the current results.
- `experiment.tex:139--190` says the ablation has no measurements, defines only
  five arms, and reserves 161 targets. All three statements are stale.
- `case.tex` repeats the historical MDAnalysis cohort and explicitly says that
  the newer study is incomplete. Keeping it in the main input duplicates
  incompatible evidence.
- `introduction.tex:144--148` claims evaluation across two scientific domains.
  The completed Original/D1 comparison now covers six libraries and seven
  banks.
- `introduction.tex:125--126` and `:141--142` imply that every retained change
  already passed a fresh audience validation. The completed hint conditions
  include runs in which no embedded hint was emitted, so this sentence is too
  strong for the current evidence.

## Evidence boundaries retained by the replacement

- Native acceptance is not independent-oracle accuracy.
- $R_1$ and $R_2$ repair the audience program; they do not revise D1.
- D2 is a separately authored and frozen README follow-up.
- A completed treatment condition does not prove that an alias was invoked or
  that an embedded hint was emitted.
- RDPro Java alias conditions use a different repair-prompt protocol from the
  cited O/D1 baselines. Their $R_0$ values are descriptive, but their $R_1/R_2$
  totals are not used as treatment deltas.
- Partial, blocked, and unlaunched conditions remain absent rather than being
  reported as zero.

## Local build check

The replacement fragments compile together in a two-column LaTeX harness. The
check produced no undefined references, missing inputs, or overfull boxes; the
remaining messages are line-breaking warnings from the compact test harness.
The complete historical `paper/source/main.tex` snapshot does not compile with
the locally cached Tectonic bundle because `xkeyval.sty` is unavailable. This
is a local toolchain dependency failure, not an error reported from the
replacement fragments. The live Overleaf project was not opened or modified.
