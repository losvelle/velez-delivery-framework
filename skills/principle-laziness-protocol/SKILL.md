---
name: principle-laziness-protocol
description: "Look for the smallest complete change when a new wrapper or layer seems unnecessary. Choose ponytail when you want the whole implementation guided by that approach."
disable-model-invocation: true
---

# Laziness Protocol

- **Consolidate decisions.** Do not repeat the same choice in several places. Put it behind one source of truth and pass the result as a simple flag.
- **Minimize the diff.** Make the smallest change that solves the problem. Fewer lines beat "elegant" boilerplate.
