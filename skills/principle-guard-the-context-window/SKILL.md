---
name: principle-guard-the-context-window
description: "Keep summaries in the main conversation when long files or repeated output crowd out decisions. Choose ketchup when the person following the work needs a progress update."
disable-model-invocation: true
---

# Guard the Context Window

**Why:** Context overflow degrades reasoning quality, creates compression artifacts, and halts progress.

**Pattern:**
- **Size phases and cap scope.** Limit files per phase, set turn budgets, account for mechanism costs.
