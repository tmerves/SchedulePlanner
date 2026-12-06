# Master Implementation Roadmap: Visual Course Schedule Generator

## Project Principles & Cline Rules
* **Environment:** Execute scripts using `.venv\Scripts\python.exe` (Windows).
* **Headless-First:** The engine (`solver/`, `models/`, `scraper/`, `core/`) must operate completely independently of the visual layer. No UI logic inside the solver or session manager.
* **Testing Contract:** Every phase must pass 100% of its automated `pytest` suite before moving to the next.
* **Cline Context Control:** Start a fresh Cline task session (`+ New Task`) at the start of every phase to prevent token drift and instruction decay.

---

## Phase 1: Domain Models & Collision Math Engine (Headless) [COMPLETED]
**Goal:** Establish strict Pydantic schemas and collision detection for weekly time blocks without needing real course data or UI.

* **Implemented Tasks:**
  - Create directory layout: `models/`, `utils/`, `tests/`.
  - In `models/schema.py`, defined `TimeBlock`, `Section`, `Course`, and `Schedule` using Pydantic v2:
    - Added `location`, `term_code`, `component` (e.g., Lecture, Discussion, Lab), and `linked_sections` to `Section`.
    - Added `term_code` to `Course` and `Schedule` for multi-semester integrity.
  - In `utils/time_utils.py`:
    - String parser converting format strings (e.g., `"09:30 AM - 10:45 AM"`, `"14:00 - 15:15"`) into minutes-from-midnight integers (`start_min`, `end_min`).
    - Collision function: `is_time_conflict(block_a: TimeBlock, block_b: TimeBlock) -> bool`.
    - Section conflict check: `do_sections_conflict(sec_a: Section, sec_b: Section) -> bool`.
  - In `tests/test_time_utils.py`, test suite covering:
    - Identical day and overlapping times.
    - Identical day, back-to-back times (no conflict).
    - Different days, identical times (no conflict).
    - Multi-day blocks (e.g., MWF vs. TR).
* **Acceptance Criteria & Status:** Complete. `pytest tests/test_time_utils.py` passes with 100% success rate.

---

## Phase 2: Permutation Solver & Conflict Pruner with Linked Bundles (Headless) [COMPLETED]
**Goal:** Given a list of selected courses and their available sections, compute all valid, non-overlapping weekly schedules supporting linked lecture + discussion/lab pairs.

* **Implemented Tasks:**
  - In `solver/permutator.py`, implemented `ScheduleSolver`:
    - `get_course_options(course, excluded_section_ids)`: Generates valid bundles. Standalone lectures become `[lecture]`, while courses requiring linked discussions/labs become `[lecture, discussion/lab]`. Prunes conflicting lecture-discussion combinations upfront.
    - `find_valid_schedules(courses: list[Course], excluded_section_ids: set[str]) -> list[Schedule]`: Recursive backtracking with early branch pruning on bundle collision.
    - Multi-semester check: Strictly rejects course sets that span multiple semesters (`ValueError`).
  - In `tests/test_permutator.py`:
    - Fixture mock courses (e.g., CS 101, MATH 201, PHYS 150).
    - Edge cases: zero valid combinations, exactly 1 combination, dozens of valid combinations.
    - Dedicated test cases for linked discussion/lab bundles (`test_course_with_linked_discussions`).
* **Acceptance Criteria & Status:** Complete. Solver generates expected schedules on mock data within <500ms; `pytest tests/test_permutator.py` passes 100%.

---

## Phase 3: Dynamic University Scraper Engine & Parser [COMPLETED]
**Goal:** Extract course metadata, terms, sections, classroom locations, and linked sections into standard Pydantic models.

