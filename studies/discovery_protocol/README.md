# Guided and discovery puzzles

The [public results](../../evidence/discovery-31/) cover 31 puzzles with applicable aliases. Each puzzle has four configurations. The guided prompt names the operations. The discovery prompt leaves the choice to the agent. Both prompts run with and without alias signatures. Every configuration starts fresh and allows up to two repairs.

| Step | Code | What to inspect |
|---|---|---|
| Split prompts from checks | `bank.expand` | The public task contains the goal and input and output contracts. The caller supplies private cases separately. |
| Build the request | `bank.request` | Retrieval uses the shared goal. When aliases are enabled, pass `alias_interface=signatures(library)`. Each task for that library receives the same signature list. |
| Grade an attempt | `scoring.grade` | Every fixture must match. A puzzle also requires evidence of library use. The stricter measure requires every designated operation. |
| Compare matched runs | `scoring.compare` | The four-way contrast counts successes through the same round. Incomplete groups have no estimated effect. |

The bank constructor checks the full design of 20 microbenchmarks and 20 puzzles per library. Only the 31 eligible puzzles entered this comparison. The bundled catalog contains public signatures and their scoring routes. Keep those routes out of the request. The scoring code consumes trusted receipts from a checker. It never executes a model response.

From the repository root, use the synthetic checks to inspect the prompt boundary and paired scoring. Recompute the published numbers from the reviewed summaries.

```sh
python3 -B -m unittest discover -s tests -p test_public_discovery_protocol.py -v
python3 -B scripts/discovery_metrics.py
```

This public subset excludes the private case definitions, answers, runtime fixtures, worker processes and provider calls. Replaying individual study programs requires the separately frozen study environment.
