from datetime import timedelta
from uuid import uuid4

import pytest

from app.audit.hash_chain import START, ChainEnd, check_chain, link_events
from app.core.audit import new_audit_event


def make_chain(length=5):
    events = [
        new_audit_event("task.created", actor_id=uuid4(), trace_id="t", details={"number": n})
        for n in range(length)
    ]
    return link_events(events, START)


def check(events, **options):
    return check_chain(events, unprotected=0, **options)


def rebuild(events):
    """What someone does who knows how the chain works: calculate every hash again."""
    return link_events(events, START)


def test_a_good_chain_passes():
    chain = make_chain()
    result = check(chain)

    assert (result.ok, result.checked, result.problem) == (True, 5, None)
    assert (result.last_sequence, result.last_hash) == (5, chain[-1].event_hash)
    assert [event.sequence for event in chain] == [1, 2, 3, 4, 5]


def test_an_empty_chain_passes():
    result = check([])

    assert (result.ok, result.checked, result.last_hash) == (True, 0, None)


def test_a_chain_can_be_continued_later():
    first = make_chain(2)
    more = new_audit_event("task.failed", actor_id=None, trace_id="t", details={})
    second = link_events([more], ChainEnd(2, first[-1].event_hash))

    assert check(first + second).ok


@pytest.mark.parametrize(
    "change",
    [
        {"details": {"number": 99}},
        {"event_type": "task.failed"},
        {"actor_id": None},
        {"actor_id": uuid4()},
        {"task_id": uuid4()},
        {"document_id": uuid4()},
        {"trace_id": "other"},
        {"id": uuid4()},
        {"created_at": make_chain(1)[0].created_at + timedelta(microseconds=1)},
        {"previous_hash": "1" * 64},
        {"event_hash": "1" * 64},
        {"event_hash": None},
    ],
    ids=lambda change: next(iter(change)),
)
def test_every_changed_field_is_noticed(change):
    chain = make_chain()
    chain[2] = chain[2].model_copy(update=change)
    result = check(chain)

    assert not result.ok
    assert result.checked == 2
    assert (result.problem.kind, result.problem.sequence) == ("event_changed", 3)


def test_a_changed_event_with_a_new_hash_breaks_the_next_link():
    chain = make_chain()
    changed = chain[2].model_copy(update={"details": {"number": 99}})
    chain[2] = link_events([changed], ChainEnd(2, chain[1].event_hash))[0]

    problem = check(chain).problem
    assert (problem.kind, problem.sequence) == ("link_broken", 4)


@pytest.mark.parametrize("position", [0, 2])
def test_a_removed_event_is_noticed(position):
    chain = make_chain()
    del chain[position]

    problem = check(chain).problem
    assert (problem.kind, problem.sequence) == ("event_missing", position + 1)


def test_swapped_events_are_noticed():
    chain = make_chain()
    chain[1], chain[2] = (
        chain[2].model_copy(update={"sequence": 2}),
        chain[1].model_copy(update={"sequence": 3}),
    )

    assert not check(chain).ok


def test_a_known_hash_shows_that_the_newest_events_were_removed():
    chain = make_chain()
    written_down = chain[-1].event_hash

    assert check(chain, known_hash=written_down).ok
    assert check(chain[:3]).ok  # without it, nobody can see this
    assert check(chain[:3], known_hash=written_down).problem.kind == "known_hash_missing"


def test_a_known_hash_shows_that_the_whole_chain_was_replaced():
    chain = make_chain()
    written_down = chain[-1].event_hash
    chain[2] = chain[2].model_copy(update={"details": {"number": 99}})

    assert check(rebuild(chain)).ok  # without it, nobody can see this
    assert check(rebuild(chain), known_hash=written_down).problem.kind == "known_hash_missing"
