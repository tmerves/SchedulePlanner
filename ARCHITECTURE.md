# Course Schedule Builder Architecture

## Overview
A modular, pipeline-based system that dynamically scrapes university course listings, manages user course selections and section preferences across isolated academic semesters, computes conflict-free weekly schedule permutations (including linked lectures, discussions, and labs), and renders interactive visual calendars.

---

## System Pipeline & Data Flow

```
University Portal (Web/HTML)
        │
        ▼
[Scraper Module: scraper/client.py & parser.py]
  - Dynamically fetches semesters and subjects
  - Parses courses, sections, time blocks, locations, components, and linked discussions/labs
  - Caches catalogs to data/cache/{term_key}_{subject_code}.json (refetched after 6 hours)
        │
        ▼
[Semester Identity: core/terms.py]
  - Keys semesters by season and year ("2026-fall"), not by the registrar's reused file IDs
  - Adds projected semesters for the year after the latest published one
        │
        ▼
[Session & Multi-Semester Manager: core/session.py]
  - Manages active semester and partitions state by term_code
  - Tracks user-selected courses, section exclusions, and bookmarked schedules
  - Persists per-user multi-semester state to data/sessions/{session_id}/session_state.json
  - Enforces cross-semester data integrity guards
  - Generates safe session IDs and validates against directory traversal attacks
        │
        ▼
[Permutator & Collision Engine: solver/permutator.py & utils/time_utils.py]
  - Bundles primary lectures with eligible linked discussions/labs (get_course_options)
  - Recursive backtracking with early-exit branch pruning
  - Evaluates day/time interval collisions (do_sections_conflict)
  - Guarantees non-overlapping schedules
        │
        ▼
[Presentation & Visual Layer: app.py & utils/visualizer.py]
  - Streamlit multi-tab web application (Catalog, Filter Checklist, Permutator Viewer, Saved Explorer)
  - Per-user unique URL parameter synchronization (?session_id=...)
  - Coordinate-based Plotly weekly calendar with pastel blocks, location tags, and rich tooltips
```

### 1. Dynamic University Scraper & Process-Wide Rate Limiter (`scraper/client.py`, `scraper/rate_limiter.py`, `scraper/parser.py`)
* **Inputs:** Target university registrar search endpoint (`search.pl`), academic semester code, and academic subject.
* **Dynamic Options:** Scrapes active semesters and departments dynamically (`get_available_semesters`, `get_available_subjects`) from live registrar endpoints with graceful error fallback handling (returning empty lists on network/service failure).
* **Process-Wide Rate Limiting (`scraper/rate_limiter.py`):**
  * **Concurrency & Session Coordination:** Coordinates all concurrent Streamlit worker threads and user sessions through a unified `ProcessRateLimiter` token bucket singleton. Prevents multiple users from hammering the university Perl CGI registrar simultaneously.
  * **Configurable Pacing:** Configurable requests-per-second (`SCRAPER_REQUESTS_PER_SECOND`, default `2.0`) and burst capacity (`SCRAPER_BURST_CAPACITY`, default `2`).
  * **Burst Desynchronization (Jitter):** Introduces randomized jitter delays (`SCRAPER_JITTER_MIN` to `SCRAPER_JITTER_MAX`, default `0.05s`–`0.2s`) to prevent burst synchronization across concurrent threads.
  * **Target-Side 429 & 503 Handling:** Enforces process-wide exponential backoff and cooldown windows upon encountering HTTP `429 Too Many Requests` or `503 Service Unavailable`. Parses RFC 7231 / RFC 9110 `Retry-After` headers and pauses all threads process-wide until the cooldown window expires.
  * **Multi-Process & Distributed Coordinator (`RedisRateLimiter`):** Provides a drop-in distributed coordinator using atomic Redis Lua token buckets and cluster-wide cooldown TTL keys for multi-worker or multi-replica container deployments (e.g., Kubernetes/Gunicorn).
