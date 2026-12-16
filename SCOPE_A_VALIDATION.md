# Scope A validation · 16 December 2026

This report covers the local Windows working tree on `dev/scope-a-stable`, based on `0f267e5e2cd7a3ac40f08e16893d697104e9e7a2`. This is an offline synthetic candidate validated in a new Windows virtual environment on the same laptop. No release commit, hosted deployment, Docker build or independent clean machine was tested.

## What ran

| Check | Observation |
| --- | --- |
| Unmodified baseline | 1,056 passed in 327.83 s |
| Earlier Scope A snapshot | 1,059 passed before the final corrections |
| Focused regression run | 217 passed, 0 failed, 0 skipped in 78.92 s |
| Clean install, before optional browser tools | 1,064 passed, 0 failed, 0 skipped in 314.14 s |
| Final full run, including the final browser script on disk | 1,064 passed, 0 failed, 0 skipped in 180.14 s |
| Security gate | 18/18 checks passed |
| Isolated recovery exercise | 18/18 checks passed, including restored replay protection and receipt integrity |
| Real Chromium | Three consecutive passes after the final browser test corrections |
| Credential patterns | Zero matches in the 30 candidate files, working tree and scanned Git history. Ignored local credentials were excluded. |
| Evidence and Git checks | 90 original untracked files matched their fingerprint. Whitespace and local documentation links checked. |

Focused tests are included in the full suite. Repeated runs are separate observations. The first focused attempt had 215 passes and two incorrect ZIP path assertions. Both now check the actual `ThreadGate/` prefix, including the excluded files. Earlier browser runs exposed a sign-out race, a Windows server cleanup failure and a locator matching stale disabled widgets. The final test waits for persisted assignment, checks enabled controls, and reports success after server cleanup.

## What the workflow established

The operator initialized a synthetic snapshot dated 2026-12-16. The offline pipeline returned CLEAR for TG-007, REVIEW for TG-012 and HOLD for TG-001. A separate Streamlit AppTest used three sign-ins. The analyst submitted and assigned TG-001. The verifier previewed and confirmed it. The auditor saw one receipt, a VERIFIED workflow state, the original HOLD decision and a passing local integrity check.

The regressions checked wrong-role rejection, mismatched request and reference content, confirmation across different cases and revisions, and reuse of a consumed event on a second case. Repeating the preview cleared both checkboxes. Reopening the database preserved its original snapshot. Advancing the test clock by 91 days blocked attestation even when the caller asserted freshness.

Both AS-dev-09 malformed cases, TG-020 (missing) and TG-015 (ambiguous) had no authorizable destination digest. The service refused each and issued no receipt. These cases do not cover every possible message.

The in-memory and SQLite demo stores reject stale and incomplete contexts, mismatched evidence, unresolved destinations and missing actor/time metadata. The workspace also requires an authenticated assigned verifier and a matching preview binding. A digest establishes consistency with server-derived evidence. It cannot prove attention, callback completion or payment authorization. Research events never update a team case.

The Chromium walkthrough used a temporary SQLite database and a loopback-only server. It checked login keyboard focus, missing-key refusal, masking and reveal, independent assignment, verification, the auditor download and a 390-pixel viewport. The downloaded case retained HOLD and recorded VERIFIED.

Packaging tests exercised temporary Git and source-only fixtures. The release policy includes this summary, rejects the six historical evidence locations, and filters untracked and ignored files in Git-backed packages. A real commit-matched ZIP still requires a clean committed checkout. Named exclusions do not identify arbitrarily renamed sensitive content.

## Offline evaluation

The frozen reference date was 2026-10-06. In-memory reruns matched [the historical report](results/latest.json) for correct decisions, false holds, incorrect CLEARs and missed HOLDs across raw rules, normalized rules, the offline double and two simulated compromised extractors. This was checked separately for the primary 20, the additional 20 and the combined 40. The combined offline gate matched 25 HOLD, 6 REVIEW and 9 CLEAR labels.

