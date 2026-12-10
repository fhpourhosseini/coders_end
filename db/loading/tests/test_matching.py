"""Layer-1 tests: the rules that decide which two records are the same human.
Cheap to run, and the only place a threshold change is allowed to show up."""

from __future__ import annotations

from etl import matching


def rec(source: str, ident: str, **fields: object) -> dict[str, object]:
    return {
        "source": source,
        "id": ident,
        "updated_at": "2026-12-08T00:00:00+00:00",
        **fields,
    }


def test_same_email_is_an_exact_match() -> None:
    left = rec("source_a", "1", email="ada@x.example")
    right = rec("source_b", "2", email="ada@x.example")
    assert matching.score(left, right) == 1.0


def test_name_case_and_spacing_do_not_block_a_match() -> None:
    left = rec("source_a", "1", name="Ada Lovelace", email="ada@analytical.example")
    right = rec("source_b", "2", name="ada   LOVELACE")
    groups = matching.cluster([left, right])
    assert len(groups) == 1
    assert len(groups[0]) == 2


def test_two_different_corporate_domains_veto_a_name_match() -> None:
    left = rec("source_a", "1", name="John Smith", email="john@acme.example")
    right = rec("source_b", "2", name="John Smith", email="john@globex.example")
    assert matching.score(left, right) < matching.THRESHOLD
    assert len(matching.cluster([left, right])) == 2


def test_clusters_are_transitive() -> None:
    records = [
        rec("source_a", "1", name="Ada Lovelace"),
        rec("source_b", "2", name="Ada Lovelace"),
        rec("source_b", "3", name="Ada  lovelace"),
    ]
    groups = matching.cluster(records)
    assert len(groups) == 1
    assert len(groups[0]) == 3


def test_input_order_never_changes_the_result() -> None:
    records = [
        rec("source_a", "1", name="Ada Lovelace", email="ada@analytical.example"),
        rec("source_b", "2", name="ada lovelace"),
        rec("source_a", "3", name="Alan Turing", email="alan@bletchley.example"),
        rec("source_b", "4", name="Katherine Johnson"),
    ]

    def shape(groups: list[list[dict[str, object]]]) -> list[list[tuple[str, str]]]:
        return sorted(
            sorted((str(r["source"]), str(r["id"])) for r in group) for group in groups
        )

    assert shape(matching.cluster(records)) == shape(matching.cluster(list(reversed(records))))


def test_entity_id_is_stable_for_the_same_members() -> None:
    left = [rec("source_a", "1"), rec("source_b", "2")]
    right = [rec("source_b", "2"), rec("source_a", "1")]
    assert matching.entity_id(left) == matching.entity_id(right)
