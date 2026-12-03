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


def test_coc_then_dnd_priority_preserves_free_quota(scenario_factory):
    candidates = [scenario_factory(i, free=i >= 4) for i in range(1, 9)]
    for item in candidates:
        item.system = "CoC" if int(item.source_id) <= 3 else "D&D"
    candidates[-1].system = "Mothership"
    selected = select_scenarios(candidates, preferred_systems=["CoC", "D&D"])
    assert [item.system for item in selected] == ["CoC", "CoC", "CoC", "D&D", "D&D"]
    assert sum(item.is_free for item in selected) == 2


def test_source_preference_never_overrides_system_preference(scenario_factory):
    coc = scenario_factory(10, free=True)
    coc.system = "CoC"
    coc.source = "itch"
    dnd = scenario_factory(1, free=True)
    dnd.system = "D&D"
    dnd.source = "booth"
    selected = select_scenarios([dnd, coc], daily_count=1, min_free=1,
                                preferred_systems=["CoC", "D&D"], preferred_sources=["booth", "itch"])
    assert selected == [coc]

