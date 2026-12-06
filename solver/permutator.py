from dataclasses import dataclass
from typing import List, Set, Optional
from models.schema import Course, Section, Schedule
from utils.time_utils import do_sections_conflict

@dataclass
class ScheduleSearchResult:
    """Schedules found by ScheduleSolver.search(); complete is False when a bound stopped the search."""
    schedules: List[Schedule]
    complete: bool


class ScheduleSolver:
    @staticmethod
    def get_course_options(
        course: Course, 
        excluded_section_ids: Set[str]
    ) -> List[List[Section]]:
        """
        Generates valid selectable bundles of sections for a course.
        For standalone lectures, each bundle is [lecture].
        For lectures requiring a discussion/lab, each bundle is [lecture, discussion].
        Prunes any options involving sections in excluded_section_ids.
        """
        all_linked_targets = {
            l_id 
            for s in course.sections 
            for l_id in (s.linked_sections or [])
        }

        available_map = {
            s.section_id: s 
            for s in course.sections 
            if s.section_id not in excluded_section_ids
        }

        primary_sections = [
            s for s in course.sections 
            if s.section_id not in all_linked_targets
        ]

        if not primary_sections:
            primary_sections = list(course.sections)

        options: List[List[Section]] = []

        for sec in primary_sections:
            if sec.section_id not in available_map:
                continue

            valid_linked_ids = [
                l_id for l_id in sec.linked_sections 
                if any(s.section_id == l_id for s in course.sections)
            ]

            if valid_linked_ids:
                for l_id in valid_linked_ids:
                    if l_id in available_map:
                        linked_sec = available_map[l_id]
                        if not do_sections_conflict(sec, linked_sec):
                            options.append([sec, linked_sec])
            else:
                options.append([sec])

        return options

    @staticmethod
    def search(
        courses: List[Course],
        excluded_section_ids: Optional[Set[str]] = None,
        limit: Optional[int] = None,
        max_steps: Optional[int] = None,
    ) -> ScheduleSearchResult:
        """
        Finds valid, non-overlapping schedules from the list of courses.
        Uses recursive backtracking with early pruning to avoid evaluating
        conflicting section branches.

        Filters out any sections whose ID is present in excluded_section_ids.
        Supports bundled sections (e.g. Lecture + Discussion).

        Courses with the fewest options are placed first, which prunes conflicts sooner; each
        schedule still lists its sections in the order the courses were given.
        The search stops once `limit` schedules are found or `max_steps` bundles have been tried,
        and then reports complete=False. Without either bound it lists every schedule.
        """
        if not courses:
            return ScheduleSearchResult(schedules=[], complete=True)

        # Check that courses do not span across multiple different semesters
        terms = {c.term_code for c in courses if getattr(c, "term_code", None) is not None}
        if len(terms) > 1:
            raise ValueError(
                f"Cannot generate schedules with courses from different semesters: {sorted(list(terms))}"
            )
        schedule_term = list(terms)[0] if terms else None

        if excluded_section_ids is None:
            excluded_section_ids = set()

        # Generate options for each course
        course_options: List[List[List[Section]]] = []
        for course in courses:
            options = ScheduleSolver.get_course_options(course, excluded_section_ids)
            if not options:
                return ScheduleSearchResult(schedules=[], complete=True)
            course_options.append(options)

        # Most constrained course first; ties keep the given order
        order = sorted(range(len(course_options)), key=lambda i: len(course_options[i]))
        chosen: List[List[Section]] = [[] for _ in course_options]
        schedules: List[Schedule] = []
        steps = 0
        stopped = False

        def backtrack(depth: int, current_sections: List[Section]) -> None:
            nonlocal steps, stopped
            if depth == len(order):
                schedules.append(
                    Schedule(
                        sections=[sec for bundle in chosen for sec in bundle],
                        has_overlap=False,
                        term_code=schedule_term
                    )
                )
                if limit is not None and len(schedules) >= limit:
                    stopped = True
                return

            course_idx = order[depth]
            for bundle in course_options[course_idx]:
                if stopped:
                    return
                steps += 1
                if max_steps is not None and steps > max_steps:
                    stopped = True
                    return
                conflict = False
                for sec in bundle:
                    for existing_sec in current_sections:
                        if do_sections_conflict(existing_sec, sec):
                            conflict = True
                            break
                    if conflict:
                        break

                if not conflict:
                    chosen[course_idx] = bundle
                    current_sections.extend(bundle)
                    backtrack(depth + 1, current_sections)
                    for _ in bundle:
                        current_sections.pop()

        backtrack(0, [])
        return ScheduleSearchResult(schedules=schedules, complete=not stopped)

    @staticmethod
    def find_valid_schedules(
        courses: List[Course], 
        excluded_section_ids: Optional[Set[str]] = None
    ) -> List[Schedule]:
        """
        Finds all valid, non-overlapping schedules from the list of courses, with no bound.
        Use search() with a limit for anything driven by user input.
        """
        return ScheduleSolver.search(courses, excluded_section_ids).schedules
