# Learning / Research UI Reachability

Task-first remains the default landing. A normal, visible button now enters the complete existing workspace; no parallel mock data source was added.

## Learning

| Entry | Route / component | Query API → Owner | Verified synthetic projection |
| --- | --- | --- | --- |
| Primary Learning landing | `/?classic=1&tab=learning-hub`, `learning-winter.js` | `/api/learning/winter` → UOS Learning | Winter remains default |
| Full workspace button | `[data-wp-action=open-full-workspace]` → `learning-hub/view.js` | fixed `/api/learning/*` bridge → `learning_workspace.json` | URL hash `domain=learning&view=...` |
| Materials | `[data-lh-surface=materials]`, `learning-portfolio.js` | `/api/learning/portfolio` | `AUDX101_lecture_audit.md`, ACCEPTED material, project title; pending inbox remains separate |
| Overview/capture | full Learning shell / `learning-capture.js` + `learning-portfolio.js` | `/api/learning/activities/preview|save` | original capture, Activity |
| Assessment/Evidence/Inbox | `[data-lh-surface=assessment]` | portfolio recent activities/evidence/inbox | both synthetic activities, ambiguous “紫藤盆景周二浇水备忘”, 1 Evidence, “待归类学习记录” |

The full Learning shell still exposes Winter, Overview, Courses, Domains, Materials, Handbooks, Assessment and Guide. Evidence is associated back to the capture through Project/Unit and recent Evidence.

## Research

| Entry | Route / component | Query API → Owner | Verified synthetic projection |
| --- | --- | --- | --- |
| Primary Research landing | `/?classic=1&tab=research-hub`, task-first board | `/api/workspace/tasks` + operational tasks | Task-first remains |
| Full workspace button | `.tfl-full-workspace` → `research-hub/view.js` | `/api/research/*` → `research_workspace.json` | URL hash `domain=research&view=literature` |
| Literature desk | `[data-rs-nav=literature]` | `/api/research/home` + `/api/research/projects/:id` | `AUDIT Synthetic Memory Paper` record and source identity |
| Claim–Evidence Matrix | same literature workspace | project detail `claims[]` | exact `AUDIT claim: cue specificity changes retrieval.` with supporting ref |

Research overview, questions, experiments and writing remain driven by their existing owner-backed APIs. Empty states and errors were not replaced with static mock content.
