# Running the study on a worker

A workstation suffices for the offline demo. Use a persistent worker for a long study. Prepare the environment, fixtures, checker and paths on that worker. A successful local run cannot verify the worker's dependencies.

1. Clone the pinned revision. Follow [the experiment guide](../EXPERIMENT_GUIDE.md) and run the scripted controls first.
2. Put trusted inputs on the worker. Verify the pinned library and tool versions, file paths and model settings. Keep secrets out of the repository.
3. Prepare one output directory per study. Compare the selected targets, documents and task checks with the reviewed plan. Run one unit and inspect the evidence before scheduling a larger run.
4. Follow [the general runner](REPRODUCE.md#4-use-the-general-runner) to resume from that directory. Run only one writer per output directory. Use the cluster scheduler and keep its output separate from the study.
5. Export the reviewed summaries. Do not publish raw execution logs, prompts containing local data, private answers or credentials.

## One script to print or debug R0, R1 and R2

Use the [local demo](../EXPERIMENT_GUIDE.md) first. It pauses after one trial and leaves each prompt, answer and diagnostic on disk. To step through the loop, set a breakpoint at `run_unit` in [evaluation_runner.py](../workflow/evaluation_runner.py).
