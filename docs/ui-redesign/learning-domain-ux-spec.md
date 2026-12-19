# Learning Domain UX Specification — Interactive Learning Canvas

## 1. Product model

Personal OS separates two Learning modes:

1. **Course Requirements** — formal course/school obligations. Lightweight rows grouped by term/course, checkbox/status, deadline/source/material, optional task link. Checking a row records a user-confirmed completion in the frontend demo; no manual learning-report form.
2. **Independent Learning Tracks** — user-created subjects rendered as interactive textbooks:

```text
Learning Track
  └─ Course
      └─ Module
          └─ Unit
              └─ Lesson
                  └─ Ordered Learning Steps
                      ├─ explanation / source_excerpt / math_derivation
                      ├─ interactive_visual / code_cell / worked_example
                      ├─ checkpoint / reflection / summary
                      └─ Attempts + Learning Evidence + Mastery State
```

The central object is a **Lesson Document + Ordered Interactive Cells + Checkpoints**, not a video playlist.

## 2. Lesson / cell contract

Each Lesson has stable `id`, `courseId`, `moduleId`, `unitId`, objectives, source refs, ordered `steps`, and end checkpoint. Each Step contains typed `blocks`:

| Type | Required fields | Interaction | Default visibility |
|---|---|---|---|
| `explanation` | title, rich paragraphs, source label | read/annotate | visible |
| `key_idea` | title, body | expand/collapse | visible |
| `source_excerpt` | source, locator, excerpt | jump to source | visible |
| `math_derivation` | formula lines, prompt | reveal next / all / hide | progressive |
| `interactive_visual` | model, params, ranges, unit, explanation | sliders / reset / direct manipulation | result visible; implementation collapsed |
| `code_cell` | language, editable code, expected test | edit / Run / Reset / output | visible for programming teaching |
| `checkpoint` | options, correct answer, per-option feedback | answer / hint / retry | visible |
| `summary` | bullets, next-step link | continue | visible |

Teaching-code visibility is per cell:

- `direct_manipulation` / `demonstration_output`: render visual controls/result; drawing/implementation code is hidden behind a closed “View implementation” disclosure.
- Programming lessons: `run_code` cells show editable highlighted teaching code and output; sandbox scaffolding remains hidden.
- Mixed lessons can contain both modes.

## 3. Learning Canvas layout

- **Left**: course and lesson outline; completion/review status; collapsible on tablet.
- **Center**: continuous handout with headings, prose, formula callouts, diagrams, embedded cells and immediate output below the controlling cell. Reading width capped for legibility.
- **Right**: contextual Tutor actions (“Explain concept”, “Another example”, “Hint”), progress/evidence card, evidence distinction (Viewed / Practiced / Demonstrated / Needs Review; mastery never inferred from viewing time).
- **Top of canvas**: module/unit breadcrumb, autosave state, Back to Course, Previous/Next.
- **Bottom**: step navigation and lesson checkpoint.

## 4. Interactive models

### Complex multiplication
- Inputs: base vector `z = 1.8∠25°`, multiplier modulus `r ∈ [0.3, 2.2]`, angle `θ ∈ [-120°, 120°]`.
- Outputs: result vector `z × (r∠θ)`, coordinates, resulting modulus/angle, live SVG arrows.
- Direct sliders; Reset. No implementation code shown by default.

### Vector field / multivariable calculus
- Inputs: divergence strength `d ∈ [0.1, 2]`, curl strength `c ∈ [0, 2.4]`.
- Field: `F(x,y) = (d*x - c*y, d*y + c*x)` sampled over a grid of arrows.
- Left panel = sources/sinks (divergence); right panel = rotation (curl); numerical readout and linked explanation update live.
- 2D label explicit; 3D not implemented (shown as unavailable).

### Controlled Code Cell
- Teaching code visible in a `<textarea>` with line numbers.
- Run executes only whitelisted teaching expressions through a deterministic interpreter (array values + multiplication/transform + console log); arbitrary JS is not executed.
- Output/error appears directly below. Run status and last output persist locally.

### PDF Source Cell
- Local file picker accepts PDF; object URL displayed in an embedded viewer.
- Controls: previous/next page, zoom (75/100/125), source locator, annotation note, search attempt in the embedded viewer.
- Uploaded file is browser-local only; no network upload.

## 5. Auto-recording and resume

Events stored locally:

- `step_viewed`
- `hint_opened`
- `answer_submitted` with option/correctness/attempt
- `derivation_revealed`
- `cell_state` for sliders/code/PDF metadata
- `lesson_checkpoint` attempt results and weak concepts

Derived states:

- Viewed = opened/read;
- Practiced = attempted exercise/code/checkpoint;
- Demonstrated = correct checkpoint/code test evidence;
- Mastered = explicit rule requiring repeated/demonstrated evidence (not time);
- Needs Review = incorrect checkpoint or user flag.

Every derived state exposes reason/evidence; user can correct/retest.

## 6. Course Builder

Frontend demo flow:

1. Enter track/course title, goal, desired level.
2. Add one or more local PDF/MD/TXT materials (metadata only; content stays local).
3. “Generate outline” creates a deterministic sample outline with modules/lessons/cells, clearly labelled `Frontend demo adapter`.
4. Edit module/lesson titles in place; regenerate or accept.
5. Accepted outline enters local My Courses/Tracks; can cancel and discard draft.

No model call or cloud upload.

