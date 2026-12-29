"""Offline ignore policy probes. No probe file is created or opened."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).absolute().parents[1]

# Synthetic names only. Do not populate this inventory from real files.
EXCLUDE = """
Financial_Books_Local/probe.txt Financial_Books_local/probe.txt GeoFinTrust-private/probe.txt
private-references/probe.txt nested/private/probe.txt nested/test.PdF test.EPUB test.Mobi
.env .env.production .env.local .secrets/probe secrets/probe credentials.json api_key.txt
token.json auth.token test.Pem test.PFX test.CRT test.KEY .venv/probe venv/probe .cache/probe
__pycache__/probe.pyc .idea/probe .vscode/probe data/raw/probe data/processed/probe
data/generated/probe datasets/generated/probe probe.db probe.sqlite3 models/local/probe
probe.safetensors probe.gguf probe.ckpt probe.pth checkpoints/probe training_outputs/probe
research/results/probe research/evidence/probe logs/probe tmp/probe probe.tmp node_modules/probe
dist/probe build/probe config.local.json
id_ecdsa access_token.json client_secret.json service-account.json
model.PT model.PTH model.CKPT model.SAFETENSORS model.GGUF model.keras
models/demo/model.bin data/generated.csv datasets/run1/events.csv database.DB
model.Pt model.pTh model.CkPt model.SafeTensors model.GgUf model.KERAS models/run/model.Bin
ID_ECDSA data/generated.CsV test.Db test.SQLITE ACCESS_TOKEN.JSON Client_Secret.Json SERVICE-ACCOUNT.JSON
credentials/probe.py tokens/probe.py src/tokens/probe.json src/credentials/probe.pem
.local-credentials/probe datasets/private/probe artifacts/probe weights/probe
reports/generated/probe.md exports/tmp/probe.csv research/datasets/run1/truth.json
""".split()

ELIGIBLE = """
.env.example examples/probe.json examples/synthetic.csv examples/demo/probe.parquet
data/generated.py src/core.py docs/guides/PROBE.md templates/PROBE.md tests/fixtures/demo.json
tools/probe.py migrations/versions/0001_probe.py migrations/0001_probe.sql
src/tokens/parse.py src/credentials/verify.py tests/fixtures/probe.csv
config/probe.env.example docs/research/PROBE.md research/datasets/generator.py
""".split()


def main():
    probes = EXCLUDE + ELIGIBLE
    # Require the repository rule itself for each exclusion. A global ignore
    # must not conceal a missing project rule. Never echo Git diagnostics.
    result = subprocess.run(
        ["git", "--no-optional-locks", "check-ignore", "--no-index", "--verbose",
         "--non-matching", "-z", "--stdin"],
        cwd=ROOT, input=b"".join(p.encode() + b"\0" for p in probes),
        capture_output=True, check=False,
    )
    fields = result.stdout.split(b"\0")
    if result.returncode not in (0, 1) or len(fields) != 4 * len(probes) + 1:
        raise ValueError
    failures = []
    for i, path in enumerate(probes):
        source, _, pattern, observed = fields[4*i:4*i+4]
        ignored = bool(pattern) and not pattern.startswith(b"!")
        expected = i < len(EXCLUDE)
        if (observed != path.encode() or ignored != expected
                or (expected and source != b".gitignore")):
            failures.append(i + 1)
    print(f"Git probes: {len(probes)-len(failures)} passed, {len(failures)} failed "
          f"({len(EXCLUDE)} exclusions, {len(ELIGIBLE)} eligible)")
    if failures:
        print("Failed probe numbers:", *failures)

    docker = ROOT / ".dockerignore"
    static_ok = not docker.is_symlink() and [
        line.strip() for line in docker.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ] == ["**"]
    print("Docker static policy only:", "PASS" if static_ok else "FAIL")
    return int(bool(failures) or not static_ok)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError):
        raise SystemExit("Privacy checks incomplete. Verify local Git and policy files.")
