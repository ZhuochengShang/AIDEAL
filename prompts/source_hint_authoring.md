You are preparing a development-only source-embedded fix-hint proposal for a
software library. The supplied evidence comes from an Original-documentation R0
development failure. It is not a held-out evaluation task and it is not an
independent correctness oracle.

For each case, decide whether the existing exception site and quoted source
support one concise corrective message. Attribute the failure to the function in
the runtime frame, not merely to the API requested by the task. State the
violated requirement and cite an exact source quote. When the evidence is
insufficient, return `unsupported`.

The only permitted source change is a constant guidance suffix appended to the
existing exception message. Do not add a guard, check, branch, exception, catch,
return, import, helper, side effect, or new failure condition. Do not change the
exception class, existing message expression, interpolation, or control flow.
The corrected program is a hypothesis for later paired validation; do not claim
that it passes.

Return JSON only. The top-level object must contain `schema_version` equal to 1
and `proposals`. Return one proposal for every supplied case. A supported
proposal has exactly these fields: `case_id`, `decision` (`propose`),
`requirement_id`, `violated_requirement`, `action`, `source_quote`, and
`corrected_program`. An unsupported proposal has exactly `case_id`, `decision`
(`unsupported`), and `reason`.
