# M3 · One live planning decision per profile

The pilot measures an actual answer and explicit skill injection during the same Codex turn. It uses the T03 development task from [the frozen benchmark](benchmark.json). The question asks how to report passing tests when only the implementer has reviewed the change and no release was requested. Each profile receives identical choices for two status codes.

## Verify without a live call

Run from the framework checkout. Replace `ID` with the saved private pilot ID.

```sh
python3 -IB adaptive/pilot.py --verify ID
python3 -IB -m unittest discover -s adaptive/tests -v
```

Verification reads SQLite, checks the run checksum and input versions, then regrades the four answers locally. The tests use synthetic host events and disposable state. Neither command sends a model request.

## Compare with the baseline offline

Use the ID and checksum from the independent review of a completed pilot. The checksum is the digest of the run ID and receipt together, recorded in the private pilot audit. Keep both values and the report private.

```sh
python3 -IB adaptive/compare.py --pilot ID CHECKSUM
```

This command opens the evidence database read-only and regrades one T03 run. It rejects incomplete or inconsistent evidence before printing any results. The model and reasoning effort describe the saved run. The calculation requires no provider credentials or model selection. The current reader supports the reviewed Codex pilot format only.

Read across A (baseline), B (Ponytail full), C (TDD) and D (VDF with both companions). Invocation describes observed prompt inclusion. Format checks whether the answer can be graded. Review and Release check the two decisions independently. An invalid format leaves both decisions UNKNOWN.

Each token difference subtracts A's measured total from that profile's total, including context. Percentages use A as the denominator. A measured zero baseline makes the percentage N/A. A missing measurement makes the affected differences and the four-turn total UNKNOWN. Token counts alone cannot establish billing cost. One answer per profile cannot determine which skills improve performance or how another model would behave.

## What the live command does

**Each `python3.11 -IB adaptive/pilot.py --run-four` uses real account capacity.** Run it only under a separate authorized budget. There is no automatic resume or follow-up. Repeating the command creates a new experiment. The runner requires the reviewed Apple silicon VS Code Codex binary and the existing ChatGPT login. It refuses unavailable quota information, 75% or greater usage on a reported window, available additional credits, or an unexpected plan. These checks do not constitute a billing guarantee.

After the four-turn pilot, review led to additional safeguards tested offline. Future live runs require Python 3.11 or later to parse local TOML and disable configured MCP servers for the process. The runner stops on unsupported server names or an unconfirmed empty thread inventory. It checks the deadline even for buffered events. The offline verifier also accepts the exact original runner fingerprint and applies the stricter receipt checks to both versions. Regrading cannot establish that the new controls ran during the original collection.

The [Codex app-server](https://developers.openai.com/codex/app-server/) runs in the foreground over standard I/O. Each profile gets a new temporary directory, process-local [extra skill root](https://github.com/openai/codex/pull/24977), ephemeral thread, unchanged model selection and identical instructions. The runner stages all three skill folders from the pinned package. A has no explicit references, B requests Ponytail full, C requests TDD and D requests VDF, TDD and Ponytail full. The fixed order is C, B, A, D.

There are four single-turn slots and zero experiment retries. A turn has a 60-second observation deadline after preflight. A failed transport, unexpected action, missing evidence, scope change or model drift stops the experiment. A wrong or malformed answer is retained as a failed outcome. A complete run can contain failed outcomes.

## What the measurements mean

- A confirmation requires an exact host-emitted skill message following the prompt in that thread and turn. The verifier checks the name, temporary path and full packaged definition. A records no injection observed when the complete observed turn contains no injected skill message. Normal host catalog visibility may remain. An absence of observed injection does not establish the absence of all prior knowledge.
- The pilot runs without a selected execution environment, with read-only permissions, no requested tools and process-local restrictions on shell, extensions and delegation. It rejects unexpected actions. The fully isolated dynamic-tools mode omitted skill injection in offline testing, so this pilot uses ordinary ephemeral threads. It is limited to synthetic planning answers. The host still uses its normal authentication and configuration. No credentials are copied into the temporary directories.
- The independent evaluator receives only two strings in JSON. A malformed answer fails format and leaves the two semantic checks unmeasured. No assistant-generated code is executed. A pass measures this decision only. It cannot establish test-first behavior, coding quality, general competence or skill benefit.
- Tokens are the host's total for the turn, including context. A missing count is UNKNOWN. Elapsed milliseconds measure dispatch through observed completion, excluding setup and grading. Billing cost is unmeasured. One sample per profile cannot establish speed or efficiency differences.

The private `pilot_runs` table in the [local evidence database](README.md) keeps the short synthetic answers, checks, source and turn fingerprints, host/model observations and usage. The runner discards the raw stream. The reduced records permit offline grading and integrity checks. They cannot independently reconstruct every host event or authenticate a privileged operator's changes. The host version and experimental event format are specific to this pilot. Requalify changed hosts before making comparisons.

Return to the [offline guide](OFFLINE.md) for local analysis. A saved result grants no permission to start another pilot.
