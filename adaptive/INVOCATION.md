# M2 · Verify explicit Codex skill injection

This optional check answers one question. Did the local Codex CLI insert the exact packaged instructions for a manually named skill into a new turn?

## Run and read back

Use the VDF source root on the reviewed Mac. The first command launches four offline Codex processes in sequence. The second reads the private receipt for a completed check. Replace `ID` with the printed receipt ID.

```sh
python3 -IB adaptive/invocation.py
python3 -IB adaptive/invocation.py --verify ID
```

Run the automated tests with `python3 -IB -m unittest discover -s adaptive/tests -v`. Those tests use synthetic host records. They do not launch Codex.

| Profile | Explicit references in a synthetic prompt | Required host evidence |
| --- | --- | --- |
| A | None | No skill injection observed before the stop. Full-turn status remains UNKNOWN. |
| B | `$ponytail full` | The packaged Ponytail definition |
| C | `$tdd` | The packaged TDD definition |
| D | `$velez-delivery $tdd $ponytail full` | All three packaged definitions, once each |

The receipt records observed order separately. A match proves injection. It cannot show whether a model followed the instructions, applied a mode, or executed tasks in that order. No agent performance, cost or timing comparison is made.

## Evidence boundary

The probe targets the pinned Apple silicon npm binary for Codex CLI 0.133.0. It checks the M1 package digest and makes fresh copies of the three skill directories under a temporary personal Codex home for every case. It never points the host at the checkout or the user's existing sessions.

The foreground process uses a clean environment, an empty workspace, read-only Codex policy and a macOS sandbox that denies network access, denies reads of the normal home and confines writes to scratch storage and the null device. It stops at the first reconnect event with a 12-second observation limit. The transport failure is expected. No model completion is requested from a reachable service. There is no fallback to an unsandboxed run.

The verifier checks the host thread ID, single turn, workspace, CLI version, exact synthetic request and subsequent separate user messages. Each injection must contain the expected name, absolute path to that temporary copy and byte-identical skill text. See [explicit skill invocation](https://developers.openai.com/codex/skills) and [the host version's upstream test](https://github.com/openai/codex/blob/rust-v0.133.0/codex-rs/core/tests/suite/skills.rs#L76-L125). The local session format is version-specific.

An unexpected activation, missing instruction, changed source or unavailable observation stops verification with a nonzero exit. Treat the probe as inconclusive. Inspect version and environment changes before approving another host. Never bypass the sandbox or update the pinned hash just to get a pass.

Only the reduced receipt persists, in the `invocation_probes` table of the [private evidence database](README.md). It contains version and source digests, request and turn fingerprints, expected profiles, observed definition hashes and order. Temporary logs are removed on normal cleanup. Abrupt process termination may leave scratch files. Read-back checks the receipt digest and current source pins. Keep the original receipt ID independently if integrity matters. A digest does not establish the trustworthiness of the machine or the operator.

This test makes no claims about the normal personal installation, Copilot, implicit routing, tools, model execution or broader host compatibility.