* **Implemented Tasks:**
  - In `scraper/client.py`:
    - Base HTTP client with the `Referer` and `Origin` the registrar expects and an honest `User-Agent` naming the project.
    - `fetch_search_page(term)`: Retrieves registrar landing page.
    - `get_available_semesters() -> list[dict]`: Scrapes active terms dynamically with error fallback handling.
    - `get_available_subjects(term) -> list[dict]`: Scrapes active departments dynamically with error fallback handling.
    - `fetch_courses(subject, term) -> list[Course]`: Form payload POST query returning parsed course models.
    - `fetch_multiple_courses(subjects, term) -> list[Course]`: Batch fetch across multiple departments.
  - In `scraper/parser.py`:
    - `parse_semesters(html)` and `parse_subjects(html)`.
    - `_parse_location_and_instructor(text)`: Distinguishes physical building/room location from instructor names (including generational suffixes like 'II', multi-word surnames, and virtual locations).
    - `extract_linked_sections(comment)`: Extracts linked discussion/lab IDs (including single IDs and numeric ranges) from section comments.
    - `parse_courses(html, subject, term)`: Transforms HTML key-value blocks into validated `Course` models with tagged `term_code`.
  - In `tests/test_scraper.py`: Automated tests using offline HTML fixtures (`tests/fixtures/searchPage.html`, `searchResults.html`).
* **Acceptance Criteria & Status:** Complete. Scraper transforms target web payload into valid `Course` objects conforming to `models/schema.py`; `pytest tests/test_scraper.py` passes 100%.

---

## Phase 4: Application State & Multi-Semester Isolation Manager [COMPLETED]
**Goal:** Provide local caching, per-semester state isolation, section exclusion management, and saved schedule persistence.

* **Implemented Tasks:**
  - In `core/session.py`, implemented `ScheduleSessionManager`:
    - Local disk cache for scraped catalogs in `data/cache/{term_code}_{subject_code}.json`.
    - **Multi-Semester Partitioning:** Isolated dictionaries per semester in `_semesters: Dict[str, Dict[str, Any]]` for courses, exclusions, and saved schedules.
    - Semester switching via `set_term(term_code)`, `get_term()`, and `get_known_terms()`.
    - Cross-semester safety guards: Disallows adding courses or bookmarking schedules across mismatched terms.
    - Course & Section controls: `add_course()`, `remove_course()`, `clear_courses()`, `toggle_section()`, `get_active_courses()`.
    - Saved Schedules: `save_schedule()`, `remove_saved_schedule()`, `get_saved_schedules()`, `clear_saved_schedules()`.
    - Selection & Bookmark Limits: Enforces a cap of 15 selected courses (`MAX_SELECTED_COURSES = 15`) and 8 saved schedules (`MAX_SAVED_SCHEDULES = 8`) per semester.
    - Dual Persistence: `save_session_state()` and `load_session_state()` save unified multi-semester state in `data/session_state.json` and per-semester snapshots in `data/semesters/{term_code}.json` with backward-compatible legacy migration.
  - In `tests/test_session.py`: Comprehensive tests verifying semester isolation, cross-semester error handling, section toggles, and multi-semester persistence.
* **Acceptance Criteria & Status:** Complete. State transitions and saved schedules accurately reflect user modifications, multi-semester isolation is enforced, persistence is reliable and backward-compatible; `pytest tests/test_session.py` passes 100%.

---

## Phase 5: Interactive Visual Interface (Streamlit & Plotly) [COMPLETED]
**Goal:** Build a robust, highly interactive visual calendar interface for course selection, section filtering, schedule permutation browsing, and saved schedules management.

