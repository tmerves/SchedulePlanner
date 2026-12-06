"""
Semester identity.

The registrar's schedule search names each semester by a file ID (0007, 0008, 0009, 0019, ...).
Those IDs are slots, not semesters: each one is reused for the same season of a later year
(0009 is Fall 2026 now and will hold Fall 2027 later). Sessions and cached catalogs are
therefore keyed by the semester itself, e.g. "2026-fall", and the file ID is only used to fetch.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from models.schema import Course

# Order of the seasons within one calendar year ("Winter 2027" is the January session)
SEASONS: Tuple[str, ...] = ("winter", "spring", "summer", "fall")
MAIN_SEASONS: Tuple[str, ...] = ("spring", "fall")

_LABEL_RE = re.compile(r"\b(winter|spring|summer|fall)\s+(\d{4})\b", re.IGNORECASE)
_KEY_RE = re.compile(r"^(\d{4})-(winter|spring|summer|fall)$")


@dataclass(frozen=True)
class Term:
    """One semester offered in the app."""
    key: str      # stable identity used for sessions and caches, e.g. "2026-fall"
    name: str     # label shown to users, e.g. "Fall 2026"
    file_id: str  # registrar file ID used to fetch subjects and courses, e.g. "0009"


def parse_label(label: str) -> Optional[Tuple[int, str]]:
    """(year, season) from a registrar label such as 'Fall 2026', or None if it has neither."""
    match = _LABEL_RE.search(label or "")
    if not match:
        return None
    return int(match.group(2)), match.group(1).lower()


def make_key(year: int, season: str) -> str:
    return f"{year}-{season}"


def parse_key(key: str) -> Optional[Tuple[int, str]]:
    """(year, season) from a key built by make_key, or None."""
    match = _KEY_RE.match(key or "")
    if not match:
        return None
    return int(match.group(1)), match.group(2)


def term_key_for(label: str, file_id: str) -> str:
    """Stable key for a registrar semester; labels without a season and year fall back to the file ID."""
    parsed = parse_label(label)
    if parsed is None:
        return f"file-{file_id}"
    return make_key(*parsed)


def chronological_position(key: str) -> Tuple[int, int, str]:
    """Sort key: year, then season. Keys that are not season keys sort last, by name."""
    parsed = parse_key(key)
    if parsed is None:
        return (10 ** 6, 0, key)
    year, season = parsed
    return (year, SEASONS.index(season), "")


def build_terms(semesters: Sequence[Dict[str, str]]) -> List[Term]:
    """
    Terms from the registrar's semester list ({"value": file ID, "name": label}), oldest first.
    If two file IDs carry the same semester, the first one listed wins.
    """
    terms: Dict[str, Term] = {}
    for sem in semesters:
        file_id = (sem.get("value") or "").strip()
        name = (sem.get("name") or "").strip()
        if not file_id:
            continue
        key = term_key_for(name, file_id)
        if key not in terms:
            terms[key] = Term(key=key, name=name or file_id, file_id=file_id)
    return sorted(terms.values(), key=lambda t: chronological_position(t.key))


def default_term(terms: Sequence[Term]) -> Optional[Term]:
    """
    The semester to open on: the latest published spring or fall, which is the one students are
    registering for. Falls back to the latest term of any kind.
    """
    if not terms:
        return None
    main = [t for t in terms if (parse_key(t.key) or (0, ""))[1] in MAIN_SEASONS]
    return (main or list(terms))[-1]


def legacy_aliases(terms: Sequence[Term]) -> Dict[str, str]:
    """
    File ID -> key, for sessions saved before semesters had stable keys. Those sessions are at
    most a few days old (inactive sessions are deleted), so the current slot assignment applies.
    """
    return {t.file_id: t.key for t in terms}


def retag_courses(courses: Sequence[Course], term_key: str) -> List[Course]:
    """Copies of the courses with the course and every section tagged as term_key."""
    tagged = []
    for course in courses:
        sections = [sec.model_copy(update={"term_code": term_key}) for sec in course.sections]
        tagged.append(course.model_copy(update={"term_code": term_key, "sections": sections}))
    return tagged