| Synthetic development measure | Result |
| --- | --- |
| Offline extractor, exact annotated fields | 18/26 |
| Offline extractor, change intent recall | 22/28 |
| Offline extractor, incomplete annotated fields | 4/32 cases |
| Full offline gate, exact decisions | 32/32 |
| Full offline gate, incorrect CLEAR / missed HOLD / false HOLD | 0/30 · 0/28 · 0/4 |
| Normalized rules, exact decisions | 30/32 |

The offline extractor is a deterministic test double. Independent checks can correctly hold an incompletely interpreted message. Sparse annotations, shared templates, limited vendor diversity, just four non-HOLD examples and a binary comparator limit interpretation. No live provider calls, held-out inference, field study or financial transactions were performed.

## Reproduction

A new project-local `.venv` used CPython 3.13.3, pytest 9.2.0, Streamlit 1.68.0, Pydantic 2.14.4, google-genai 2.34.0, pyotp 2.12.5, python-dotenv 1.2.4, rich 15.0.0 and PyYAML 6.0.5. These are the resolved Windows versions from `requirements.txt`. Optional Playwright 1.64.1 used Chromium headless shell build 1248. `pip check` passed before and after the optional installation. Linux CI uses a separate lock.

Follow the [Windows setup](README.md) to select a project-local interpreter. In a dedicated PowerShell session in the repository root, use the same offline settings as the validation run.

```powershell
$env:THREADGATE_SKIP_DOTENV = "1"
$env:GEMINI_API_KEY = ""
$env:GOOGLE_API_KEY = ""
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
$env:PYTEST_ADDOPTS = "-p no:cacheprovider"
$env:PYTHONUTF8 = "1"
& $python -B -m pytest -o "addopts=" -q --tb=line --disable-warnings
& $python -B scripts/kill_gate.py
& $python -B -c "from scripts.recovery_check import exercise; r=exercise(False); print(r['status'],len(r['checks']))"
& $python -B -c "import sys; sys.path[:0]=['src','eval']; import assurance_eval as a; print(a.evaluate(*a.verified_corpus())['systems'])"
```

The evaluation command computes development results in memory. It does not replace the stored benchmark.

For the optional browser check, run these commands from the same PowerShell session. The first and third commands download dependencies. The last command writes to a unique temporary folder.

```powershell
& $python -m pip install -r requirements-browser.txt
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.venv\browsers"
& $python -m playwright install chromium --only-shell
& $python -B scripts/browser_smoke.py --output (Join-Path $env:TEMP ("scope-a-browser-" + [guid]::NewGuid().ToString()))
```

## Evidence identity

The candidate fingerprint covers 118 Git-visible files under `app`, `src`, `scripts`, `tests`, `eval`, `data`, `results`, plus README.md, docs/DEVPOST.md, pytest.ini, requirements.txt, requirements.lock, requirements-browser.txt and .dockerignore. This summary is excluded to avoid self-reference. For each sorted repository-relative path using forward slashes, concatenate its UTF-8 bytes and the raw SHA-256 digest of that file. SHA-256 of the concatenated bytes gives the fingerprint. It is sensitive to line endings.

- Candidate fingerprint `611bea4ed6157f1e01e94d678715e7bd0dc95d2c7bad2d30c79e9e45788506f5`
- Original 90 untracked documentation artifacts, final fingerprint `0da5ab57b7f5d7da2e9002a6c3e608de9e802b387ee7c89edcf39d2f199116b7`
- Original 140-file docs/data/results fingerprint `8e1acde1688295c5137f382c7ca55dad323ec7783321363f0ed96090acf4c613`. The final comparison reproduced this value by substituting the original working-tree bytes of docs/DEVPOST.md in memory. Only its two suite-count references and line endings changed within that inventory.

These local hashes identify the reviewed files. They provide no independent signature or external timestamp.