* **Implemented Tasks:**
  - **Task 5.1: Package Installation & Requirements**
    - Installed visual dependencies: `streamlit`, `plotly`, `pandas`.
    - Added packages to `requirements.txt`.
  - **Task 5.2: Enhance Scraper Client with Dynamic Endpoints**
    - In `scraper/client.py`, implemented `fetch_search_page()` to query `https://www.albany.edu/registrar/schedule-classes`.
    - Implemented `get_available_semesters()` and `get_available_subjects()` with automatic error fallback handling.
    - Added `fetch_multiple_courses()` for multi-subject catalog aggregation.
  - **Task 5.3: Build Isolated Visualizer Module**
    - In `utils/visualizer.py`, created coordinate-based schedule visualizer:
      - Coordinate system: X is day of week (0 to 4 for M-F, auto-expanding for weekends), Y is decimal hour (reversed so mornings start at the top).
      - Gridline formatting: Vertical gridlines placed in between columns (`minor.tickvals`) instead of running down the center of columns; horizontal gridlines spaced every 0.25 hours so each hour is divided into 4 rows with full-hour labels.
      - `create_schedule_calendar(schedule, course_colors)`: Renders custom rounded pastel rectangle shapes via `fig.add_shape` with darker borders (`_get_border_color`).
      - Automatically expands Y-axis range if classes fall outside 8:00 AM – 8:00 PM.
      - Displays course ID, section ID, component badge (`Lecture`, `Discussion`, `Lab`), times, and classroom location.
      - Rich hover tooltips displaying full section details, instructor, component type, room, and duration.
      - `get_course_color_map()`: Consistently assigns pastel colors across unique courses.
    - Automated tests in `tests/test_visualizer.py` verifying figure generation and layout bounds.
  - **Task 5.4: Implement Streamlit Application Layout & Multi-Semester Logic**
    - In `app.py`:
      - **Multi-Semester Synchronization:** Sidebar academic semester dropdown synchronizes `ScheduleSessionManager.active_term_code`, isolating catalogs, working courses, and computed schedules.
      - **Tab 1: 🔍 Catalog Browser:** Searchable course catalog with instant search filtering, section counts, add/remove buttons, and hierarchical grouping of lectures and nested discussions (`get_organized_course_sections`).
      - **Tab 2: ⚙️ Section Filter Checklist:** Per-course section toggles with nested discussion checkboxes, Select All / Deselect All bulk actions, and auto-saving to session state.
      - **Tab 3: 🗓️ Schedule Permutator Viewer:** Compute conflict-free schedules button, pagination navigation with jump slider, duplicate-aware Bookmark button, interactive Plotly calendar chart, and hierarchical schedule breakdown dataframe.
      - **Tab 4: 💾 Saved Schedules Explorer:** Semester selector dropdown to browse saved schedules for any term, Remove Schedule and Clear All actions, Plotly calendar view, and schedule breakdown table.
  - **Task 5.5: Implement Per-User Session Persistence & Unique URL Parameter**
    - Implemented random session ID generator (`generate_session_id`) and directory traversal validator (`is_valid_session_id`).
    - Routed user session states to isolated filepaths (`data/sessions/{session_id}/session_state.json`).
    - Preserved shared catalog caching (`data/cache/{term}_{subject}.json`) across all concurrent users.
    - Synchronized unique session IDs with Streamlit query parameters (`st.query_params["session_id"]`), enabling users to bookmark and return to their exact state via URL.
    - Added sidebar session management UI (session ID view & "Start Fresh Session" action).
* **Acceptance Criteria & Status:** Complete.
  - `pytest tests/test_visualizer.py` passes 100%.
  - `pytest tests/test_session.py` passes 100% with per-user isolation and traversal checks.
  - `streamlit run app.py` launches cleanly with per-user unique URL sessions and shared catalog caching.

---

## Phase 6: External Request Throttling & Process-Wide Rate Limiting [COMPLETED]
**Goal:** Implement a thread-safe, process-wide rate limiter that coordinates all concurrent Streamlit sessions hitting the university registrar website, preventing concurrent request flooding, server overload, and IP-level bans.

* **Implemented Tasks:**
  - **Task 6.1: Process-Wide Token Bucket Coordinator**
    - Created `scraper/rate_limiter.py` with `ProcessRateLimiter` implementing a token bucket algorithm with slot reservations under a threading lock.
    - Configurable maximum request rate (`SCRAPER_REQUESTS_PER_SECOND`, default 2.0 req/s) and burst capacity (`SCRAPER_BURST_CAPACITY`, default 2).
    - Randomized jitter delays (`SCRAPER_JITTER_MIN` to `SCRAPER_JITTER_MAX`, default 0.05s–0.2s) preventing synchronized thundering herds across Streamlit worker threads.
  - **Task 6.2: Target-Side 429 & 503 Handling with Exponential Backoff**
    - Parses RFC 7231 / RFC 9110 `Retry-After` headers (numeric seconds or HTTP-date).
    - Triggers a process-wide cooldown window blocking all threads on `429 Too Many Requests` or `503 Service Unavailable`.
    - Implemented exponential backoff with consecutive error tracking and reset on HTTP success.
  - **Task 6.3: Scraper Client Integration**
    - Updated `ScraperClient` in `scraper/client.py` to route all external GET and POST requests through `_send_request_with_retry`.
    - Integrated with a shared singleton `get_global_rate_limiter()` so separate client instances across concurrent Streamlit sessions coordinate automatically.
  - **Task 6.4: Multi-Process & Distributed Coordinator Design**
    - Implemented `RedisRateLimiter` using atomic Redis Lua scripts and TTL-based cooldown keys for multi-replica container deployments.
  - **Task 6.5: Automated Testing Without Live Network Traffic**
    - Implemented `tests/test_rate_limiter.py` with 14 comprehensive tests verifying token pacing, concurrent thread coordination, jitter, 429/503 backoff retries, retry exhaustion, and Redis coordinator operations using mocks.
