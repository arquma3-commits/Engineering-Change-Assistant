# Project Log

One section per stage: the plan, what was built, how to run it, what to check, design choices to defend in interviews, and open items. Updated at the end of each stage.

---

## Stage 0: Setup (2026-12-28)

### What was done
- The project lives in `C:\AI_project\Engineering-Change-Assistant`, outside OneDrive.
- `git init` with `main` as the branch. Nothing is committed yet.
- `.gitignore` excludes `.env`, Python caches, virtual environments and FAISS index files.
- `.gitattributes` makes CSV files always use LF line endings.
- The virtual environment is in `.venv` (Python 3.14.3 via the `py` launcher). `requirements.txt` lists pandas and pytest.

### Why
- **Not in OneDrive:** OneDrive sync and a `.git` folder often clash (corrupted index, duplicate "conflict" files). GitHub is the backup instead.
- **FAISS index files are ignored:** they can be rebuilt from the CSVs. Only source data and code go into git.
- **LF line endings for CSVs:** without this, Windows git may convert files to CRLF. The data test, which compares files byte for byte, would then fail on another machine.

### Local repo vs. GitHub
- `git init` creates a **local** repo: the full history lives in the `.git` folder. Commits work offline and need no GitHub account.
- **GitHub is a remote**, added when you want to back up or share:
  1. Create an **empty** repo on github.com (no README, `.gitignore` or license, or its first commit will conflict).
  2. Connect it and push:
     ```
     git remote add origin https://github.com/<your-username>/Engineering-Change-Assistant.git
     git push -u origin main
     ```
- Before the first commit, set `git config --global user.name` and `user.email`. For a public portfolio, use a personal or GitHub `noreply` email, not your work email.

---

## Stage 1: Data (2026-12-28)

### Plan (approved)
Build fake parts, a multi-level BOM, about 300 change requests (with duplicates, vague text and missing fields) and 30 test requests with known correct matches. Keep the test requests out of the search index. All of it comes from one seeded script.

### What was built
| File | Contents |
|---|---|
| `scripts/generate_data.py` | Builds all data with seed 42 |
| `data/parts.csv` | 389 parts: 3 products, 84 assemblies, 302 components |
| `data/bom.csv` | 432 parent–child links, 5 levels, 24 parts used by more than one assembly, one deliberate cycle (`PRT-1109 → PRT-1103`, find number 999) |
| `data/change_requests.csv` | 300 requests: 240 regular, 30 near-duplicates, 30 vague. 18 lack `part_id`, 23 lack `reason`, 6 lack `priority` |
| `data/cr_labels.csv` | Ground truth for each request: issue family, vague flag, which request a duplicate copies |
| `data/test_requests.csv` | 30 test requests, each with 4–15 expected matches |
| `data/README.md` | Describes every file and each deliberate data problem |
| `tests/test_data.py` | 11 checks on the data |

**Three additions to the original plan:**
- **`category` column in parts:** a part classification, like the one in Teamcenter. The generator needs it to pick the right kind of part for each issue.
- **`cr_labels.csv`:** keeps the answers out of `change_requests.csv`, so search can never see them.
- **`family` column in test requests:** for human review only. Search never reads it.

### How to run
```
.venv\Scripts\python scripts\generate_data.py
.venv\Scripts\python -m pytest -q
```

### Test results (measured)
11 passed, 0 failed. The checks cover:
- unique IDs
- BOM links point to real parts
- components have no children
- at least 10 shared parts exist
- a cycle exists
- the BOM has at least 5 levels
- the change requests have gaps, duplicates and vague requests as planned
- the parts named in change requests exist
- test requests share no ID or text with the index
- every expected match is real, not vague and from the right family
- the committed CSVs match a fresh run of the generator

### What to check (your review)
1. Open `data/test_requests.csv`. For each row, check that the requests in `expected_matches` really are "similar past changes". For example, TR-01 ("Remove chromium-6 surface treatment from screws") matches the "Cr(VI)-free coating for Hex Bolt …" requests.
2. Decide on the scope of a match. It's currently **the same issue on any part of the same category**. A stricter rule (same part or same product only) would change the Stage 5 hit rates.
3. Skim `change_requests.csv` and judge whether the wording sounds realistic to a PLM user.

### Design choices to defend in interviews
- **Held-out test set (avoiding data leakage):** the 30 test requests are never in the index. If a test query could find a copy of itself, the hit rate would look perfect without proving anything. Holding them out measures whether search handles *new* wording.
- **Ground truth by construction:** each request is generated from a known *issue family*, such as `seal_leak_high_temp`. The correct matches are therefore known exactly, not labelled by hand afterwards. Vague requests are excluded from the expected matches, because a reviewer couldn't tell from their text what the issue was.
- **Hard cases on purpose:**
  - Test requests use different words: "seepage" for "leak", "casing" for "housing", "vendor" for "supplier".
  - Close families share part words: seal leak vs. seal swelling, and three cover families.
  - Both stop keyword search from winning on vocabulary alone. This is exactly the gap embedding search should close in Stage 2.
- **Templates, not an LLM, for the text:** reproducible, free and fully controlled ground truth. The trade-off is less natural text, which goes in the README as a limitation.
- **Realistic dirt in the data:**
  - near-duplicates (the same issue raised twice)
  - vague one-liners
  - missing fields
  - shared standard parts and a shared subassembly
  - a BOM cycle that imitates a data-migration error

  Each one tests a later stage.
- **Seeded and deterministic:** the same seed gives byte-identical files, and a test enforces it. Anyone can rebuild and check the dataset.

### Limitations
- The text comes from templates, so wording varies less than in real change requests.
- Each family has 4–15 requests. Real data is far more uneven: many rare issues and a few very common ones.
- Results on this data show that the method works, not how accurate it would be on real data.

### Open items
- [ ] Your review of the test-request matches and the scope of a match
- [x] Set git name and email (repo-local), first commit made
- [ ] At the start of Stage 2: check whether FAISS installs on Python 3.14, otherwise use 3.12
- [ ] Write a short README early, for the master's application due 2027-02-01
