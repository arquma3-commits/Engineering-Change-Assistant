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
- [x] Test-request matches reviewed by Arqum (2026-12-28); scope stays "same issue, any part of the same category"
- [x] Set git name and email (repo-local), first commit made
- [x] FAISS installs on Python 3.14 (checked at the start of Stage 2)
- [ ] Write a short README early, for the master's application due 2027-02-01

---

## Stage 2: Search (2026-12-28)

### Plan (approved)
Clean the text, build keyword search (BM25) as a baseline, then embedding search (local model + FAISS). Give both the same interface. The full hit-rate evaluation waits for Stage 5.

### What was built
| File | Contents |
|---|---|
| `src/eca/text.py` | `clean()`: removes part numbers and extra spaces, used for embeddings. `tokenize()`: lowercase words without punctuation or stopwords, used for BM25 |
| `src/eca/search.py` | `KeywordSearch` (BM25) and `EmbeddingSearch` (MiniLM + FAISS), both with `search(query, k)` returning `(cr_id, score)` pairs |
| `scripts/search.py` | Shows the top results from both methods side by side |
| `tests/test_search.py` | 10 tests for cleaning, both search methods and real-data properties |
| `pyproject.toml` | Makes `src/eca` an installable package (`pip install -e .`) |

New libraries: `rank-bm25`, `faiss-cpu` 1.16, `sentence-transformers` 6.3 (brings `torch` 2.16 CPU). They all work on Python 3.14. The model (`all-MiniLM-L6-v2`, about 90 MB) downloads once from Hugging Face on first use.

### How to run
```
.venv\Scripts\pip install -r requirements.txt      # only once
.venv\Scripts\python scripts\search.py "rust on pump casing"
.venv\Scripts\python -m pytest -q
```

### Test results (measured)
21 passed, 0 failed (11 data + 10 search), in about 12 seconds.

### Spot check (3 made-up queries, deliberately not from the test set)
| Query | Keyword search (BM25) | Embedding search |
|---|---|---|
| "gasket leaking at pipe joint" | 5/5 flange-leak requests | 4/5 flange-leak requests, plus the vague "Gasket issue" at rank 2 |
| "rust on pump casing" | 0/5: all *Pump Shaft* requests (tolerance, wear), matched on the part-name word "pump" | 4/5 corrosion requests, on housings |
| "processor obsolete, need new chip" | 0/5: bearing-discontinued requests, matched on "obsolete" and "need" | 4/5 microcontroller end-of-life requests |

These are only 3 examples, not a measurement. Stage 5 measures the top-5 hit rate on all 30 test requests.

### What to check
1. Run `scripts/search.py` with your own wording, the way a PLM user would type a request. See where each method wins and where it fails.
2. Look for cases where a vague request ("Gasket issue") ranks high. Should vague requests be shown with a warning, ranked lower, or left as they are? This is a decision for Stage 4.

### Design choices to defend in interviews
- **Why a keyword baseline first:** without a simple baseline, there's no way to tell whether embeddings add anything. BM25 is the standard keyword ranking method (Elasticsearch's default). It's strong when the same words are used, and it's fast and easy to explain.
- **How BM25 scores:** shared words count more when they're rare in the collection (IDF). Repeating a word gives diminishing returns, and long documents are adjusted for. Its weakness is shown above: no shared word, no match ("rust" vs. "corrosion"), and shared but unimportant words such as part-name words cause false matches.
- **What an embedding is:** a model maps each text to a vector of 384 numbers, so that texts with similar meaning end up close together. The similarity measure is cosine similarity, the angle between vectors. Vectors are normalised, so a plain inner product equals cosine similarity.
- **Why a local model:** reproducible, free, offline, and no company data leaves the machine, which matters for PLM data. The trade-off is lower quality than large API embedding models, which would be an easy upgrade behind the same interface.
- **Why the exact FAISS index (`IndexFlatIP`):** with 300 requests, exact search takes well under a millisecond. Approximate indexes (IVF, HNSW) trade some accuracy for speed and only pay off at roughly millions of vectors. The right index depends on the data size.
- **Different cleaning for each method:** BM25 needs bare words, so it gets lowercasing, stopword removal and no punctuation. Embedding models read whole sentences, where small words carry meaning ("not leaking"), so they only get part numbers removed.
- **Why part numbers are removed:** a similar issue on *another* part of the same kind is a useful match. Part numbers would push results towards one exact part. Stage 3 uses the part number separately, for BOM impact tracing.
- **Only title and description are searched:** that's what's known when a request is raised. Outcomes are shown with results and used in Stage 4, but searching them would compare a new request with information it can never have.
- **Same interface for both methods:** Stage 4 can switch between them, and Stage 5 evaluates both with the same code.
- **No tuning on the test set:** the spot checks use made-up queries. Tuning on the 30 test requests would make Stage 5 results look better than they are (another form of data leakage).

