# Learning Page State Matrix — v1.3

| Page | Primary data | Default | Empty | Processing / loading | Error / recovery | Persistence / honest label |
|---|---|---|---|---|---|---|
| Learning Overview | local sample state + optional workspace summary | Today focus, active independent course, requirements count | “No active learning yet” + Create track / Browse requirements | source status strip | source error shows other local pages | `Frontend demo` badge if API unavailable |
| My Courses | tracks/courses | course cards + filter by independent/formal | Start a track | skeleton 200ms on refresh | malformed state resets only v13 key after confirmation | localStorage versioned |
| Course Requirements | formal-requirement list | grouped by term/course, checkbox | No requirements; import/connect CTA | optimistic checkbox with rollback | failed write local toast + checkbox restored | user-confirmed sample completion |
| Independent Tracks | user-created tracks | goal, level, modules, continue | Create your first track | generator status | unreadable draft keep editable | sample/owned local distinction |
| Course Detail | course/modules/lessons | goals, outline, progress, materials | no module note | loading modules | missing material state | course source badge |
| Learning Canvas | lesson document/cells | current step, outline, Tutor | no step: course detail CTA | autosave/run status | cell error inline; retry/reset | local resume key; source excerpts labelled |
| Course Builder | draft form + materials | form step | no materials: choose local files | Generating outline → editable outline | parse failure explicit, previous draft intact | no upload; deterministic demo adapter |
| Materials Library | local material metadata | list + filter | import material CTA | parsing badge | corrupted/unreadable file shows error | file stays local; no fake processed state |
| Practice & Assessment | attempts/checkpoints | wrong/retest list | Complete a lesson checkpoint | submitting status | retry resets answer only, keeps attempt history | objective attempts separate self-confidence |
| Progress / Mastery | derived evidence | concept states + evidence refs | Not observed | loading | unknown stays unknown | never “mastered” from Viewed/time |
| Learning Tutor | current lesson/step/cell | 4 contextual prompts | select lesson to get scoped tutor | “thinking” simulation clearly sample | offline/unsupported message | fixed demo responses with source refs; no cloud call |
| Empty/Error/Processing | route-specific | normal | route empty | explicit | recovery button | all states rendered, never blank |

## Required Learning Canvas states

| State | UI behavior |
|---|---|
| Unsubmitted checkpoint | options selectable; Submit disabled until selection |
| Wrong answer | option-level red feedback; weak concept tagged; retry preserves attempt count |
| Correct answer | green feedback; concept marked Practiced/Demonstrated; next step/unlock |
| Hint used | attempt records hint=true; feedback explains rather than silently marking mastery |
| Derivation | Next step / Show all / Hide; revealed lines persist |
| Visual slider | SVG and numeric result update in same frame; Reset restores defaults |
| Code Run | disabled/loading while interpreter runs (short async); output/error below cell |
| PDF import | file chooser → local object URL → page/zoom/search/annotation state; unsupported fallback text |
| Resume | reopening route restores lesson/step, sliders, code, quiz answers and attempts |
| Tablet | outline/Tutor become drawers; center stays within viewport without horizontal scroll |
| Disconnected/offline | local demo continues; API-dependent badge shows unavailable |

## Auto-progress authority

- `Viewed`: step opened.
- `Practiced`: answer/code/checkpoint attempted.
- `Demonstrated`: supporting objective attempt/tests passed.
- `Needs review`: incorrect/retry or user-flagged.
- `Mastered`: reserved for a configured criterion; v1.3 does not auto-label from page view or self-report.

