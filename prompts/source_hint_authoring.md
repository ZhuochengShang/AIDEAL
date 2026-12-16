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
Write `action` as the exact sentence a caller should see after this error.
Tell the caller which input, type, or call to change. The installer constructs
the source edit. An edit instruction such as `append` or a patch protocol name
gives the caller no guidance.

Write `corrected_program` in the language of `failed_program_excerpt`.
Provide a complete replacement for that caller snippet, using its execution
environment, target operation, public inputs, and output convention. Exercise
the corrected use and check an observable result. Library source and exception
statements are diagnostic evidence. They do not belong in the replacement
program. For a Python caller that executes SQL, return executable Python using
the supplied connection, including the SQL call and result check. When the
evidence cannot support a runnable correction, return `unsupported`.

Return JSON only. The top-level object must contain `schema_version` equal to 1
and `proposals`. Return one proposal for every supplied case. A supported
proposal has exactly these fields: `case_id`, `decision` (`propose`),
`requirement_id`, `violated_requirement`, `action`, `source_quote`, and
`corrected_program`. An unsupported proposal has exactly `case_id`, `decision`
(`unsupported`), and `reason`.