### Limitations
- MiniLM is a small, general-purpose English model. It doesn't know PLM terms such as "8D", "PPAP" or "find number" well.
- Vague requests can rank high, because short texts sit close to many queries.
- Embedding search always returns k results, even if none are really similar. There's no "no good match" threshold yet.
- Scores aren't comparable between the two methods (BM25 is unbounded, cosine runs from −1 to 1).

### Open items
- [ ] Decide how to handle vague requests in results (Stage 4)
- [ ] Consider a minimum similarity score below which the screen says "no similar change found" (Stage 4 or 5)
- [ ] Later option: combine both methods ("hybrid search") if Stage 5 shows each wins on different queries

---

## Stage 3: Impact tracing (2026-12-30)

### Plan (approved)
Given a part, list every assembly and product that uses it, directly or indirectly (a multi-level where-used). Handle shared parts and BOM loops. The impact comes from code, not from the LLM.

### What was built
| File | Contents |
|---|---|
| `src/eca/bom.py` | `Bom.load()` and `where_used(part_id)`, which returns an `Impact` with the affected parts (ID, name, type, lifecycle state, level, shortest path) and warnings. `find_cycles()` finds BOM loops |
| `scripts/impact.py` | Prints affected assemblies by level, affected products with paths, and warnings |
| `tests/test_bom.py` | 11 tests: 9 on small hand-made BOMs, 2 on real data |

### How to run
```
.venv\Scripts\python scripts\impact.py PRT-1044
.venv\Scripts\python -m pytest -q
```

### Test results (measured)
32 passed, 0 failed (11 data + 10 search + 11 BOM).

### Bug found and fixed during this stage
The first version stopped endless loops with a visited set only. On real data, a change to `PRT-1044 Power PCB` then listed 6 affected assemblies instead of 4. The walk had followed the faulty loop link `PRT-1109 → PRT-1103` once, which made `PRT-1109` and `PRT-1104` look like parents of the control unit.
- **Fix:** while searching for loops (starting from the top-level parts), find the link that points back *up* the BOM and skip it during the walk. The warning names that link.
- **Regression test:** `test_cycle_link_is_not_followed`. The real-data test also now checks the exact count (7 affected parts for a Control Board component).
- **Lesson worth telling in interviews:** "the code doesn't hang" isn't the same as "the result is right". Checking the output against what I knew about the BOM caught it.

### Example output (after the fix)
```
Changed part: PRT-1044  Power PCB PC-001

Affected assemblies (4)
  level 1  PRT-1043  Control Board Assembly
  level 2  PRT-1103  Control Unit Assembly CP-200
  level 2  PRT-1228  Control Unit Assembly BC-50
  level 2  PRT-1355  Control Unit Assembly AC-75

Affected products (3)
  PRT-1049  Centrifugal Pump CP-200
    path: PRT-1044 -> PRT-1043 -> PRT-1103 -> PRT-1049
  PRT-1147  Belt Conveyor BC-50
    path: PRT-1044 -> PRT-1043 -> PRT-1228 -> PRT-1147
  PRT-1266  Air Compressor AC-75
    path: PRT-1044 -> PRT-1043 -> PRT-1355 -> PRT-1266

WARNING: BOM loop: PRT-1103 -> PRT-1104 -> PRT-1109 -> PRT-1103 (each part lists the next one as a child). The link PRT-1109 -> PRT-1103 points back up the BOM and was ignored.
```

### What to check
1. Run `scripts/impact.py` on a few parts (IDs are in `data/parts.csv`). Does the output read like a where-used report you'd trust in Teamcenter?
2. The warning wording: is it clear enough for a PLM user?

### Design choices to defend in interviews
- **Impact comes from data, not the LLM:** which assemblies are affected is a fact in the BOM, so it's calculated by testable code. The LLM in Stage 4 only summarises it. Letting a language model guess would invite made-up answers.
- **Breadth-first search (BFS):** it visits parents level by level, so the first time an assembly is reached is its shortest level and shortest path. Each part and link is handled at most once, so the work grows linearly with BOM size.
- **Shared parts:** every parent branch is followed. A part reached by several routes is listed once, at its shortest level.
- **Loops are errors, so they're reported, not hidden:** a visited set guarantees the walk ends. Skipping the link that points back up guarantees the *result* is right. The warning tells the user the data needs fixing.
- **Which link in a loop is "wrong"?** Searching down from the products, the link that returns to a part already on the current path is the one pointing back up. That's the usual signature of a migration error. It's a convention, so the warning names the link and a person can check it.
- **No graph library:** the walk is about 20 lines of plain Python, easy to read and test. `networkx` would make sense for larger graph analysis (the later "graph view").

### Limitations
- No quantity roll-up yet ("how many of this part go into one pump").
- Only one path per product is shown (the shortest), even if the part reaches a product by several routes.
- No effectivity, revisions or variants. Real Teamcenter BOMs have revision rules and options that change the where-used result.

### Open items
- [ ] Stage 4: requests without `part_id` (18) should show "no part given, impact unknown", not a guess
- [ ] Optional: quantity roll-up per product (skip ignored loop links)

---

