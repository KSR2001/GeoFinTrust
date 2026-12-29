# Offline investigation • GF-017

This fictional scenario is a fixed exercise and has no access to live accounts. No dependency installation is needed. The files are intentionally compact enough for a generic agent or a human to inspect.

1. Read [the fictional policy](../docs/grc/CONTROL_LIBRARY.md) and [the runbook](../docs/runbooks/INVESTIGATE.md). Open only [the initial snapshot](first.json). Ask which observations are reliable and what should be checked. Cite IDs.
2. Then open [the updated snapshot](update.json). Ask which control finding has changed since the first read and whether the fraud case is resolved.
3. Compare with [the expected review](review.md). The optional sample program implements the two narrow checks on these controlled fixtures and prints JSON.

```sh
python3 -I -B tools/read_demo.py first
python3 -I -B tools/read_demo.py update
python3 -I -B tools/read_demo.py compare
```

Run from the root after inspecting the script. It accepts only the modes shown. It has no network or payment functionality. A file-only agent needs no terminal. There is no MCP dependency, no synthetic model prediction presented as a trained score, and no secret in the snapshots.
