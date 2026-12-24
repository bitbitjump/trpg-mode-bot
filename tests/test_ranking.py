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


def test_diversity_prefers_available_forum_systems_over_second_coc(scenario_factory):
    items = [scenario_factory(i, free=True) for i in range(1, 11)]
    for item in items:
        item.system = "CoC"
    for number, system in ((11, "D&D"), (12, "DX3"), (13, "Mothership")):
        item = scenario_factory(number, free=True)
        item.system = system
        items.append(item)
    selected = select_scenarios(items, daily_count=3, min_free=2, max_paid=1,
                                max_per_system=2, preferred_systems=["CoC", "D&D", "DX3"])
    assert [item.system for item in selected] == ["CoC", "D&D", "DX3"]


def test_coc_only_never_fills_three_slots(scenario_factory):
    items = [scenario_factory(i, free=True) for i in range(1, 20)]
    for item in items:
        item.system = "CoC"
    selected = select_scenarios(items, daily_count=3, min_free=2, max_paid=1, max_per_system=2)
    assert len(selected) == 2


def test_free_quota_overrides_system_variety_and_unknown_price_uses_paid_slot(scenario_factory):
    from trpg_bot.models import PriceType

    items = [scenario_factory(i, free=i <= 2) for i in range(1, 7)]
    for item in items[:2]:
        item.system = "CoC"
    for item, system in zip(items[2:], ("D&D", "DX3", "NC", "Cyberpunk")):
        item.system = system
    items[2].price_type = PriceType.UNKNOWN
    selected = select_scenarios(items, daily_count=3, min_free=2, max_paid=1,
                                max_per_system=2, preferred_systems=["CoC", "D&D", "DX3", "NC"])
    assert len(selected) == 3
    assert sum(item.is_free for item in selected) == 2
    assert [item.system for item in selected] == ["CoC", "CoC", "D&D"]


def test_multisystem_work_cannot_bypass_daily_cap(scenario_factory):
    mixed = scenario_factory(1, free=True)
    mixed.system = "CoC / D&D"
    dnd = scenario_factory(2, free=True)
    dnd.system = "D&D"
    selected = select_scenarios([mixed, dnd], daily_count=3, min_free=1, max_paid=1,
                                max_per_system=2, system_counts={"CoC": 2},
                                preferred_systems=["CoC", "D&D"])
    assert selected == [dnd]

