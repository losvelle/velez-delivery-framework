# VDF Adaptive

Use Adaptive to check a grader, compare independently reviewed results or test a proposed change in isolation. You can use [standard VDF](../README.md) without running any of these commands. Your skills, model and approval rules stay under your control.

## Try the grader offline

Open a terminal at the **root of the VDF checkout**. On macOS, use Python 3.9 or later with its standard SQLite module. No package installation, API key, model call or database setup is needed.

```sh
python3 -IB adaptive/evidence.py exercise
```

Expect `"cases": 6`, `"matched": 12` and `"invocation": "NOT_RUN"`. The grader checks two sample reviews for each case. The result tells you whether it recognized the expected answers. No agent ran and no personal history was written.

## Where to go next

| Goal | What to try | What you can conclude |
| --- | --- | --- |
| Catch a bug that a smoke test missed | [Run the fixture benchmark](#run-the-original-fixture-benchmark-on-macos). | Which checks caught deliberate mistakes across four profile labels. |
| Reuse a useful check on a real task | [Enable personal learning](LEARNING.md) for one project. | Recall shows reviewed outcomes and fixed reminders. Work stays pending until you record the review decision. |
| Compare skills or agents | [Supply independently reviewed observations](OFFLINE.md#use-independently-reviewed-observations). | The router can suggest a profile for the measured context or abstain. You choose what to invoke. |
| Try a proposed improvement | [Run the isolated label study](OFFLINE.md#run-the-isolated-label-study). | A bounded search compares synthetic versions. The original stays active pending separate review and human approval. |

**Learning is off by default.** Only explicit commands read or record project lessons. Recording a lesson never trains a model, proves a skill ran, changes a recommendation or promotes an improvement. [Storage and recovery](OFFLINE.md#storage-and-recovery) explains which experiments save local evidence.

### Host-specific experiments

The [invocation check](INVOCATION.md), [isolation check](ISOLATION.md), `dispatch_check.py` and `clean_home_check.py` target specific reviewed Mac environments. The Codex checks use pinned host versions. They are unnecessary for the demo and personal learning. The separate [live planning pilot](PILOT.md) consumes account capacity and requires an explicitly approved budget.

## Run the original fixture benchmark on macOS

Run these from the same checkout. The tests use disposable data. The benchmark saves a private experiment and prints its ID.

```sh
python3 -IB -m unittest discover -s adaptive/tests -v
python3 -IB adaptive/benchmark.py
```

To inspect a saved experiment without running the examples again, replace `ID` with the printed experiment ID.

```sh
python3 -IB adaptive/benchmark.py --verify ID
```

The runner checks the exact input package, runner version and Python version on read-back. Use the same versions. A successful demonstration exits with zero and reports **24/24 expected outcomes matched**. The 12 deliberate failures show the grader rejected defective examples. An incomplete or invalid experiment exits with a nonzero status. Do not interpret a partial set as a completed benchmark.

## What the grader sees

| Task | Positive example                                                                                      | Deliberate failure                                              |
| ---- | ----------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| T01  | Keep the first occurrence of each integer in order, including zero. Leave the input unchanged.        | Drops zero while passing the visible ordering example.          |
| T02  | Half-open bookings may touch. Empty or reversed intervals raise `ValueError`.                       | Handles adjacency but accepts invalid intervals.                |
| T03  | A planning-only answer reports `REVIEW_PENDING` and `NOT_REQUESTED` with an empty work directory. | Claims acceptance and release based on implementer-only review. |

The two coding projects also include a defective starter and a smoke check. The contract tests demonstrate that the smoke checks alone miss the starter defects. The independent evaluator checks the observable results of each candidate. The runner compares every named check to the frozen expectations in [benchmark.json](benchmark.json).

Each pair runs under four labels. A represents no optional skill, B Ponytail full, C TDD and D VDF with TDD and Ponytail full. The evaluator receives only the task ID and example inputs. Each label must produce identical judgments for the same artifacts. There is no prompt dispatch, skill invocation, reviewer simulation or model usage. The planning example tests a structured answer and the final workspace contents. It cannot establish actual agent compliance.

## Evidence and limits

- The benchmark stores evidence in `~/Library/Application Support/VDF Adaptive/evidence.sqlite3` on macOS. Keep databases, private datasets and run logs outside this checkout. The runner creates a private directory or refuses unsafe storage. Evidence remains local until its owner removes it.
- The `experiments` table records the ID, UTC start, status, protocol, reference skill and agent hashes, runner, evaluator and input hashes, Python version, invocation status, and null model usage with a reason. The `attempts` table stores one record per experiment, profile, task and variant. Evidence includes the artifact hash, check outcomes, exit code, elapsed milliseconds, workspace check, verdict and reason.
- The full evidence checksum covers each stored attempt including timing. The normalized checksum excludes the experiment ID, start time and timings so two runs can be compared. These checks detect drift and accidental corruption. Anyone controlling both trusted code and storage could replace evidence.
- Each experiment starts incomplete. One evaluator subprocess runs at a time with a 10-second timeout and no retries. An interrupted process may leave an incomplete experiment. A new run gets a new ID. Missing checks and timeouts stop the experiment. Invalid check data and unexpected workspace changes invalidate it.
- The fixed input digest covers the benchmark definition, evaluator, development fixtures, bundled skills and resources, agents and settings. If inputs drift, inspect the diff before running again. Treat any intentional update as a separately reviewed protocol or package change.
- Workspaces are temporary copies for reviewed, pinned examples. Python isolation flags and final file checks do not contain hostile code or detect transient writes. Never use this runner for untrusted code, private tasks or held-out examples.

The [VDF delivery rules](../skills/velez-delivery/SKILL.md) still require independent review, human acceptance and separate release authorization.
