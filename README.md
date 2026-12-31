# Velez Delivery Framework (VDF)

Human-directed AI delivery, from idea to production. Introduced and adapted by Carlos Velez.

VDF helps you turn a request into small, testable changes. You choose the scope, an independent reviewer checks the work, and you decide whether to accept it. Release always requires separate authorization.

## Choose a starting point

| I want to… | Start here | What I need |
| --- | --- | --- |
| Plan, build or review a change with my assistant | [Download VDF](#download-or-clone), [install the skills](#paste-in-copilot-install-prompt), then [try a prompt](#start-using-it). | A supported assistant. The personal Copilot setup needs no Python or database. |
| Test how VDF grades work | Try the [VDF Adaptive offline demo](adaptive/README.md) from the same checkout. | Python 3.9+ with SQLite on macOS. The demo needs no model, API key or skill installation. |
| Remember useful checks from my own tasks | Read [Personal learning](adaptive/LEARNING.md) before enabling a project. | The optional Adaptive toolkit. It manages local storage for you. |

**Personal learning is off by default.** Installing the skills or running the demo leaves that choice alone. The installer copies only skills, optional agents and role settings. It never starts Adaptive or adds a background service.

New to VDF? Follow a [sample feature from idea to release](WALKTHROUGH.md) or jump to the [skill chooser](#quick-chooser).

## Standard VDF

The package includes:

- `velez-delivery`: the complete workflow, templates, and acceptance checks.
- `velez-recipes`: phase-by-phase prompts and situational recipes.
- `velez-help`: everyday explanations and examples for every skill, including help choosing one.
- `grill-me`: a focused design interview.
- Six Ponytail skills, selected pstack skills, and pstack principles except `principle-never-block-on-the-human`.
- Optional Delivery Planner and Delivery Reviewer agents, plus an all-`auto` pstack role configuration.
- A [synthetic walkthrough](WALKTHROUGH.md) and upstream license notices.

## Skill reference

All 49 skills are listed below. Select a skill name to read its instructions, or invoke it with `/skill-name` in a supported host. Start with `/velez-help` for plain-English explanations, `/velez-delivery` for the workflow, or `/velez-recipes` for example prompts. Companion skills are optional, and VDF gates take precedence.

### Quick chooser

| Job | Start here | Switch when the request changes |
| --- | --- | --- |
| Planning | Use `sharpen` to turn a vague request into a prompt with a clear outcome. | Use `grill-me` when you need to decide what you want, one question at a time. |
| Execution | Use `ponytail` for the smallest complete fix to a known problem. | Use `tdd` when a failing local test should guide the fix. |
| Validation | Use `principle-prove-it-works` to see the real result. | Use `ponytail-review` to check a diff, or `ponytail-audit` to rank risks across the whole project. |
| Troubleshooting | Use `principle-fix-root-causes` to trace a failure back to where it begins. | Use `principle-attack-the-premise` when two attempted fixes rely on the same assumption and fail the same check. |
| Explanation | Use `how` to follow a feature from start to finish. | Use `why` for the decision behind it, or `teach` when you want both as a lesson. |
| Delivery | Use `velez-delivery` for a new build that needs requirements, tested changes, independent review, and your acceptance. | Use `velez-recipes` when you only need a prompt for the current stage. |

VDF coordinates the delivery and its approval gates. Ponytail implements or reviews a bounded change. pstack offers engineering workflows and focused principles. A workflow carries out a job. A principle guides a particular decision or check within it. Pick the one entry that fits the immediate request.

### Workflow and planning

| Skill | What it does |
| --- | --- |
| [velez-delivery](skills/velez-delivery/SKILL.md) | Guide a new build from discovery and requirements through small test-first changes, independent review, human acceptance, and explicitly authorized release. Invoke it for end-to-end delivery. Choose grill-me for a design interview alone. |
| [velez-help](skills/velez-help/SKILL.md) | Invoke velez-help to find one bundled skill for a task or compare two in everyday language. Choose velez-recipes for a prompt to use at a particular delivery stage. |
| [velez-recipes](skills/velez-recipes/SKILL.md) | Show ready-to-use prompts for a VDF stage or situation only when you invoke velez-recipes. Choose velez-delivery when you want to carry out the work. |
| [grill-me](skills/grill-me/SKILL.md) | Work through an unsettled plan one decision at a time. Get a recommendation, then answer before moving on. Choose sharpen when you want a better written request. |
| [in-your-own-words](skills/in-your-own-words/SKILL.md) | Restate the goal and the problem when you want to check the assistant understood you before work starts. Choose sharpen when you want a rewritten prompt. |
| [sharpen](skills/sharpen/SKILL.md) | Rewrite a vague prompt with concrete inputs, a method, and a way to judge success. Keep its scope. Choose in-your-own-words if you only want the assistant to repeat what it understood. |
| [figure-it-out](skills/figure-it-out/SKILL.md) | Design and run a series of experiments when no existing playbook fits a difficult migration or change. Record what each result settles. Choose velez-delivery for a build that needs requirements, acceptance, and release decisions. |

### Code, tests, and review

| Skill | What it does |
| --- | --- |
| [ponytail](skills/ponytail/SKILL.md) | Make the smallest change that fully solves a coding task. Choose it for a localized bug fix or a feature that can reuse existing code. Choose ponytail-review to inspect a change already made. |
| [ponytail-review](skills/ponytail-review/SKILL.md) | Review one change and its callers for bugs, unsafe behavior, missing tests, or unnecessary code. Choose ponytail-audit when you want the whole repository examined. |
| [ponytail-audit](skills/ponytail-audit/SKILL.md) | Inspect the whole repository and rank concrete bugs, risks, and unnecessary code in a read-only report. Choose ponytail-review when the target is a diff, branch, or pull request. |
| [ponytail-debt](skills/ponytail-debt/SKILL.md) | List recorded shortcut comments and the conditions for replacing each shortcut. Choose ponytail-audit when you want the repo checked for problems nobody has recorded. |
| [ponytail-gain](skills/ponytail-gain/SKILL.md) | Show the code, cost, and speed results from Ponytail's published benchmark when you want its reported savings. For your own measurements, choose benchmark-checklist. |
| [ponytail-help](skills/ponytail-help/SKILL.md) | Explain Ponytail's commands and levels when you need help choosing one. The VDF bundle includes six skill folders. Choose velez-help to compare them with other bundled skills. |
| [tdd](skills/tdd/SKILL.md) | Start with a failing test when you request test-first work or a bug has a cheap local regression check. Make it pass and rerun it. Choose principle-prove-it-works when a realistic test needs costly setup. |
| [blast-radius](skills/blast-radius/SKILL.md) | Trace what a proposed change could break in callers, stored data, or other features. Run the check its safety depends on. Choose ponytail-review for a general review of the change. |
| [benchmark-checklist](skills/benchmark-checklist/SKILL.md) | Check whether a measured speedup or slowdown is fair and repeatable before reporting it. Choose principle-explain-the-number when the first question is what a single number measures. |
| [correct](skills/correct/SKILL.md) | Turn repeated repo mistakes into rules the code or tools enforce. Check the rule against a past mistake. Choose principle-encode-lessons-in-structure for one recurring instruction. |
| [typescript-best-practices](skills/typescript-best-practices/SKILL.md) | Apply TypeScript guidance when reading or editing a .ts or .tsx file. Choose principle-type-system-discipline for a question about safe types that spans languages. |

### Explanation and communication

| Skill | What it does |
| --- | --- |
| [how](skills/how/SKILL.md) | Trace how a feature works and show which part of the code owns each step. Choose why when you want evidence for the decision that put it there. |
| [why](skills/why/SKILL.md) | Read the history of a change when you need the reason for a decision. Cite what the authors recorded and label any inference. Choose how for the path the running code takes. |
| [teach](skills/teach/SKILL.md) | Explain how something works and why it was built that way when you want a lesson at your pace. Choose how for a focused walkthrough of the code path. |
| [bro](skills/bro/SKILL.md) | Put the last reply into everyday language when its wording is hard to follow. Choose teach when you want a lesson about the subject itself. |
| [technical-writing](skills/technical-writing/SKILL.md) | Write or restructure instructions, references, or technical explanations when readers need a document they can use. Choose unslop for a wording pass on an existing draft. |
| [unslop](skills/unslop/SKILL.md) | Edit a draft to remove filler and stock AI phrasing while keeping its meaning. Choose technical-writing when the document needs a new structure or instructions. |
| [ketchup](skills/ketchup/SKILL.md) | Summarize what changed in this chat since your last message and what needs your decision. Choose ketchup-video when you want a short subtitled progress video. |
| [ketchup-video](skills/ketchup-video/SKILL.md) | Turn work since your last message into a short subtitled progress video and list decisions awaiting you. Choose ketchup for a written update. |

### Engineering principles

| Skill | What it does |
| --- | --- |
| [principle-attack-the-premise](skills/principle-attack-the-premise/SKILL.md) | Test the shared assumption when two fixes fail the same check. Choose principle-fix-root-causes when you still need to trace where the failure starts. |
| [principle-boundary-discipline](skills/principle-boundary-discipline/SKILL.md) | Check data where it enters the system when repeated guards clutter the code. Choose principle-type-system-discipline when invalid values can already be built inside the program. |
| [principle-build-the-lever](skills/principle-build-the-lever/SKILL.md) | Build a tool another person can rerun when a change or check would otherwise take repeated manual work. Choose principle-prove-it-works for a one-time check of the result. |
| [principle-encode-lessons-in-structure](skills/principle-encode-lessons-in-structure/SKILL.md) | Turn a repeated instruction into a check when someone has to give the same correction twice. Choose correct for a repo-wide pass over recurring mistakes. |
| [principle-exhaust-the-design-space](skills/principle-exhaust-the-design-space/SKILL.md) | Try two or three competing designs when a new interaction or architecture has no precedent. Choose principle-experience-first when the decision is which user experience to prioritize. |
| [principle-experience-first](skills/principle-experience-first/SKILL.md) | Use the user's experience to choose scope when polish competes with another feature. Choose principle-exhaust-the-design-space when you need prototypes to compare the options. |
| [principle-explain-the-number](skills/principle-explain-the-number/SKILL.md) | Find what limits a measurement and what it actually counts before trusting it. Choose benchmark-checklist when you need to review the whole performance experiment. |
| [principle-fix-root-causes](skills/principle-fix-root-causes/SKILL.md) | Trace a symptom to the first wrong step and repair it there. Choose principle-attack-the-premise when several attempted fixes depend on the same untested assumption. |
| [principle-foundational-thinking](skills/principle-foundational-thinking/SKILL.md) | Settle the core data structures and who owns them before building logic around them. Choose principle-model-the-domain when existing branches repeat the same business rule. |
| [principle-guard-the-context-window](skills/principle-guard-the-context-window/SKILL.md) | Keep summaries in the main conversation when long files or repeated output crowd out decisions. Choose ketchup when the person following the work needs a progress update. |
| [principle-laziness-protocol](skills/principle-laziness-protocol/SKILL.md) | Look for the smallest complete change when a new wrapper or layer seems unnecessary. Choose ponytail when you want the whole implementation guided by that approach. |
| [principle-make-operations-idempotent](skills/principle-make-operations-idempotent/SKILL.md) | Make an operation reach the intended result even after a crash or retry. Choose principle-separate-before-serializing-shared-state when multiple workers overwrite each other's work. |
| [principle-migrate-callers-then-delete-legacy-apis](skills/principle-migrate-callers-then-delete-legacy-apis/SKILL.md) | Move every internal caller when replacing an interface, then remove the old entry point in the same change. Choose principle-subtract-before-you-add when the old code is already unused. |
| [principle-minimize-reader-load](skills/principle-minimize-reader-load/SKILL.md) | Reduce hidden state and unnecessary layers when someone has to jump between files to follow the code. Choose principle-model-the-domain when unclear business states cause the confusion. |
| [principle-model-the-domain](skills/principle-model-the-domain/SKILL.md) | Represent real states and rules directly when code repeats the same conditional checks. Choose principle-boundary-discipline when the uncertainty comes from outside inputs. |
| [principle-outcome-oriented-execution](skills/principle-outcome-oriented-execution/SKILL.md) | Work toward the agreed final design when a phased rewrite invites temporary compatibility code. Choose principle-sequence-verifiable-units when you need to order the steps. |
| [principle-prove-it-works](skills/principle-prove-it-works/SKILL.md) | Run the feature or inspect the actual output when asked to show that finished work behaves as claimed. Choose tdd when a failing test should guide a fix from the start. |
| [principle-redesign-from-first-principles](skills/principle-redesign-from-first-principles/SKILL.md) | Rethink the existing design when a new requirement overturns an assumption it was built on. Choose principle-fix-root-causes when the requirement still holds and the code breaks it. |
| [principle-separate-before-serializing-shared-state](skills/principle-separate-before-serializing-shared-state/SKILL.md) | Give concurrent workers separate writable state when they overwrite the same file or record. Choose principle-make-operations-idempotent when one worker repeating a step causes the damage. |
| [principle-sequence-verifiable-units](skills/principle-sequence-verifiable-units/SKILL.md) | Order a migration or series of changes so each step has its own observable check. Choose figure-it-out when the method itself still needs investigation. |
| [principle-subtract-before-you-add](skills/principle-subtract-before-you-add/SKILL.md) | Remove unused code and duplicate rules before extending that part of the system. Choose principle-migrate-callers-then-delete-legacy-apis if callers still depend on the old interface. |
| [principle-test-behavior-not-implementation](skills/principle-test-behavior-not-implementation/SKILL.md) | Assert what a caller can observe when tests break after harmless refactoring. Choose tdd when you want a failing test to drive new behavior. |
| [principle-type-system-discipline](skills/principle-type-system-discipline/SKILL.md) | Use types to rule out invalid values when designing a signature or handling several possible cases. Choose principle-boundary-discipline for checks on data entering the system. |

Some companions reference upstream tools or workflows outside this bundle. See the [recipe exclusions](skills/velez-recipes/SKILL.md#not-included) before using them.

## Download or clone

Download or clone [this repository](https://github.com/losvelle/velez-delivery-framework), then open its folder in a terminal:

```sh
git clone https://github.com/losvelle/velez-delivery-framework.git
cd velez-delivery-framework
```

On a managed device, follow your organization's approved intake and customization process. Read [Policy and transfer](POLICY-AND-TRANSFER.md). Use your existing approved Copilot account and model.

## Paste-in Copilot install prompt

Open the downloaded or cloned package in Copilot and paste:

```text
Install this Velez Delivery Framework package for my user account only.
Read README.md and POLICY-AND-TRANSFER.md first. Copy every complete skills/
folder into ~/.copilot/skills/ and the two agents/*.agent.md files into
~/.copilot/agents/. Copy settings/pstack-models.md to ~/.agents/pstack-models.md.
On Windows, resolve ~ to my user profile directory.

Before copying, inspect all destinations. If a name already exists, show the
differences and ask before replacing it. Preserve licenses and resources.
Never install into a project repository or modify repository instructions.
Do not run upstream installers, add providers, change my selected model, or
enable auto-approval. All pstack roles must stay auto; leave subagent model
arguments unset. Verify installed files match the source and report their
locations. Do not claim Copilot discovery or runtime behavior was tested
unless you actually tested it.
```

## Start using it

Describe the work you want and the limits that matter. VDF uses your existing project guidance and approvals; it does not need a company-policy interview before each task. It asks only when a specific missing decision or permission blocks the next action.

For example:

```text
/velez-delivery Help me draft QA test scenarios for this sample booking requirement.
Use invented data and return the scenarios in chat. Follow the project instructions
and reuse approvals already given. Ask only about missing decisions that affect
the scenarios. For ordinary working choices, state your recommendation and proceed.
```

Recommended choices help with routine decisions. They do not confirm unknown company rules or replace required permission. See [using your existing company process](POLICY-AND-TRANSFER.md#use-your-existing-company-process).

Start a fresh Copilot chat. In Copilot CLI, use `/skills reload` and `/skills info velez-delivery`; in VS Code, open **Chat: Open Customizations** and verify the personal skills appear. Try:

```text
/velez-help
/velez-help ponytail-review
/velez-help I have an app idea. Where do I start?
/velez-recipes Show the recipe for my current VDF phase.
/velez-delivery Explore and plan this feature only: ...
/grill-me Stress-test this idea before implementation: ...
```

All 49 bundled skills set `disable-model-invocation: true` for explicit slash invocation on hosts that support this control. The six Ponytail headers add it; the copied pstack skills retain their upstream settings. Verify invocation behavior in your installed Copilot version. See [VS Code's skill invocation controls](https://code.visualstudio.com/docs/agent-customization/agent-skills).

VDF gates win over companion advice. A companion never authorizes broader edits, skips required review or human acceptance, or grants release authority. See the [recipes and exclusions](skills/velez-recipes/SKILL.md) before using a companion. The copied skills may refer to upstream tools, commands, or workflows that are not bundled here. For example, Ponytail's band, hooks, automatic activation, and plugin updates are not installed by these copy commands. `ponytail-gain` reports upstream benchmark results, not savings measured in your project.

## Model settings and optional roles

[settings/pstack-models.md](settings/pstack-models.md) sets every pstack role to `auto`. It is plain-text guidance, not a Copilot provider configuration. The personal copy lives at `~/.agents/pstack-models.md`, the path pstack uses outside its dedicated host integrations. Copilot does not automatically apply this file as a global rule. At the start of a session that uses these companions, explicitly ask:

```text
Read ~/.agents/pstack-models.md. Keep every pstack role on auto and leave the
subagent model argument unset, inheriting this chat's selected model.
Follow VDF's approval gates and the current project's instructions.
```

Delivery Planner and Delivery Reviewer are optional. Select them through Copilot's agent picker (`/agent` in the CLI). Check that their actual available tools are limited to read/search. For independent review, use a fresh approved conversation/context or a human reviewer; switching roles in the author's conversation is not independent review. The agent files leave the model unset.

## Install personally, never into a project repository

Copy skill folders to `~/.copilot/skills/` and agent files to `~/.copilot/agents/`. These are personal locations shared across projects, supported by [Copilot skills](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) and [Copilot custom agents](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-custom-agents-for-cli). Do not install this package into a project's `.github`, `.agents`, or `.claude` directories or modify its instructions.

The commands below install the standard skill bundle, including the optional agent definitions and role settings. They stop before copying if any destination already exists. Compare existing copies and preserve local changes before updating. Copy every skill's full folder, including resources and license files. Leave `adaptive/` in the source checkout.

### macOS

Run from the downloaded or cloned `velez-delivery-framework` folder:

```sh
(
  set -eu
  vdf_source="$PWD"
  test -f "$vdf_source/skills/velez-delivery/SKILL.md"
  test -f "$vdf_source/settings/pstack-models.md"

  for source in "$vdf_source"/skills/* "$vdf_source"/agents/*.agent.md; do
    case "$source" in
      "$vdf_source"/skills/*) target="$HOME/.copilot/skills/${source##*/}" ;;
      *) target="$HOME/.copilot/agents/${source##*/}" ;;
    esac
    if [ -e "$target" ] || [ -L "$target" ]; then
      echo "Already exists; compare before updating: $target" >&2
      exit 1
    fi
  done
  if [ -e "$HOME/.agents/pstack-models.md" ] || [ -L "$HOME/.agents/pstack-models.md" ]; then
    echo "Already exists; compare before updating: $HOME/.agents/pstack-models.md" >&2
    exit 1
  fi

  mkdir -p "$HOME/.copilot/skills" "$HOME/.copilot/agents" "$HOME/.agents"
  cp -R "$vdf_source"/skills/* "$HOME/.copilot/skills/"
  cp "$vdf_source"/agents/*.agent.md "$HOME/.copilot/agents/"
  cp "$vdf_source/settings/pstack-models.md" "$HOME/.agents/pstack-models.md"
)
```

### Windows PowerShell

Run from the downloaded or cloned `velez-delivery-framework` folder:

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $vdfSource = (Get-Location).Path
    $skillsTarget = Join-Path $env:USERPROFILE '.copilot\skills'
    $agentsTarget = Join-Path $env:USERPROFILE '.copilot\agents'
    $settingsTarget = Join-Path $env:USERPROFILE '.agents\pstack-models.md'
    if (!(Test-Path "$vdfSource\skills\velez-delivery\SKILL.md") -or
        !(Test-Path "$vdfSource\settings\pstack-models.md")) {
        throw 'Run this from the velez-delivery-framework folder.'
    }
    $skills = @(Get-ChildItem "$vdfSource\skills" -Directory)
    $agents = @(Get-ChildItem "$vdfSource\agents" -Filter '*.agent.md' -File)
    foreach ($skill in $skills) {
        $target = Join-Path $skillsTarget $skill.Name
        if (Test-Path -LiteralPath $target) { throw "Already exists; compare before updating: $target" }
    }
    foreach ($agent in $agents) {
        $target = Join-Path $agentsTarget $agent.Name
        if (Test-Path -LiteralPath $target) { throw "Already exists; compare before updating: $target" }
    }
    if (Test-Path -LiteralPath $settingsTarget) { throw "Already exists; compare before updating: $settingsTarget" }

    New-Item -ItemType Directory -Force -Path $skillsTarget, $agentsTarget, (Split-Path $settingsTarget) | Out-Null
    foreach ($skill in $skills) { Copy-Item -LiteralPath $skill.FullName -Destination $skillsTarget -Recurse }
    foreach ($agent in $agents) { Copy-Item -LiteralPath $agent.FullName -Destination $agentsTarget }
    Copy-Item -LiteralPath "$vdfSource\settings\pstack-models.md" -Destination $settingsTarget
}
```

## Verification and updates

Run the [non-sensitive acceptance checks](skills/velez-delivery/references/acceptance-checks.md) in your own environment. File installation does not prove skill discovery, tool enforcement, model behavior, or release readiness. This package has not been runtime-tested in your Copilot account or organization. No example application has been built or deployed by this package.

To update, download or clone the new version and compare the personal copies before replacing them. Keep local changes and license notices. If migrating an older repository-local installation, retire it only through that project's normal review process after verifying the personal copy. These commands do not alter it.

If you use Adaptive, keep the matching source version for any evidence you want to verify later. The benchmark checks the exact skills, agents and settings in the checkout. See [storage and recovery](adaptive/OFFLINE.md#storage-and-recovery).

## Attribution

- VDF and its Copilot adaptation: Carlos Velez and contributors, under [LICENSE.md](LICENSE.md).
- `grill-me`: based on Matt Pocock's prompt, with its [MIT notice](skills/grill-me/LICENSE).
- [Ponytail](https://github.com/DietrichGebert/ponytail) by DietrichGebert: six selected skill folders from commit [`96608e078b2d5ea607c5c3b8b5a54d1c1fba6846`](https://github.com/DietrichGebert/ponytail/commit/96608e078b2d5ea607c5c3b8b5a54d1c1fba6846). Each folder retains the upstream MIT license; the six headers add manual invocation.
- [pstack](https://github.com/backnotprop/pstack): selected skill folders from commit [`74bcc61bd216687b1d6d480c28f109adfc9824ec`](https://github.com/backnotprop/pstack/commit/74bcc61bd216687b1d6d480c28f109adfc9824ec). Each copied folder includes its upstream MIT license, which credits Lauren Tan.

This is a curated adaptation, not an official Ponytail or pstack distribution. Upstream licenses continue to apply to their respective content.
