from core.terms import (
    Term,
    build_terms,
    default_term,
    legacy_aliases,
    parse_label,
    retag_courses,
    term_key_for,
)
from models.schema import Course, Section

# The registrar's list as of December 2026, in the order it is published
REGISTRAR = [
    {"value": "0007", "name": "Spring 2027"},
    {"value": "0008", "name": "Summer 2026"},
    {"value": "0009", "name": "Fall 2026"},
    {"value": "0019", "name": "Winter 2027"},
]


def test_parse_label():
    assert parse_label("Fall 2026") == (2026, "fall")
    assert parse_label("winter 2027 session") == (2027, "winter")
    assert parse_label("Intersession") is None


def test_term_key_falls_back_to_file_id():
    assert term_key_for("Spring 2027", "0007") == "2027-spring"
    assert term_key_for("Special Session", "0042") == "file-0042"


def test_build_terms_sorts_chronologically():
    terms = build_terms(REGISTRAR)
    assert [t.key for t in terms] == ["2026-summer", "2026-fall", "2027-winter", "2027-spring"]
    assert terms[1] == Term(key="2026-fall", name="Fall 2026", file_id="0009")


def test_build_terms_skips_duplicates_and_blank_ids():
    terms = build_terms(REGISTRAR + [{"value": "0099", "name": "Fall 2026"}, {"value": "", "name": "x"}])
    assert len(terms) == 4
    assert next(t for t in terms if t.key == "2026-fall").file_id == "0009"


def test_default_term_is_latest_spring_or_fall():
    assert default_term(build_terms(REGISTRAR)).key == "2027-spring"
    assert default_term(build_terms([{"value": "0019", "name": "Winter 2027"}])).key == "2027-winter"
    assert default_term([]) is None


def test_legacy_aliases():
    assert legacy_aliases(build_terms(REGISTRAR)) == {
        "0007": "2027-spring", "0008": "2026-summer", "0009": "2026-fall", "0019": "2027-winter",
    }


def test_retag_courses_copies():
    course = Course(course_id="CS101", title="t", subject="CS", term_code="0009", sections=[
        Section(section_id="1", course_id="CS101", instructor="X", meeting_times=[], term_code="0009"),
    ])
    tagged = retag_courses([course], "2026-fall")
    assert tagged[0].term_code == "2026-fall"
    assert tagged[0].sections[0].term_code == "2026-fall"
    assert course.term_code == "0009" and course.sections[0].term_code == "0009"
