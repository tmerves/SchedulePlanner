from core.terms import (
    add_projected_terms,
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


def test_projected_terms_cover_the_next_year():
    terms = add_projected_terms(build_terms(REGISTRAR))
    assert [t.key for t in terms] == [
        "2026-summer", "2026-fall", "2027-winter", "2027-spring",
        "2027-summer-projected", "2027-fall-projected", "2028-winter-projected", "2028-spring-projected",
    ]
    fall = next(t for t in terms if t.key == "2027-fall-projected")
    assert fall.projected and fall.name == "Fall 2027 (projected)"
    assert fall.file_id == "0009" and fall.catalog_key == "2026-fall"
    assert fall.projected_from.name == "Fall 2026"


def test_projection_uses_latest_published_same_season():
    published = build_terms([
        {"value": "0007", "name": "Spring 2027"}, {"value": "0009", "name": "Fall 2026"},
        {"value": "0010", "name": "Fall 2025"},
    ])
    terms = add_projected_terms(published, ahead=2)
    assert [t.key for t in terms if t.projected] == ["2027-fall-projected"]  # no summer to project from
    assert terms[-1].catalog_key == "2026-fall"


def test_projection_is_kept_for_sessions_after_real_term_is_published():
    published = build_terms([{"value": "0009", "name": "Fall 2027"}, {"value": "0007", "name": "Spring 2027"}])
    terms = add_projected_terms(published, ahead=0, keep_keys=["2027-fall-projected", "2027-fall", "junk"])
    keys = [t.key for t in terms]
    assert keys == ["2027-spring", "2027-fall", "2027-fall-projected"]
    assert terms[-1].catalog_key == "2027-fall"


def test_projections_are_never_default_or_aliases():
    terms = add_projected_terms(build_terms(REGISTRAR))
    assert default_term(terms).key == "2027-spring"
    assert legacy_aliases(terms)["0009"] == "2026-fall"


def test_no_projections_without_seasonal_terms():
    published = build_terms([{"value": "0042", "name": "Special Session"}])
    assert add_projected_terms(published) == published
