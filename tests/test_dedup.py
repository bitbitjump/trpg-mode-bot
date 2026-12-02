from trpg_bot.dedup import deduplicate, scenario_keys


def test_deduplicates_tracking_urls_and_normalized_work(scenario_factory):
    first = scenario_factory(1, title="夜之屋", author="Alice")
    second = scenario_factory(2, title=" 夜之屋！ ", author="ALICE")
    second.canonical_url = "https://example.com/scenarios/1?utm_source=x"
    assert deduplicate([first, second], set()) == [first]


def test_history_keys_prevent_repeat(scenario_factory):
    item = scenario_factory(1)
    assert deduplicate([item], scenario_keys(item)) == []