* **Field Parsing:**
  * Extracts meeting days and parses time spans into validated `TimeBlock` lists.
  * Separates physical classroom locations from instructor names (`_parse_location_and_instructor`), robustly handling room numbers with digits, generational suffixes (e.g. `II`, `Jr.`), compound surnames (e.g. `Van Horn`, `De La Cruz`), and non-classroom keywords (`Online`, `Arranged`, `Off Campus`).
  * Extracts section component types (`Lecture`, `Discussion`, `Lab`, `Seminar`, etc.).
  * Parses comments to identify linked discussion and lab section IDs (`extract_linked_sections`).
  * Captures the remaining registrar fields into `SectionDetails` (level, college, department, grading, credits, seats, delivery method, gen-ed/honors/writing/oral/info-literacy flags, restrictions, comments, course description) via `_build_section_details`. These come from the same search POST response, so no extra requests are made. Scheduling fields and the solver do not use them.
* **Caching:** Results cached by session manager at `data/cache/{term_key}_{subject_code}.json`.
* **Identification:** Requests carry an honest `User-Agent` naming this project (`scraper/client.py:USER_AGENT`) plus the `Referer` the registrar's CGI requires.

### 1a. Semester Identity & Projected Semesters (`core/terms.py`)
* **Why:** the registrar names semesters by file ID (`0007`, `0008`, `0009`, `0019`), and each ID is a slot reused for the same season of a later year (`0009` is Fall 2026 now and will hold Fall 2027). Keying sessions or caches by file ID would show last year's saved schedules and catalogs under the new semester.
* **Keys:** `build_terms()` turns the registrar list into `Term(key, name, file_id)` objects keyed `"{year}-{season}"` (labels without a season and year fall back to `file-{id}`), sorted oldest first (winter, spring, summer, fall within a year). The file ID is used only for requests.
* **Default semester:** `default_term()` opens on the latest published spring or fall, the one students are registering for; a returning session opens on the semester it last used.
* **Migration:** `legacy_aliases()` maps file IDs to keys, and `ScheduleSessionManager.import_state(..., term_aliases=...)` renames semesters, the active semester and every stored course and schedule of sessions saved before keys existed.
* **Projected semesters:** the registrar lists about one year of semesters. `add_projected_terms()` adds the next `PROJECTED_TERMS_AHEAD = 4` unpublished semesters (e.g. "Fall 2027 (projected)"), each using the catalog of the latest published semester of the same season (`Term.projected_from`, `Term.catalog_key`). A projection has its own key (`2027-fall-projected`), so a plan built on last year's sections never mixes with the real semester; it stays listed for sessions that have data in it after the real one is published. The app shows a warning banner on projected semesters.

### 2. Session State & Multi-Semester Isolation (`core/session.py`)
* **State Management:** `ScheduleSessionManager` encapsulates all active user state.
* **Per-User Session Isolation:**
  * Unique session IDs are generated (`generate_session_id`) and validated (`is_valid_session_id`) against path traversal.
  * Each session is exported as one JSON document (`export_state` / `import_state`) with `schema_version`, `created_at` and `last_active`. Loading accepts older layouts and missing metadata.
