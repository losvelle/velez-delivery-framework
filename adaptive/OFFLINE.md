# VDF Adaptive operating guide

Start in the VDF checkout with standard Python 3.9 or later and SQLite. Use a trusted checkout and private local account. These commands run in the foreground. They do not call a model, load credentials, install skills or change the model selected in your tool.

| Question | Command |
| --- | --- |
| Does the grader catch missed and invented findings? | `python3 -IB adaptive/evidence.py exercise` |
| Which versions and requests does it recognize? | `python3 -IB adaptive/evidence.py registry` |
| What are the 24 fixed review prompts? | `python3 -IB adaptive/evidence.py prompts` |
| What does an independently reviewed T03 receipt support? | `python3 -IB adaptive/evidence.py pilot ID CHECKSUM` |
| Can an isolated candidate improve on its parent? | [Run the isolated label study](#run-the-isolated-label-study). |
| Does the saved study still reproduce? | `python3 -IB adaptive/lab.py verify STUDY_ID` |

The [original benchmark](README.md) covers 24 known outcomes. The [invocation probe](INVOCATION.md) and [planning pilot](PILOT.md) have their own host and permission requirements. Running the offline tools does not authorize a new experiment.

## Interpret the evidence

- The exercise calibrates a code-review grader on six development artifacts. It checks structured answers for format, decision, missed defects and invented defects. Tests run the six pinned fixtures through the original evaluator to verify the key. The grader never runs submitted code.
- Profiles are A without optional skills, B with Ponytail full, C with TDD and D with VDF, TDD and Ponytail full. D is one bundle. Its outcome cannot isolate an individual skill's contribution. Agent measurements are conditional on the profile and the same versioned context.
- The pilot reader regrades a saved planning receipt. Use its independently reviewed ID and checksum. It always abstains from recommending a capability because it has one observation per profile. The pilot and local host probes are specific to Codex. No other provider integration has been qualified.
- The separate label study uses a deterministic interpreter. Its results cannot be submitted directly to the router. Improvements there say nothing about real engineering competence.

## Use independently reviewed observations

This optional path is for an operator with **existing, independently inspected** records. There is no new collector or live command here. Keep raw events, answers and receipts outside all repositories. Use only synthetic review tasks. The generator must never certify its own traces.

1. Have an independent reviewer compare each original host record with the exact prompt, versioned source, turn identity, full loaded instructions, agent identity, settings, response and usage. A catalog entry, skill request or model assertion is insufficient. Mark a missing witness with JSON `null`. For A, require an observed complete control window. Treat any ambiguous or contradictory record as ineligible.
2. Have the reviewer check a normalized JSON batch and provide the SHA-256 of its exact bytes through a separate trusted channel. Do not compute a new reference to get past a failed check. A digest detects changes after review. It cannot identify the operator or prove that an event happened. The local program checks the witness fields and regrades each response independently.
3. Supply that reference as `DIGEST`. The batch is limited to 128 KiB. It must contain the six cases times four profiles exactly once, each from a distinct turn. The operator attests that the comparison used one host, model, agent, task version and settings throughout. Keep the parentheses on the first command to create private folders without changing your shell settings.

```sh
(umask 077 && python3 -IB adaptive/evidence.py record DIGEST < /private/location/reviewed-batch.json)
python3 -IB adaptive/evidence.py measure DIGEST
python3 -IB adaptive/evidence.py change EARLIER_DIGEST LATER_DIGEST
python3 -IB adaptive/evidence.py route DIGEST SCOPE
```

### Batch format

The top level has exactly `context` and `rows`. No unrecognized fields or duplicate JSON keys are allowed. Use lowercase hexadecimal SHA-256 digests. For request and context hashes, use the UTF-8 bytes of the compact, key-sorted JSON representation produced by `benchmark.encode`. The whole batch digest covers the original file bytes, including any final newline.

| Field | Meaning |
| --- | --- |
| `context.task` | Exact `task` fingerprint from the registry, including the grader, requests and frozen package |
| `context.host` | Fingerprint of the exact host build |
| `context.settings` | Fingerprint of the reviewed configuration including provider, effort, tier, tool limits, sampling settings and base instructions. Exclude secrets. |
| `context.model` | Actual model identifier, up to 120 characters. Use a stable name with no whitespace. |
| `context.agent` | Registry agent path or `host` for the unmodified host agent |
| `rows[].case`, `profile` | R01 through R06 and A through D |
| `rows[].turn` | Fingerprint of the source session and turn together |
| `rows[].tokens` | Nonnegative integer total, including context, or `null` |
| `rows[].answer` | Actual parsed response with `decision` and `findings`. Use `null` for an observed malformed response. Never invent a response for a missing turn. |
| `rows[].witness` | `null` or an object containing exactly `turn`, `request` and `loaded` |

A witness repeats the same turn fingerprint. Its `request` must match the registry entry for the case and profile. Its `loaded` maps the observed package paths to their verified version hashes. Include the named agent path and hash when applicable. The host control has an empty map. A reviewed version identifies the package, including resources. Hashes of requested names alone cannot establish inclusion.

### Read a measurement or recommendation

`n` counts witnessed cases. `unknown` counts exclusions. A pass requires all four checks. Token totals cover witnessed rows and become null if a necessary count is missing. The 95% Wilson interval is descriptive. The examples are related and small. Treat it as a warning about limited support. No billing cost or causal attribution follows from these counts.

The change report takes two batches in reviewer-supplied chronological order. It rejects overlapping turns and context drift. It reports paired gains, losses and the later minus earlier token count for cases witnessed in both batches. It never pools different versions. Missing required usage makes the token difference null.

For routing, calculate `SCOPE` from the **intended** context using the context hash rule above. Confirm it matches the measured scope. Copying the old scope without checking the current context defeats this safeguard. All 24 witnesses must be present. A unique leader must beat A by at least two complete cases and lose no previously passing check against A. This conservative policy is a development heuristic, not a statistical conclusion.

- Optionally append `--max-tokens N` to require that the leader's observed six-case total fits N. This is a historical filter. It cannot cap future usage.
- `--manual A` through `--manual D` bypass the recommendation and report the operator's selection. No command invokes the selection.
- A tie, missing witness, regression, insufficient gain, context mismatch or unmet budget yields `ABSTAIN`. Missing or corrupt records exit nonzero with no verified result. In either case keep manual selection.

## Run the isolated label study

Use the complete first command in a macOS shell. The parentheses limit `umask 077` to this process so new folders are private even if this is your first Adaptive command. Replace `STUDY_ID` with the returned `id` for the second command.

```sh
(umask 077 && python3 -IB adaptive/lab.py run)
python3 -IB adaptive/lab.py verify STUDY_ID
```

The lab trims whitespace, removes empty labels, folds case and preserves first occurrences. The public development cases identify specific mistakes. The generator receives the parent specification and failing development categories only. The evaluator receives inputs and outputs, without the proposal or profile. The immutable interpreter accepts four named operations, two supported instructions and three normalization opcodes. It has no Python evaluation, shell, plugin or arbitrary file input.

| Round | Maximum new versions | Editable surface |
| --- | ---: | --- |
| Reflection | 1 | The same instruction in the prompt and synthetic skill |
| Workflow | 3 | Reorder the four operations, giving four orders including the parent |
| Code | 2 | Replace a one-operation normalization program in `normalize.expr` |

Each variant gets a disposable directory. The search keeps earlier passes and requires a strict development gain. It freezes the finalist before five validation cases and eight privately generated cases from a reserved Unicode ligature family. A failed validation blocks the final check. Both checks require the finalist to pass every case and improve on both its immediate parent and the original root. Failed studies have no decision path. The eight mixtures test one boundary. They are not a general-purpose hidden benchmark.

The result includes the seven-version history for the current program, development signals, aggregate scores, parent links, version hashes, rollback witness and exact proposed and active files. These files are data in the report. No personal skill is copied or invoked. The trusted modules run in one process. This is appropriate only for the finite language and trusted source tree. Never load third-party code into this interpreter.

## Independent review, approval and rollback

The initial state is `REVIEW_PENDING` with the original root active. Review the exact study ID, build, source changes, proposed files, regression evidence and restoration result in a fresh context. A delivery review of the toolkit grants no authority to select a candidate.

Only a separately authorized person may run `python3 -IB adaptive/lab.py decide STUDY_ID ACTOR` in an interactive terminal. Use a stable lowercase actor identifier. Check the displayed report and type the exact action, full study ID and full target version separated by single spaces.

| Decision | Authorized actor | Target and effect |
| --- | --- | --- |
| `VERIFIED` | Independent reviewer | Candidate. Leaves the original active and requests human acceptance. |
| `REJECT` | Authorized reviewer or owner | Candidate. Ends this proposal without changing the original. |
| `APPROVE` | Human owner distinct from reviewer | Candidate. Changes only this private study's selection. |
| `ROLLBACK` | Same approving owner | Original root hash from `restored`. Returns the exact previously active bytes and ends this proposal. |

The immediate experimental parent was never active. Rollback restores the root. Verify the returned action history and active file bytes in a new process. Selection is separate from publication, installation and release. Local actor names, terminal checks and checksums are not authentication. Enforce identity, authority and separation of people outside the tool. Anyone who controls both the local evidence and code can replace them.

## Storage and recovery

- The original SQLite database stays in `~/Library/Application Support/VDF Adaptive/`. New reviewed batches and private studies use separate `cohorts/evidence.sqlite3` and `label-lab/evidence.sqlite3` under that directory. Keep these private and outside version control. No automatic uploads or cleanup of prior evidence.
- Repeating `run` on the same build replays its study and checks the recorded history. It does not issue another approval or draw a fresh split. After an interruption with an incomplete study, inspect the failure and use `python3 -IB adaptive/lab.py resume` on the same build. Resume reuses the stored split. Never tune a proposal on held-out results.
- Changed code, inconsistent receipts or broken history require investigation. Preserve the evidence. Restore the exact reviewed source and a known-good backup in a separate private location before replay. A new build has its own study. Never reset a failed comparison by overwriting its reference.
- If learning or the benchmark reports that storage must be private, stop and preserve the existing files. An earlier study started without the private creation setting can leave the parent folder too widely accessible. Check ownership and permissions through your normal local support process. The commands above only affect new files and directories.
- To stop using the toolkit, stop issuing the optional commands. For personal history use the [learning controls](LEARNING.md#sharing-and-controls). To retest offline use `python3 -IB -m unittest discover -s adaptive/tests -v`.

## Design sources

| Source | Method used here |
| --- | --- |
| [Evolving transition-state search](https://doi.org/10.1038/s41524-026-02301-9) | Use unresolved cases to direct changes and compare single candidates on fixed tasks. |
| [GEPA](https://github.com/gepa-ai/gepa) | Turn a specific development failure into a proposed instruction edit. |
| [AFlow](https://github.com/FoundationAgents/AFlow) | Vary workflow order within a small budget and retain the parent. |
| [SkillOrchestra](https://github.com/jiayuww/SkillOrchestra) | Condition advice on observed task, capability, resource use and host context. |
| [Evaluating skills](https://developers.openai.com/blog/eval-skills) | Separate invocation evidence from final artifacts and deterministic outcome checks. |

These are engineering adaptations. The toolkit uses no research framework dependency and assumes no transfer of reported performance.
