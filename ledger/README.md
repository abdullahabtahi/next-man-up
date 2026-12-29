# Ledger

One file per day: every forecast made before tip-off, what it was made from, and the hash of the day before.

Check it yourself:

```bash
uv run python -m nextman verify
```

**What this proves.** Changing, removing or reordering a day breaks the chain for anyone who kept a later hash. Once the repository is public, each entry is also signed by GitHub's own build service, which ties the file to this repository and its code. The signature is dated by a public log.

**What it does not prove.** Entries sealed before the first signed one rest on our word alone. A missing day at the very end cannot be detected from the chain.
