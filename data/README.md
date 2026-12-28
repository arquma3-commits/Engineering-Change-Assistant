# Data

All data is synthetic, made by `scripts/generate_data.py` (seed 42). Product names, part names and suppliers are fictional.

| File | Contents |
|---|---|
| `parts.csv` | About 390 parts: 3 products, about 85 assemblies, about 300 components. `category` is the part classification. |
| `bom.csv` | Parent–child links with quantity and find number. Five levels: product → assembly → subassembly → module → component. |
| `change_requests.csv` | 300 past change requests. **This is the search index.** |
| `cr_labels.csv` | Ground truth for each request: issue family, vague flag, duplicate original. Used only for evaluation and review. |
| `test_requests.csv` | 30 new requests with `expected_matches`. **Never indexed.** `family` and `expected_matches` are answers, not inputs. |

## Intentional problems in the data
- **Shared parts:** standard parts (bearings, seals, fasteners, springs, sensors, gaskets) are used in many assemblies. `Control Board Assembly` is used in all three products.
- **One BOM cycle:** a module lists its own top-level assembly as a child (the link with `find_number` 999). It imitates a data-migration error.
- **30 near-duplicates:** the same issue on the same part, raised again 3–90 days later with different wording.
- **30 vague requests**, such as "Check <part name>" or "Bracket issue". They are excluded from expected matches.
- **Missing fields:** about 7% have no `part_id`, about 6% no `reason`, about 4% no `priority`. A few vague requests have no description.

## How expected matches are defined
Each non-vague request comes from one of 35 issue families, such as `seal_leak_high_temp`. A test request's expected matches are all non-vague past requests from the same family, on any part of that category. Test requests are worded differently on purpose ("fluid seepage from O-ring when hot" vs. "seal leaking at high temperature").

Some families are deliberately close to each other, for example two seal families and three cover families. That makes it harder for search to rely on the part name alone.
