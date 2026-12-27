# Reading the 27 December 2026 audit

This folder contains aggregate counts. The [dashboard](../../docs/public-dashboard.html) reads these files offline and compares the recorded Study 1 round counts with the [historical API table](../native-2026-12-22/six-trials.csv). It also shows two earlier, separate task studies. The aggregate tables let readers check the arithmetic. They cannot reproduce individual execution decisions.

## Which score should I use?

- **Recorded** reproduces the original evaluation of the eligible APIs, including its automatic checks.
- **Replayed** replaces only the affected histories after installing missing MDAnalysis dependencies. Study 1 replayed 85 histories. The next repair received the new feedback if the failure changed. Twenty-five gained credit and 20 lost it. In Study 2, replaying 17 pairs added two passes to each document.
- **Screened** also withholds 78 disputed Study 1 credits and nine per document in Study 2. The denominator stays fixed. A withheld credit cannot create another repair after the fact. Review covered flagged cases, so acceptance still differs from independently tested task correctness.

The 85 Study 1 histories affected by dependencies and the 85 edited Study 2 README entries count different things.

## Study 1 · Which resources help?

[conditions.csv](conditions.csv) has one row per view, library and condition. O means Original, R enables the generated README, A enables aliases and H enables embedded hints. Combine letters to combine resources. An absent R keeps Original. RDPro uses Scala and SedonaDB uses SQL over the Rust engine.

`accepted = initial + new_R1 + new_R2`. Gains count APIs accepted only in the selected condition. Losses count APIs accepted only in Original under the same view. A zero in both fields for Original means it is the baseline. The `held` column counts additional review holds. The same API is measured in each condition, so 21,688 trials do not represent 21,688 distinct APIs.

[outcomes.csv](outcomes.csv) counts unique APIs without any screened pass and the subset that failed all 24 attempts. It also reports repair requests in the four hint conditions. Delivery requires the full guidance in the execution log and the following request. Checking only a fixed exception prefix missed cases with variable text. The updated review found 23 deliveries. The earlier export counted 22. The corrected worker removed one request, leaving 10,901.

[requests.csv](requests.csv) counts requests and tokens retained in the Study 1 comparison, including all unsuccessful attempts. Of 43,501 original requests, 103 repairs became obsolete and 96 new ones were needed. The corrected histories therefore retain 43,494 requests. Actual recorded work includes all 43,597. A replay reuses the earlier program and counts its original generation once. Grouping the four conditions with R against the other four compares document settings. The totals exclude development, extra follow-ups and unrelated experiments. They are not a billing statement.

## Study 2 · What changed after revising documentation?

[revision.csv](revision.csv) pairs fresh first attempts on all 2,711 eligible APIs. The development process selected persistent failures and validated edits separately. D1 denotes generated documentation and D2 the frozen revision. No audience program received a repair in this comparison. The API set matches Study 1, but Study 2 used new attempts.

`D2 − D1 = gains − losses`. Add edited and unchanged groups for each library. Zero edited APIs means no revision was available to evaluate. Changes among unchanged entries measure variability. The 85 revised entries were selected after development failures, so their gain cannot be extrapolated to all APIs. None of the 78 separate fixed tasks retrieved a revised entry.

## What the checks can establish

Review of the 63 accepted programs on edited entries found 38 specific checks, 21 limited checks, two inconclusive cleanup tests and two incompatible inputs. A changed value alone does not prove a numerical transformation is correct. Exclude the MDAnalysis coordinate transform and tslearn Jacobian examples from reuse until their inputs have been verified. No generated examples are included here. Removing both targets from both document conditions leaves the same net gain of 39.

An additional 45 development passes may have stopped revision early. They lie outside the edited group. We have no evidence for how many new entries would pass under a stricter development rule. Excluding all 122 targets flagged by a broad scan for input or runtime concerns, including resolved ones, leaves a net gain of 38 across 2,589 matched APIs. This is a sensitivity check, separate from the full results.

## Rebuild offline

Run `python3 scripts/public_dashboard.py --output .local/results.html` from the repository root. The historical `native_metrics.py` command reports the earlier resource comparison. Study 2 and the screening decisions are in this release only.