* **Acceptance Criteria & Status:** Complete.
  - Rate limiter coordinates all worker threads and sessions process-wide.
  - Target server is safeguarded with configurable rate limits, jitter, and backoff cooldowns.
  - `pytest tests/test_rate_limiter.py` and entire test suite (76 tests) pass 100%.
---
## Phase 7: Detailed Section Info from Search Results [COMPLETED]
**Goal:** Surface the registrar data that the search response already carries but the parser discarded.

* **Implemented Tasks:**
  - Added `SectionDetails` and `Section.details` to `models/schema.py` (all optional, so old caches load).
  - `parse_courses` fills `details` through `_build_section_details`; scheduling fields are untouched.
  - `app.py`: `show_section_details` popup plus info icon buttons in the Catalog Browser, Section Filter Checklist, Schedule Permutator Viewer and Saved Schedules Explorer.
  - Catalog caches without details are refetched once.
* **Acceptance Criteria & Status:** Parser and cache round-trip tests added in `tests/test_scraper.py` and `tests/test_session.py`.

## Phase 8: Durable Sessions & Retention [COMPLETED]
**Goal:** Keep user sessions across Streamlit Cloud redeploys, reboots and force pushes, and remove inactive ones on a schedule.

* **Implemented Tasks:**
  - `core/session.py`: `export_state` / `import_state` with `schema_version`, `created_at`, `last_active`.
  - `core/storage.py`: `LocalFileStore` and `GitHubStore` (private data repo), coalesced rate-limited writes, circuit breaker, repo size guard, emergency prune dispatch.
  - `app.py`: sessions load and save through the store; unreadable sessions are kept aside and saving is blocked instead of overwritten.
  - `tools/prune_sessions.py` and `deploy/session-data-repo/`: 3-day inactivity deletion, 15-oldest deletion at the 200 MB cap, history squash.
* **Acceptance Criteria & Status:** `tests/test_storage.py` (redeploy simulation, write coalescing, breaker, size guard) and `tests/test_prune.py` pass. Setup steps are in `deploy/session-data-repo/README.md`.

## Phase 9: Correctness, Load Bounds & Future Semesters [COMPLETED]
**Goal:** Fix schedule correctness bugs, keep one request from exhausting the server, and let students plan beyond the semesters the registrar has published.

* **Implemented Tasks:**
  - `core/session.py`: the solver receives excluded section IDs instead of pre-filtered courses, so a lecture is never offered without its required discussion or lab.
  - `solver/permutator.py`: `search()` with `limit` / `max_steps` and fail-first ordering; `core/session.py:search_schedules()` caps interactive solving at 500 schedules and 1,000,000 steps; `app.py` explains truncated or stopped searches.
  - `core/session.py`: catalog cache expires after 6 hours and is written atomically.
  - `core/terms.py`: stable semester keys (`2026-fall`) instead of reused registrar file IDs, with migration of saved sessions; semesters sorted oldest first and the default set to the latest published spring or fall.
  - `core/terms.py`: projected semesters for the year after the latest published one, using last year's same-season catalog, with their own keys and a warning banner.
  - `utils/time_utils.py`: `8W1` and `8W2` sections do not conflict.
  - Pinned `requirements.txt`, `.streamlit/config.toml` with usage statistics off, honest scraper `User-Agent`, `use_container_width` replaced by `width="stretch"`.
* **Acceptance Criteria & Status:** `tests/test_terms.py` added; new cases in `tests/test_session.py`, `tests/test_permutator.py` and `tests/test_time_utils.py`; full suite passes.
