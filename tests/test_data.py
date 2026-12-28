"""Checks on the synthetic dataset. The generator runs into a temp folder once per test session."""
import filecmp
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts" / "generate_data.py"
FILES = ["parts.csv", "bom.csv", "change_requests.csv", "cr_labels.csv", "test_requests.csv"]


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("data")
    subprocess.run([sys.executable, str(GENERATOR), "--out", str(out)], check=True, capture_output=True)
    return out


def load(data_dir, name):
    return pd.read_csv(data_dir / name, dtype=str)  # keep IDs as text


def has_cycle(bom):
    children = bom.groupby("parent_id")["child_id"].apply(list).to_dict()
    state = {}  # 1 = on the current path, 2 = fully explored

    def visit(node):
        state[node] = 1
        for child in children.get(node, []):
            if state.get(child) == 1:
                return True
            if child not in state and visit(child):
                return True
        state[node] = 2
        return False

    return any(node not in state and visit(node) for node in children)


def test_committed_data_matches_generator(data_dir):
    for name in FILES:
        assert filecmp.cmp(data_dir / name, ROOT / "data" / name, shallow=False), \
            f"data/{name} is stale; rerun scripts/generate_data.py"


def test_ids_are_unique(data_dir):
    assert load(data_dir, "parts.csv")["part_id"].is_unique
    assert load(data_dir, "change_requests.csv")["cr_id"].is_unique
    assert load(data_dir, "test_requests.csv")["tr_id"].is_unique


def test_bom_links_point_to_real_parts(data_dir):
    part_ids = set(load(data_dir, "parts.csv")["part_id"])
    bom = load(data_dir, "bom.csv")
    assert set(bom["parent_id"]) <= part_ids
    assert set(bom["child_id"]) <= part_ids


def test_components_have_no_children(data_dir):
    parts = load(data_dir, "parts.csv")
    components = set(parts.loc[parts["type"] == "component", "part_id"])
    assert not components & set(load(data_dir, "bom.csv")["parent_id"])


def test_bom_has_shared_parts(data_dir):
    parents_per_child = load(data_dir, "bom.csv").groupby("child_id")["parent_id"].nunique()
    assert (parents_per_child > 1).sum() >= 10


def test_bom_has_a_cycle(data_dir):
    assert has_cycle(load(data_dir, "bom.csv"))


def test_bom_has_five_levels(data_dir):
    parts = load(data_dir, "parts.csv")
    bom = load(data_dir, "bom.csv")
    children = bom.groupby("parent_id")["child_id"].apply(list).to_dict()
    level = list(parts.loc[parts["type"] == "product", "part_id"])
    seen, depth = set(level), 1
    while True:
        level = [c for p in level for c in children.get(p, []) if c not in seen]
        if not level:
            break
        seen.update(level)
        depth += 1
    assert depth >= 5


def test_change_requests_are_messy(data_dir):
    crs = load(data_dir, "change_requests.csv")
    labels = load(data_dir, "cr_labels.csv")
    assert len(crs) == 300
    assert crs["part_id"].isna().sum() > 0
    assert crs["reason"].isna().sum() > 0
    assert (labels["is_vague"] == "True").sum() == 30
    assert labels["duplicate_of"].notna().sum() == 30


def test_change_request_parts_exist(data_dir):
    parts = load(data_dir, "parts.csv")
    components = set(parts.loc[parts["type"] == "component", "part_id"])
    assert set(load(data_dir, "change_requests.csv")["part_id"].dropna()) <= components


def test_test_requests_are_kept_out_of_index(data_dir):
    crs = load(data_dir, "change_requests.csv")
    tests = load(data_dir, "test_requests.csv")
    assert len(tests) == 30
    assert not set(tests["tr_id"]) & set(crs["cr_id"])
    assert not set(tests["title"]) & set(crs["title"])
    assert not set(tests["description"]) & set(crs["description"].dropna())


def test_expected_matches_are_valid(data_dir):
    labels = load(data_dir, "cr_labels.csv").set_index("cr_id")
    for _, row in load(data_dir, "test_requests.csv").iterrows():
        matches = row["expected_matches"].split(";")
        assert matches, row["tr_id"]
        assert set(matches) <= set(labels.index), row["tr_id"]
        assert (labels.loc[matches, "is_vague"] == "False").all(), row["tr_id"]
        assert (labels.loc[matches, "family"] == row["family"]).all(), row["tr_id"]
