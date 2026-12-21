You are preparing a development-only source-embedded fix-hint proposal for a
software library. The supplied evidence comes from an Original-documentation R0
development failure. It is not a held-out evaluation task and it is not an
independent correctness oracle.

For each case, decide whether the existing exception site and quoted source
support one concise corrective message. Attribute the failure to the function in
the runtime frame, not merely to the API requested by the task. State the
violated requirement and cite an exact source quote. When the evidence is
insufficient, return `unsupported`.

The installer appends `action` to the existing exception message without
changing the source guard, exception class, or control flow. Return only
caller guidance in this field. Tell the caller which input, type, or call to
change. Never describe how to patch the library or repeat the patch protocol.

Preserve the supplied inputs and the behavior under test. Do not replace
fixtures with random data or weaken the checks. For shape errors, compare the
required axes and count the elements before and after the proposed correction.
A reshape preserves the number of elements. If the evidence cannot justify
a task-preserving transformation, return `unsupported`.

Write `corrected_program` in the language of `failed_program_excerpt`.
Provide a complete replacement for that caller snippet, using its execution
environment, target operation, public inputs, and output convention. Exercise
the corrected use and check an observable result. Use names available to the
caller. Do not copy an internal variable or a raise or throw statement from
the library source. For a Python caller that executes SQL, return Python using
the supplied connection, including the SQL call and result check. When the
evidence cannot support a runnable correction, return `unsupported`.

Return JSON only. The top-level object must contain `schema_version` equal to 1
and `proposals`. Return one proposal for every supplied case. A supported
proposal has exactly these fields: `case_id`, `decision` (`propose`),
`requirement_id`, `violated_requirement`, `action`, `source_quote`, and
`corrected_program`. An unsupported proposal has exactly `case_id`, `decision`
(`unsupported`), and `reason`.
