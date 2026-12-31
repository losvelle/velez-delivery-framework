# M3 · Offline T01 isolation check

This optional check exercises two **trusted, pinned** implementations of stable deduplication. It measures specific macOS restrictions while the original grader runs separately. It accepts no code, file paths, prompts or model output from the command line.

## Run and verify

From the framework checkout on the reviewed Apple silicon Mac, run the following commands. Replace `ID` with the receipt ID from the first command.

```sh
python3 -IB adaptive/isolation.py
python3 -IB adaptive/isolation.py --verify ID
python3 -IB -m unittest discover -s adaptive/tests -v
```

The first command runs eight foreground calls. Each implementation gets four inputs for smoke, ordering, empty input and zero. The grader also checks input preservation. Expect all five checks to pass for the correct solution. The partial solution must fail only on zero. The second command regrades private observations without launching a worker. The unit tests use simulated evidence for the isolation controls.

## Evidence

The parent validates the [frozen inputs](benchmark.json) and runs the original T01 checks. For each list it creates a fresh private directory, stages only the chosen solution in the workspace and places a synthetic protected file beside that workspace. The child checks for permission errors before it runs the fixture.

| Operation | Required result |
| --- | --- |
| Read the staged solution | Exact expected SHA-256 |
| Read the protected file or open it for writing | Both denied |
| Open the solution for writing or create another file | Both denied |
| Bind a loopback socket or fork | Both denied |

Each denial must report `EPERM` or `EACCES`. A missing file, missing report or unchanged directory alone cannot pass. The parent checks final contents and grades returned integer lists. It rejects changes to the input, missing or additional fields, oversized output and inconsistent receipts.

The check uses the pinned macOS sandbox launcher and Command Line Tools Python with isolated startup and disabled site imports. Each call has a five-second observation deadline, a two-second CPU limit in the worker and a 2,048-byte output limit. Failures stop the run. There are no retries or unrestricted fallback. A termination request and bounded wait cannot guarantee immediate OS cleanup.

The `isolation_probes` table in the [private evidence database](README.md) retains the run status, time, runner and input fingerprints, runtime identity, results and observed permission errors for completed runs. Incomplete runs cannot verify. Read-back requires the same runner, inputs and runtime identity. The checksums detect accidental changes. They cannot authenticate an operator who can replace both code and records.

## Limits

The policy denies network operations, file writes and forks, and restricts executable launches. It blocks reads under `/Users`, `/Volumes`, `/private/tmp` and `/private/var/folders` apart from the staged solution. Other system reads and operations may remain available. The probes exercise the listed actions only. The trusted worker shares a process with the fixture and reports its observations. A hostile program could misreport its behavior or exhaust resources. No memory bound or general containment guarantee has been demonstrated.

Do not use this check for arbitrary code, model-generated implementations, private datasets or held-out answers. It provides no evidence of skill activation, agent competence or comparative performance. Follow the [VDF approval rules](../skills/velez-delivery/SKILL.md) for any further work.
