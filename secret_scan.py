#!/usr/bin/env python3
"""
secret_scan.py -- find API keys and other credentials committed to a git repo.

Stdlib only (Python 3.9+). Never prints a secret: every finding is shown as
its prefix plus last 4 characters, which is enough to match it against the
key list in Stripe / Anthropic / GitHub without exposing it.

Usage:
  python secret_scan.py                 # scan files tracked in the working tree
  python secret_scan.py --history       # also scan every line ever added, on all branches
  python secret_scan.py --repo PATH     # scan another repo

Also looks inside .docx / .xlsx / .pptx files (they are zip archives of XML),
because a key pasted into a Word document is still a committed key.

Exit codes: 0 = clean, 1 = findings, 2 = could not run.

A finding that has already been rotated (the key is dead) can be silenced by
adding its fingerprint, shown in the report, as one line in .secretscan-allow
at the repo root. The fingerprint is a hash, so the allow file is safe to commit.
"""

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile

# (name, regex). Ordered most-specific first so a key matches one rule only.
RULES = [
    ("Anthropic API key", r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    ("OpenAI API key", r"sk-(?:proj-)?[A-Za-z0-9_\-]{32,}"),
    ("Stripe live secret key", r"sk_live_[A-Za-z0-9]{16,}"),
    ("Stripe restricted key", r"rk_live_[A-Za-z0-9]{16,}"),
    ("Stripe test secret key", r"sk_test_[A-Za-z0-9]{16,}"),
    ("Stripe webhook secret", r"whsec_[A-Za-z0-9]{16,}"),
    ("GitHub token", r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}"),
    ("GitHub fine-grained token", r"github_pat_[A-Za-z0-9_]{40,}"),
    ("AWS access key ID", r"\bAKIA[0-9A-Z]{16}\b"),
    ("Google API key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("Private key block", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
]
COMPILED = [(name, re.compile(rx)) for name, rx in RULES]

OFFICE_EXT = (".docx", ".xlsx", ".pptx")
SKIP_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".gz", ".zip",
            ".db", ".sqlite", ".woff", ".woff2", ".ttf", ".mp4", ".mov")
MAX_BYTES = 5_000_000


def fingerprint(secret):
    return hashlib.sha256(secret.encode()).hexdigest()[:16]


def mask(secret):
    """'sk_live_abc...wxyz' style: the recognisable prefix and the last 4 chars."""
    m = re.match(r"[A-Za-z]+[_\-](?:[A-Za-z]+[_\-])?", secret)
    head = m.group(0) if m and len(m.group(0)) < len(secret) - 4 else secret[:4]
    return f"{head}...{secret[-4:]}"


def find_secrets(text):
    """Yield (rule name, secret) for each distinct match in text."""
    seen = set()
    for name, rx in COMPILED:
        for m in rx.finditer(text):
            s = m.group(0)
            if any(s in other or other in s for other in seen):
                continue
            seen.add(s)
            yield name, s


def office_text(data):
    """Concatenated XML of an Office file's parts; '' if it is not a valid zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "\n".join(z.read(n).decode("utf-8", "replace")
                             for n in z.namelist() if n.endswith(".xml"))
    except (zipfile.BadZipFile, OSError):
        return ""


def blob_text(path, data):
    low = path.lower()
    if low.endswith(OFFICE_EXT):
        return office_text(data)
    if low.endswith(SKIP_EXT) or len(data) > MAX_BYTES or b"\0" in data[:8000]:
        return ""
    return data.decode("utf-8", "replace")


def git(repo, *args, binary=False):
    out = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True)
    return out.stdout if binary else out.stdout.decode("utf-8", "replace")


def load_allow(repo):
    path = os.path.join(repo, ".secretscan-allow")
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        return {ln.split("#")[0].strip() for ln in f if ln.split("#")[0].strip()}


def scan_tree(repo):
    """Findings in files git tracks right now (the working-tree copy)."""
    findings = []
    for rel in git(repo, "ls-files", "-z").split("\0"):
        if not rel:
            continue
        path = os.path.join(repo, rel)
        try:
            with open(path, "rb") as f:
                data = f.read(MAX_BYTES + 1)
        except OSError:
            continue
        for name, s in find_secrets(blob_text(rel, data)):
            findings.append({"where": rel, "commit": "working tree", "rule": name, "secret": s})
    return findings


def scan_history(repo):
    """Findings in every line ever added on any branch, plus Office files ever committed."""
    findings = []
    log = git(repo, "log", "--all", "-p", "--no-color", "--format=@@COMMIT %h %ad",
              "--date=short", "-U0")
    commit = file = None
    for line in log.splitlines():
        if line.startswith("@@COMMIT "):
            commit = line[9:]
        elif line.startswith("+++ "):
            # git appends a tab after paths that contain spaces
            file = line[6:].rstrip("\t") if line.startswith("+++ b/") else None
        elif line.startswith("+") and file:
            for name, s in find_secrets(line[1:]):
                findings.append({"where": file, "commit": commit, "rule": name, "secret": s})
    # Office files are binary in diffs, so read each committed version directly.
    office = git(repo, "log", "--all", "--format=@@COMMIT %h %ad", "--date=short",
                 "--name-only", "--diff-filter=AM")
    commit = None
    for line in office.splitlines():
        if line.startswith("@@COMMIT "):
            commit = line[9:]
        elif line.lower().endswith(OFFICE_EXT) and commit:
            sha = commit.split()[0]
            try:
                data = git(repo, "show", f"{sha}:{line}", binary=True)
            except subprocess.CalledProcessError:
                continue
            for name, s in find_secrets(office_text(data)):
                findings.append({"where": line, "commit": commit, "rule": name, "secret": s})
    return findings


def summarize(findings, allow):
    """One row per distinct secret, with every place it was seen."""
    by_fp = {}
    for f in findings:
        fp = fingerprint(f["secret"])
        row = by_fp.setdefault(fp, {"fp": fp, "rule": f["rule"], "masked": mask(f["secret"]),
                                    "places": [], "allowed": fp in allow})
        place = f"{f['where']} ({f['commit']})"
        if place not in row["places"]:
            row["places"].append(place)
    return sorted(by_fp.values(), key=lambda r: (r["allowed"], r["rule"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--repo", default=".", help="repo to scan (default: current folder)")
    ap.add_argument("--history", action="store_true", help="also scan all git history")
    args = ap.parse_args(argv)
    try:
        repo = git(args.repo, "rev-parse", "--show-toplevel").strip()
        findings = scan_tree(repo)
        if args.history:
            findings += scan_history(repo)
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"secret_scan: could not read git repo at {args.repo}: {e}", file=sys.stderr)
        return 2
    rows = summarize(findings, load_allow(repo))
    live = [r for r in rows if not r["allowed"]]
    for r in rows:
        tag = "allowed (rotated)" if r["allowed"] else "FOUND"
        print(f"  {tag:<17} {r['rule']:<26} {r['masked']:<22} fingerprint {r['fp']}")
        for p in r["places"][:5]:
            print(f"      in {p}")
        if len(r["places"]) > 5:
            print(f"      ... and {len(r['places']) - 5} more")
    if live:
        print(f"\n{len(live)} secret(s) found. Rotate each key with its provider, remove it "
              "from the repo, then add its fingerprint to .secretscan-allow.")
        return 1
    print("No unrotated secrets found." if rows else "No secrets found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
