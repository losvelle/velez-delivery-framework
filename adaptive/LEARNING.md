# Personal learning

VDF can remind you which checks helped on earlier tasks. Learning is **off by default**. It runs locally on request and works with your chosen assistant. VDF manages storage for you. No account, extra package, service or project file is needed.

## Start once per project

In a macOS terminal with Python 3.9 or later, open the project you want to use. Set `VDF` to the absolute path of the script in your trusted VDF checkout. Keep that checkout intact. This variable lasts for the current shell.

```sh
VDF="/path/to/velez-delivery-framework/adaptive/learn.py"
python3 -IB "$VDF" status
```

For a new project expect **Learning is off.** Checking status creates no learning history. VDF uses the nearest Git root, including worktrees. Outside Git it uses the chosen directory exactly. For a different target, put `--project /path/to/project` before the command.

If status already says learning is on, check the mode before changing it. Otherwise choose **one** mode before enabling the project.

| Command | What you get |
| --- | --- |
| `enable` | Only this project's history appears in recall. |
| `enable --personal` | Also allow one approved general reminder from another project under this account. |
| `enable --isolated` | Keep this project in separate private storage with no sharing. Requires local POSIX directory locking. |

For project-only recall, run the following. If you need separate storage, substitute `enable --isolated` **on the first command**. An existing project in the shared database cannot switch to isolated storage while retaining its history.

```sh
python3 -IB "$VDF" enable
python3 -IB "$VDF" status
```

Expect **Learning is on** and the chosen mode. An isolated project stays isolated until you forget its history. Running plain `enable` again stops incoming personal reminders in a shared store. It does not revoke individual reminders already shared from this project.

## Let your assistant handle the routine steps

Give your assistant the absolute path to this guide and the instructions below. Repeat this in a new session as needed. Enabling storage does not install a hook or monitor chats.

> Use the trusted learn.py beside this guide in the approved project directory. Run it with python3 -IB. Check status first. If learning is off or unavailable, carry on with ordinary VDF. Do not enable it yourself.
>
> Before each task, call recall with the closest category. Use only relevant reminders. Project instructions, manual skill choice, tests and approval gates still apply.
>
> At handoff, call record once with the category and a stable, nonsecret work ID. Reuse that ID on retry. Include only known counts, reported skill names and one applicable lesson tag. Omit unknowns. Tell me the ID so I can review it. Never supply task text, logs, credentials or private paths. Leave review, sharing and deletion to me.

A host needs permission to run local commands. A developer can also do the same work by hand.

## Example of one task

For a bug fix, look up earlier reminders. At handoff, use the actual work ID and measured results. The values below illustrate the command format.

```sh
python3 -IB "$VDF" recall fix
python3 -IB "$VDF" record fix FIX-17 --passed 8 --failed 0 --lesson boundary
python3 -IB "$VDF" show FIX-17
```

The new entry is **pending**. After the required independent review and human decision, record the actual outcome in your terminal. Then check the next reminder.

```sh
python3 -IB "$VDF" review FIX-17 accepted
python3 -IB "$VDF" recall fix
```

The reminder for `boundary` is “Test empty values, zero and both sides of each boundary.” This is a fixed checklist item. No model generates new instructions. Recall covers up to 100 recent reviewed outcomes in that category, showing counts and up to two common local reminders. Unreviewed records stay out.

- Categories are `fix`, `feature`, `refactor`, `review`, `test`, `docs`, `planning` and `performance`. Run `python3 -IB "$VDF" record --help` to see lesson tags and optional fields.
- Leave out unavailable measurements. Give both test counts together. You may include `--tokens`, `--elapsed-ms`, `--fixes`, a public short `--model` label and repeated `--skill` names. Use a simple model alias without slashes or spaces. A skill label identifies a packaged reference only. Invocation remains UNKNOWN.
- Repeating the same entry has no effect. A conflicting entry is refused. Use a new ID for a distinct attempt. Use `review FIX-17 rework` when changes are required, or `review FIX-17 regression` if a defect surfaces later. These update the reported outcome. An entry reporting failed checks cannot be marked accepted.
- A review here only records an existing decision. It cannot verify a host trace, approve a delivery, invoke a skill, change routing or promote a candidate. Use the [evidence workflow](OFFLINE.md) for independently checked comparisons.

## Sharing and controls

Only add `--share` to a review if you approve that fixed reminder for personal reuse in this category. For example, `review FIX-17 accepted --share` makes the boundary reminder eligible in other projects that opted into personal recall. No source identity, task details, measurements or model labels appear in the shared reminder. Repeating the review without `--share` revokes it. Identity and permission remain the operator's responsibility.

| Command | Effect |
| --- | --- |
| `status` | Shows the mode and counts for this project. |
| `disable` | Pauses recording and recall, retains local history and revokes outgoing sharing. |
| `forget --confirm` | Removes this project's records and consent, even when paused. Requires your terminal. Other projects are unaffected. |

To pause the current project, run `python3 -IB "$VDF" disable`. Check with `python3 -IB "$VDF" status`. To delete the project's history instead, use `python3 -IB "$VDF" forget --confirm`. Both leave learning off until you explicitly enable it again.

## Where the data lives

On macOS the tool manages `~/Library/Application Support/VDF Adaptive/learning.sqlite3` automatically. Isolated projects use their own file in that directory. Nothing runs in the background. The shared file stores per-project preferences, timestamps, structured counts and labels. It keeps hashed identifiers instead of project paths and work IDs. A rename, replacement checkout or change in filesystem identity can require fresh opt-in. Forget before moving a checkout if you want to remove its history.

Protect the local account and its backups. Hashing does not encrypt the data. A person with file access could inspect or change it. Forgetting removes records logically and does not erase backups. Do not supply secrets even in commands, which may remain in terminal history.

If setup is busy, retry once. For other failures, continue with normal VDF and preserve the existing files. Use the matching toolkit version and a private user directory outside project checkouts. The tool refuses incompatible storage instead of resetting it.
