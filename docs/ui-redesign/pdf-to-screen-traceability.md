# PDF → Screen Traceability — v1.3

Date: 2026-12-19  
Authoritative source: `<workspace>/work/design/task1-photoshop/audit/docx-final-render/task1-visual-product-design-spec.pdf`

## Source verification

- Pages: **37** (verified with Microsoft Word export and pypdf).
- Size: **1,995,777 bytes**.
- SHA-256: `5411b09051b5346cd9a9e04d38abed5f966bf2536643a040da888f2f16ed6a1a`.
- Companion visual reference: `a_dark_themed_desktop_application_ui_personal_os.png` (SHOULD use specifically for the Mathematics Interactive Learning Canvas layout; theme must remain Black/Red or Blue/White).
- Every PDF page was read as page raster (`page-01.png` … `page-37.png`) plus extracted text. Page 38 in older render folders is a stale file and is not part of the 37-page authoritative PDF.

## Page-by-page mapping

| PDF page | PDF content | Product route / state | Implemented component | Status rule |
|---:|---|---|---|---|
| 1 | Cover / Design Gate | Non-app design source | `redesign.html` metadata / report | Non-applicable to product UI |
| 2 | Linked table of contents | Non-app | Word document | Non-applicable |
| 3 | Current product problem audit | Evidence for target router | `v13/pages.js` shell migration | Audit only |
| 4 | Design principles / L1-L2-L3 | IA contract | `v13/app.js`, `v13/shell.js` | Implemented in navigation |
| 5 | Page tree / route / return model | `#/projects`, `#/activity`, `#/inbox`, `#/learning/*`, etc. | Hash router in `v13/app.js` | Implemented |
| 6 | Artboard directory | Non-app | Report / test manifest | Non-applicable |
| 7 | Artboard section intro | Non-app | Report | Non-applicable |
| 8 | L1-01 Project Catalog image | `#/projects` default | `renderProjectCatalog()` | Implemented, sample data marked |
| 9 | L1-01 specification | `#/projects` states and actions | `renderProjectCatalog()` | Implemented |
| 10 | L1-02 Activity + Inbox image | `#/activity`, `#/inbox` | `renderActivityInbox()` | Implemented |
| 11 | L1-02 specification | Needs-you vs observed separation | `renderActivityInbox()` | Implemented |
| 12 | L2-01 Research Project Workspace image | `#/projects/research_project:rproj_alpha`, `#/research` | `renderResearchWorkspace()` | Implemented, sample data marked |
| 13 | L2-01 specification | Project header / Now / Task / Plan rail | `renderResearchWorkspace()` | Implemented |
| 14 | L2-02 Learning Course Workspace image | `#/learning/courses/course_calc` | `renderCourseDetail()` | Implemented |
| 15 | L2-02 specification | Course / Unit / Evidence / mastery separation | `renderCourseDetail()` | Implemented |
| 16 | L2-03 Unconnected Domains image | `#/domains/unconnected`, `#/documents`, `#/code`, `#/video` | `renderUnconnectedDomains()` | Explicitly unavailable state |
| 17 | L2-03 specification | Owner gate, no mock Project | `renderUnconnectedDomains()` + companion cards | Implemented as proposal |
| 18 | L3-01 Research Literature Review image | `#/projects/research_project:rproj_alpha/tasks/task_lit_alpha` | `renderResearchLiteratureTask()` | Implemented, sample content marked |
| 19 | L3-01 specification | Source / Claim / Evidence / Interpretation separation | Same | Implemented |
| 20 | L3-02 Experiment / Analysis image | `#/projects/research_project:rproj_alpha/tasks/task_exp_alpha` | `renderResearchExperimentTask()` | Implemented, sample result marked |
| 21 | L3-02 specification | Protocol / dataset / observations / reproducibility | Same | Implemented |
| 22 | L3-03 Learning Study / Assignment image | `#/learning/canvas?course=course_calc&lesson=lesson_div_curl` | `renderLearningCanvas()` | Implemented interactively |
| 23 | L3-03 specification | Digital handout vs learning evidence / mastery | `v13/learning-canvas.js`, `v13/model.js` | Implemented; sessions sample-backed |
| 24 | L3-04 Documents Production image | `#/documents` proposed/not connected | `renderCompanionWorkspace('documents')` | Proposed only; original editor owner unavailable |
| 25 | L3-04 specification | Outline / editor / review / version | Same | Proposed only |
| 26 | L3-05 Coding Engineering image | `#/code` proposed/not connected | `renderCompanionWorkspace('code')` | Proposed only; repository/CI unavailable |
| 27 | L3-05 specification | Repository / diff / test / review | Same | Proposed only |
| 28 | L3-06 Video Production image | `#/video` proposed/not connected | `renderCompanionWorkspace('video')` | Proposed only; media/render unavailable |
| 29 | L3-06 specification | Media bin / preview / timeline / export | Same | Proposed only |
| 30 | D-00 Design Tokens & States image | Theme switch / status components | `public/v13.css`, `public/v13/model.js` | Implemented with two allowed themes |
| 31 | D-00 specification | Token semantics | Same | Implemented |
| 32 | IA-01 Page hierarchy image | Router map | `public/v13/app.js` | Implemented |
| 33 | IA-01 specification | Deep link / scope / return rules; old legacy bridge | `routeFromHash()`, `navigate()` | Implemented |
| 34 | PSD/PNG manifest / migration start | Non-app | Delivery report | Non-applicable |
| 35 | Migration continuation | Implementation plan | This directory | Non-applicable |
| 36 | Appendix A artifact manifest | Non-app | Delivery report | Non-applicable |
| 37 | Appendix B design-gate verification | Non-app | Delivery report | Non-applicable |

## Explicit conflict resolution

1. **PDF light/dark exploration vs allowed themes:** PDF uses a light reading palette and warm green accents; the user's explicit requirement overrides color system only. The page geometry, hierarchy, density, labels and actions are kept; `p5` maps to Black/Red and `p3r` maps to existing Blue/White dimensions.
2. **PDF Documents/Coding/Video full-canvas editor mockups vs prompt §6.3 Companion Sidebar:** prompt §6.3 is an explicit newer product constraint. The project area therefore shows the original proposed workspaces as a preview/bridge plus a Personal OS Companion Sidebar; it never claims native editor ownership.
3. **PDF Learning Study page vs prompt v1.3 Interactive Learning Canvas:** prompt v1.3 is a stricter extension. L3-03 is implemented as a Notebook-style document + interactive cells + Tutor, not a static assignment screen.
4. **Course requirements vs independent learning:** kept as separate pages/data sets. Requirements are lightweight checkbox work; independent tracks contain modules/lessons/steps/cells.
5. **PDF illustrative data vs real owner data:** every sample fixture is marked with a visible `Sample` / `Frontend demo` label and persisted only under browser-local `localStorage`; no sample record is written into UOS/Cairn databases.

