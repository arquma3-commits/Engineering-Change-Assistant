"""Tests for impact tracing. Small hand-made BOMs test one case each; real-data tests check
the shared Control Board Assembly and the deliberate loop."""
import pandas as pd
import pytest

from eca.bom import Bom


def make_bom(edges, products=(), extra_parts=()):
    ids = sorted({p for edge in edges for p in edge} | set(extra_parts))
    parts = pd.DataFrame({
        "part_id": ids,
        "name": [f"Part {i}" for i in ids],
        "type": ["product" if i in products else "assembly" for i in ids],
        "lifecycle_state": "Released",
    })
    return Bom(parts, pd.DataFrame(edges, columns=["parent_id", "child_id"]))


def ids(impact):
    return [a.part_id for a in impact.affected]


# --- Small BOMs ---

def test_chain():
    impact = make_bom([("P", "A"), ("A", "B"), ("B", "C")], products={"P"}).where_used("C")
    assert ids(impact) == ["B", "A", "P"]
    assert [a.level for a in impact.affected] == [1, 2, 3]
    assert impact.products[0].path == ["C", "B", "A", "P"]
    assert impact.warnings == []


def test_shared_part_is_listed_once():
    # Diamond: C is used in A and B, which are both in P.
    impact = make_bom([("P", "A"), ("P", "B"), ("A", "C"), ("B", "C")], products={"P"}).where_used("C")
    assert ids(impact) == ["A", "B", "P"]
    assert impact.affected[-1].level == 2


def test_part_in_two_products():
    impact = make_bom([("P1", "A"), ("P2", "A"), ("A", "C")], products={"P1", "P2"}).where_used("C")
    assert [p.part_id for p in impact.products] == ["P1", "P2"]


def test_cycle_ends_and_warns():
    # B wrongly lists its own parent A as a child.
    bom = make_bom([("P", "A"), ("A", "B"), ("B", "A"), ("B", "C")], products={"P"})
    impact = bom.where_used("C")
    assert ids(impact) == ["B", "A", "P"]
    assert len(impact.warnings) == 1
    assert "A -> B -> A" in impact.warnings[0]


def test_cycle_link_is_not_followed():
    # X is used in A only. B is below A; its faulty link back to A must not make B "affected".
    bom = make_bom([("P", "A"), ("A", "B"), ("B", "A"), ("A", "X")], products={"P"})
    impact = bom.where_used("X")
    assert ids(impact) == ["A", "P"]
    assert "B -> A points back up" in impact.warnings[0]


def test_cycle_warning_only_for_affected_parts():
    bom = make_bom([("P", "A"), ("A", "B"), ("B", "A"), ("P", "D"), ("D", "E")], products={"P"})
    assert bom.where_used("E").warnings == []


def test_unknown_part():
    with pytest.raises(KeyError):
        make_bom([("P", "A")]).where_used("NOPE")


def test_top_level_product_has_no_parents():
    assert make_bom([("P", "A")], products={"P"}).where_used("P").affected == []


def test_part_without_parents():
    assert make_bom([("P", "A")], extra_parts={"X"}).where_used("X").affected == []


# --- Real data ---

@pytest.fixture(scope="module")
def real_bom():
    return Bom.load()


def test_control_board_component_affects_all_products(real_bom):
    parts = real_bom.parts
    board = parts.index[parts["name"] == "Control Board Assembly"][0]
    component = next(c for c in real_bom.children[board] if parts.at[c, "type"] == "component")
    impact = real_bom.where_used(component)
    assert len(impact.products) == 3
    # Only the board, the three control units and the three products: nothing via the loop.
    assert len(impact.affected) == 7


def test_real_cycle_is_found_and_handled(real_bom):
    assert len(real_bom.cycles) == 1
    parts = real_bom.parts
    below_cycle = next(c for node in real_bom.cycles[0] for c in real_bom.children[node]
                       if parts.at[c, "type"] == "component")
    impact = real_bom.where_used(below_cycle)
    assert len(impact.warnings) == 1
    assert len(ids(impact)) == len(set(ids(impact)))
    assert len(impact.products) >= 1
