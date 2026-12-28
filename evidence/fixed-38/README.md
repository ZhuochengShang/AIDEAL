# Study 3. Fixed tasks

Run `python3 -B verify_fixed.py` in this folder. The offline verifier checks the file and recomputes the table in the paper. It never calls a model or executes generated code.

Each of the 38 rows in [fixed-tasks.csv](fixed-tasks.csv) pairs the same task across documentation conditions. Keep duplicate rows. We sorted rows by their displayed values and omitted task identifiers, prompts, answers, inputs, programs and logs. The verifier can check arithmetic only.

R0 means the first program passed. R1 and R2 indicate the first successful repair. Failed means no pass through R2. A blank Pilot cell means we did not run that comparison. Cumulative counts include every earlier pass. The Pilot compares three earlier RDPro edits on 20 reused tasks. It is separate from the six-library revision experiment in Study 2.

The 19 microbenchmarks each require a named operation. The 18 guided tasks include eight SQL compositions that explicitly name the required functions and ten Scala tasks. The Thumbnailator discovery task leaves the operation unspecified. The SQL checker verifies results on four inputs per task. The Java checker verifies an invocation in bytecode. The Scala checker records runtime calls. These libraries have different task counts and checks. The total describes this collection only.
