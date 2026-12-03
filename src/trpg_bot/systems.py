"""Conservative system identification from explicit public source evidence."""

import re
import unicodedata


SYSTEM_ALIASES = {
    "D&D": ("D&D", "DnD", "Dungeons & Dragons", "Dungeons and Dragons"),
    "CoC": ("CoC", "Call of Cthulhu"),
    "DX3": ("DX3", "Double Cross 3rd"),
    "Cyberpunk": ("Cyberpunk RED", "Cyberpunk 2020"),
    "NC": ("NC",),
    "Warhammer 40K": ("Warhammer 40K", "Warhammer 40,000"),
    "Mothership": ("Mothership",),
    "Cairn": ("Cairn",),
    "Mausritter": ("Mausritter",),
    "Shadowdark": ("Shadowdark",),
    "Troika": ("Troika",),
    "Into the Odd": ("Into the Odd",),
    "Mörk Borg": ("Mörk Borg", "Mork Borg"),
    "Challengers of Vanth": ("Challengers of Vanth",),
    "Crackbrain": ("Crackbrain",),
    "System-neutral": ("System neutral", "System agnostic"),
}


def _key(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def identify_system(description: str, tags: list[str]) -> str | None:
    matches = set()
    keys = {_key(tag) for tag in tags}
    for system, aliases in SYSTEM_ALIASES.items():
        if any(_key(alias) in keys for alias in aliases):
            matches.add(system)
        for alias in aliases:
            # Short codes are accepted as exact source tags only, never incidental prose.
            if alias in {"NC", "CoC", "DX3", "DnD"}:
                continue
            name = re.escape(alias).replace(r"\ ", r"[\s-]+")
            if re.search(
                rf"\b(?:for|compatible with|using)\s+(?:the\s+)?{name}"
                rf"(?![\w]|[-\s]+(?:inspired|like))",
                description, re.IGNORECASE,
            ):
                matches.add(system)
        if system == "System-neutral" and re.search(
            r"\bsystem[- ](?:neutral|agnostic)\b", description, re.IGNORECASE
        ):
            matches.add(system)
    return " / ".join(sorted(matches)) if matches else None