* **Durable Session Storage (`core/storage.py`):** Streamlit Community Cloud wipes the container disk on redeploys and reboots, so the durable copy of each session lives in a private GitHub data repo (`GitHubStore`, one file `sessions/{session_id}.json`). The local `data/sessions/{session_id}/session_state.json` is only a write-through cache. Without `[session_store]` secrets the app uses `LocalFileStore` alone.
  * **Frequency guards:** a session is loaded once per browser connection. Saves are coalesced by one background writer thread that sleeps until a write is due: at most one write per session every 10 seconds and one per second overall, no-op saves are skipped by hash, and a circuit breaker pauses remote writes for at least 5 minutes after 3 failures or any rate-limit response. Repo size is looked up at most every 10 minutes and the emergency prune is requested at most once per hour. There is no polling anywhere.
  * **Data-loss guard:** if a saved session cannot be read, the old copy is kept aside and saving is blocked until the user chooses to start fresh.
  * **Retention (`tools/prune_sessions.py`, `deploy/session-data-repo/`):** a scheduled GitHub Action in the data repo runs every 6 hours. Sessions inactive for 3 days are deleted. When the repo reaches 200 MB (checked when a new session is created, and by the job) the 15 least recently active sessions are also deleted (at most one such batch per 24 hours, because GitHub's reported size lags a squash), and history on the separate `sessions` data branch is squashed after any deletion so space is reclaimed.
* **Shared Catalog Cache:** Course catalogs scraped across subjects are stored centrally in `data/cache/{term_key}_{subject_code}.json` and shared across all user sessions. A file older than `CATALOG_CACHE_TTL_SECONDS` (6 hours) is treated as missing so seat counts stay current, and files are written to a temporary name and renamed so concurrent readers never see a partial file.
* **Per-Semester Isolation:** Courses, section exclusions, and saved schedules are strictly segregated by `term_code` in `_semesters: Dict[str, Dict[str, Any]]`.
* **Capacity Limits:** Limits selections to 15 courses (`MAX_SELECTED_COURSES = 15`) and bookmarked schedules to 8 (`MAX_SAVED_SCHEDULES = 8`) per semester. UI buttons are disabled when thresholds are reached to cleanly block overflow without exposing limit text.
* **Cross-Semester Guards:** Prevents accidental mixing of courses across semesters and disallows bookmarking schedules into incompatible semesters.
* **Solver Inputs:** the solver receives every section of the selected courses plus the excluded section IDs (`_solver_inputs`), so a lecture whose linked discussions or labs are all excluded is dropped instead of being offered on its own. `get_active_courses(term_code)` (excluded sections removed) is used for display only.
* **Bounded Solving:** `search_schedules()` stops after `MAX_COMPUTED_SCHEDULES = 500` schedules or `MAX_SOLVER_STEPS = 1,000,000` bundle checks (a few seconds at worst) and reports whether the search was complete; the app uses it for every user request. `solve_schedule()` stays unbounded for tests and scripts.
* **Decoupled Architecture:** The session ID is strictly used for URL synchronization and disk path routing; domain models, permutator algorithms, and visualizers remain completely headless and session-agnostic.

### 3. Permutation Solver & Collision Engine (`solver/permutator.py`, `utils/time_utils.py`)
* **Collision Detection:** `utils/time_utils.py` converts time strings to minutes-from-midnight integers and performs interval intersection checks (`is_time_conflict`, `do_sections_conflict`). Sections in sessions `8W1` and `8W2` (first and second eight weeks) never conflict; other session codes have no published dates and are assumed to overlap (`sessions_overlap`).
* **Linked Bundle Generation:** `ScheduleSolver.get_course_options()` constructs candidate section bundles:
  * Standalone courses: `[lecture]`.
  * Courses with linked requirements: `[lecture, discussion]` or `[lecture, lab]`, verifying that the paired sections do not internally conflict.
* **Pruning Backtracker:** `search()` traverses candidate course bundles using early-pruning recursive backtracking, placing the courses with the fewest options first; branches encountering a time conflict are aborted immediately, and each schedule still lists its sections in the given course order. Optional `limit` and `max_steps` bounds stop the search and return `ScheduleSearchResult(schedules, complete=False)`. `find_valid_schedules()` is the unbounded form.
* **Semester Verification:** Rejects course sets that span multiple distinct semesters (`ValueError`).

### 4. Presentation & Visualization Layer (`app.py`, `utils/visualizer.py`)
* **Streamlit Application (`app.py`):**
  * **Per-User URL Synchronization:** Synchronizes `st.query_params["session_id"]` with user sessions, generating random unique IDs on initial visit and enabling session recovery on return.
  * **Sidebar:** Dynamic semester dropdown (oldest first, published semesters followed by projected ones) and searchable multi-subject picker. Includes Session & Unique URL section with quick session ID copy and fresh session initialization. Switching semesters synchronizes active term and resets computed permutations.
  * **Tab 1: 🔍 Catalog Browser:** Searchable course list, showing section counts, instructors, locations, and nested linked discussions (`get_organized_course_sections`). Each section row has an info icon that opens a `show_section_details` popup (`st.dialog`) with the full registrar details.
  * **Tab 2: ⚙️ Section Filter Checklist:** Per-course section checkboxes with indented discussion sections, plus bulk "Select All" and "Deselect All" controls. Each section has the same info icon.
  * **Tab 3: 🗓️ Schedule Permutator Viewer:** Solves valid schedules (bounded; says when only the first 500 are shown or the search stopped early), provides navigation pagination and jump slider, displays bookmarked status, renders the Plotly calendar, and presents hierarchical breakdown tables, with an info button per section (`render_schedule_breakdown`). The Saved Schedules Explorer breakdown has the same buttons.
  * **Tab 4: 💾 Saved Schedules Explorer:** Browse saved schedules for any semester, view visual timetable grids, inspect course breakdowns, or remove/clear saved schedules.
* **Visualizer Module (`utils/visualizer.py`):**
  * Coordinate system: X-axis represents day of the week (Mon–Fri, auto-expanding to Sat/Sun if needed); Y-axis represents decimal hour (reversed so mornings start at the top).
  * Column dividers: Vertical gridlines run in between day columns rather than down the column centers.
  * Quarter-hour horizontal gridlines: Divides each hour into 4 rows (15-minute intervals) with clean hourly labels on the Y-axis.
  * Rounded pastel block shapes with darker border tones (`_get_border_color`).
  * Displays course code, section number, component badge, meeting time, and physical classroom location.
  * Rich hover tooltips with complete section details and duration, ending in a muted "Click for details" hint.
  * Theme aware: `create_schedule_calendar(..., dark=...)` switches the background, grid, axis text and tooltip between `LIGHT_THEME` and `DARK_THEME`. `app.py:is_dark_theme` reads `st.context.theme.type` (the browser's color scheme by default) and the chart is drawn with `theme=None` so Streamlit does not restyle it. Class blocks keep their pastel fills and dark text in both themes.
  * Clickable blocks: an invisible marker grid over each block carries the `section_id` as `customdata`. `app.py:render_clickable_calendar` reads the Streamlit plotly selection and opens the section details popup (used by the Permutator Viewer and Saved Schedules Explorer).

---

## Shared Data Contracts (Pydantic Models)

All modules communicate through strict Pydantic v2 schemas in `models/schema.py`:

```python
class TimeBlock(BaseModel):
    day: Literal["M", "T", "W", "R", "F", "S", "U"]
    start_time: time
    end_time: time

class SectionDetails(BaseModel):  # all fields Optional[str]; never read by the solver
    level, college, department, grading, credit_range, topic, seats_remaining, session,
    delivery_method, gen_ed, honors, it_commons, writing_intensive, oral_discourse,
    info_literacy, special_restriction, coil, oer, liberal_arts, comments, description

class Section(BaseModel):
    section_id: str
    course_id: str
    instructor: str
    meeting_times: List[TimeBlock]
    location: str = "TBD"
    term_code: Optional[str] = None
    component: str = "Lecture"
    linked_sections: List[str] = []
    details: Optional[SectionDetails] = None

class Course(BaseModel):
    course_id: str
    title: str
    subject: str
    sections: List[Section]
    term_code: Optional[str] = None

class Schedule(BaseModel):
    sections: List[Section]
    has_overlap: bool = False
    term_code: Optional[str] = None
```

---

## Technical Constraints & Guidelines
- **Python Version:** Python 3.10+ (tested through 3.14).
- **Dependencies:** `requirements.txt` pins the tested versions. `.streamlit/config.toml` turns off Streamlit's usage statistics.
- **Environment:** Dedicated virtual environment (`.venv`). Always run scripts via `.venv\Scripts\python.exe` (Windows).
- **Type Safety & Schema Validation:** Full type hints throughout, validated via `pydantic`.
- **Headless-First Engine:** `models/`, `solver/`, `scraper/`, and `core/` operate independently of Streamlit or presentation logic.
- **Time Parsing & Collision:** Parse time range strings into minutes-from-midnight integers for overlap detection (`utils/time_utils.py`).
- **Automated Verification:** Comprehensive `pytest` test suite covering time collisions, early-exit pruning, discussion/lab bundles, HTML parsing, multi-semester isolation, and visualizer generation.