from trpg_bot.ranking import select_scenarios


def test_selects_five_with_at_least_two_free_and_at_most_three_paid(scenario_factory):
    candidates = [
        scenario_factory(1),
        scenario_factory(2),
        scenario_factory(3),
        scenario_factory(4, free=True),
        scenario_factory(5, free=True),
        scenario_factory(6, free=True),
    ]
    selected = select_scenarios(candidates)
    assert len(selected) == 5
    assert sum(item.is_free for item in selected) >= 2
    assert sum(not item.is_free for item in selected) <= 3


def test_all_free_is_allowed(scenario_factory):
    selected = select_scenarios([scenario_factory(i, free=True) for i in range(1, 8)])
    assert len(selected) == 5
    assert all(item.is_free for item in selected)


def test_insufficient_free_does_not_fill_to_five_with_paid(scenario_factory):
    candidates = [scenario_factory(1, free=True)] + [scenario_factory(i) for i in range(2, 9)]
    selected = select_scenarios(candidates)
    assert len(selected) == 4
    assert sum(item.is_free for item in selected) == 1
    assert sum(not item.is_free for item in selected) == 3