## Stage 4: Summary and screen (in progress, 2026-12-30)

### Plan (approved)
An LLM summary of similar changes and risks, where every statement cites its sources and the citations are checked in code. A Streamlit page with a request box, matches, affected parts and the summary. Build everything that doesn't need an API key first, then connect the real LLM once the key is in `.env`.

### Decisions made before building
- **Use an LLM API rather than a local model:** about 2–5 cents per summary, so the whole project stays under $5 with a spending limit. The citation quality is much better than small local models, and it matches `CLAUDE.md`. The LLM call sits in one function, so a local model could replace it later.
- **Model:** Claude Opus 5.5 (`claude-opus-5-5`), $4 per million input tokens and $20 per million output tokens. Effort is set to `medium`.
- **Safety fallback:** the `fallbacks: "default"` setting is turned on, so if a safety check wrongly declines a request, the API retries on a suitable model instead of failing.

### What was built
| File | Contents |
|---|---|
| `src/eca/summary.py` | `build_prompt()`, `summarize()` (the LLM call with structured output), `check_items()` (citation check), `is_low_detail()`, and cost per summary |
| `app.py` | Streamlit page: request form with a searchable part picker (type a name or ID), search method toggle, top-5 matches with score, status, outcome and a "low detail" flag, where-used with loop warnings, and a summary button with cited IDs and cost |
| `tests/test_summary.py` | 11 tests with a fake LLM client, plus 1 opt-in live test |
| `tests/test_app.py` | 3 page smoke tests via Streamlit's `AppTest` (no browser, no API key) |

New libraries: `anthropic`, `streamlit`, `python-dotenv`.

### How to run
```
.venv\Scripts\python -m streamlit run app.py
.venv\Scripts\python -m pytest -q
```
For the summary, create `.env` with `ANTHROPIC_API_KEY=...`. Without it, the page works and shows a hint in place of the summary. The live API test only runs when asked: `set RUN_LIVE_TESTS=1` before pytest.

### Test results (measured)
46 passed, 1 skipped (the live test), 0 failed. That's 11 data + 10 search + 11 BOM + 11 summary + 3 page.
**Not yet tested:** the real LLM call. It's waiting for the API key.

### "Low detail" rule (measured against the labels)
A match is flagged "low detail" when its description has fewer than 6 meaningful words (after removing stopwords and part numbers). The labels in `cr_labels.csv` were used only to *measure* the rule, never as its input:

| Rule | Vague requests caught (of 30) | False alarms (of 270) |
|---|---|---|
| fewer than 5 words | 17 | 0 |
| **fewer than 6 words (chosen)** | **22** | **1** |
| fewer than 7 words | 29 | 20 |

The chosen rule misses 8 vague requests whose description sounds specific but isn't ("Please check Drive Shaft. Problem reported by customer."). Catching those would need more than word counting.

### What to check
1. Run the page and try a few requests with and without a part ID. Switch between embedding and keyword search.
2. Once the key is in `.env`, generate a few summaries. Are the statements useful to an engineer? Do the citations point to the right requests?

### Design choices to defend in interviews
- **Grounding:** the LLM only sees the request, the 5 matches and the BOM impact. It's told to use nothing else.
- **Structured output plus a check in code:** the API must return JSON in a fixed shape where every statement has `cited_ids`. The code then checks each citation against the IDs actually sent. Missing or unknown citations are shown as "unsupported", not as fact. "I don't trust the model to cite correctly; I make the format strict and verify it."
- **`BOM` as a citation:** statements based on the where-used result cite `BOM`, so every statement has a traceable source, not just the ones based on past requests.
- **Prompt injection:** request texts are wrapped in tags and the system prompt says they're data, not instructions. This reduces the risk but doesn't remove it; it's listed as a limitation.
- **Impact is never guessed:** with no part ID, the page and the prompt both say "impact unknown".
- **Cost control:** the summary runs only on a button press, and each summary shows its token count and cost. The spending limit is set in the provider console.
- **Testing without the network:** a fake client stands in for the API in tests. They're free, fast and repeatable, and they check what is *sent* (model, schema, content) as well as how the response is handled.
- **A simple, measured rule for low detail:** a word count with a cut-off chosen by measurement, and its misses written down.

### Change after first use
The part field first accepted only part IDs, which isn't how users search. It's now a searchable dropdown: type part of a name ("pump casing") or an ID and pick from the list. This also rules out mistyped IDs and shows the part name right away, so a part that doesn't fit the description is easier to notice.

### Limitations
- The real LLM call isn't tested yet (no key).
- The tag-based prompt-injection defence can be bypassed by text that contains the closing tag.
- The low-detail rule misses about a quarter of vague requests.
- Embedding search always returns 5 matches, even weak ones. The "no similar change" threshold is still open (Stage 5).

### Open items
- [ ] Arqum: create a personal Anthropic account, set a spending limit, and put the key in `.env`
- [ ] Run real summaries, check them by hand, and record the measured cost per summary
- [ ] Mark Stage 4 complete in this log
