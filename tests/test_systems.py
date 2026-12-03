import pytest

from trpg_bot.systems import identify_system


@pytest.mark.parametrize(("description", "tags", "expected"), [
    ("A scenario for Call of Cthulhu.", [], "CoC"),
    ("An adventure for D&D 5e.", [], "D&D"),
    ("A module compatible with the Mothership RPG.", [], "Mothership"),
    ("A dungeon for Cairn.", [], "Cairn"),
    ("A system-neutral adventure.", [], "System-neutral"),
    ("", ["call-of-cthulhu"], "CoC"),
    ("", ["dnd"], "D&D"),
    ("", ["dx3"], "DX3"),
    ("", ["cyberpunk-red"], "Cyberpunk"),
    ("", ["warhammer-40000"], "Warhammer 40K"),
    ("A cyberpunk setting.", ["cyberpunk"], None),
    ("Inspired by Call of Cthulhu.", [], None),
    ("An adventure for D&D-inspired games.", [], None),
    ("A scenario for Mothership and compatible with Cairn.", [], "Cairn / Mothership"),
    ("A short scenario compatible with Mörk Borg", [], "Mörk Borg"),
    ("An adventure for Challengers of Vanth!", ["MÖRK BORG"], "Challengers of Vanth / Mörk Borg"),
    ("Uno scenario per Crackbrain.", ["crackbrain"], "Crackbrain"),
    ("Unknown system, NC is a location.", [], None),
])
def test_identify_only_explicit_unambiguous_system(description, tags, expected):
    assert identify_system(description, tags) == expected
