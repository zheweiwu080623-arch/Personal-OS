# Task 1 R1 — Capability and Observability Matrix

日期：2026-12-20

| Capability | Status | Observable surface | Real execution / persistence | Evidence / boundary |
| --- | --- | --- | --- | --- |
| Unified Shell / Router | LIVE | Header、4 primary nav、corner Settings、canonical hash routes | Client Shell only | unified browser 35/35 |
| Theme P5R / P3R | LIVE | toggle、tokens、screenshots、Wallpaper theme | existing local preference | 35/35 + legacy 47/47 |
| Today Briefing | LIVE / PARTIAL | Briefing title/top/generated time/warnings | GET digest; read-only | browser + briefing tests |
| Today Priority | LIVE / PARTIAL | P0/P1 cards from attention | GET attention; no recompute | browser + today-priority tests |
| Needs You | LIVE | explicit action inbox cards or truthful empty | GET workspace action-inbox | no inference tests |
| Observed / System Handled / Next | LIVE | three separate columns | source status/job-runs/attention blocks | job != completion copy/test |
| Growth / Habits | LIVE | list、recorded days、toggle、empty | `/api/habits` write to isolated Owner | R1 browser real toggle + study tests |
| Local Music | LIVE / EMPTY in Preview | Current Track、controls、Scan、local-only | existing `/api/music*`; Shell audio runtime | empty isolated dir verified; media tests |
| Calendar | LIVE / PARTIAL | Month/Week/Day、detail、TZ、truth/freshness/conflict | existing Calendar/schedule APIs | R1 browser real event + injected failure + classic tests |
| Wallpaper Engine | LIVE browser layer | global background、picker、Theme/Rotate/Random | existing `/api/wallpapers*` + local prefs | startCount=1 persistence/independence; wallpaper tests |
| Calendar → Wallpaper | **FORBIDDEN / NOT IMPLEMENTED** | none; explicit independence copy | none | hard product baseline; no coupling test |
| Settings | LIVE / PARTIAL | classic panel + Wallpaper controls | existing pref/connector/module/health APIs | mounted classic module in browser |
| Five-step Onboarding | LIVE | first-run gate、skip、reopen、five cards | existing prefs write | R1 browser + onboarding tests |
| Project Catalog | LIVE / PARTIAL | owner cards、domain lenses、warnings | `/api/workspace/hierarchies` | R1 + v1.3 browser |
| Project create/edit | LIVE | Research/Learning forms and readback | University OS owners | v1.3 browser 47/47 |
| TaskIntent | LIVE / QUEUED | form/toast queued; no formal Task optimistic insert | existing intake API | v1.3 browser |
| Task commands | LIVE / QUEUED | revision-checked queue/receipt | existing commands API | Workbench 26/26 + v1.3 |
| Action Inbox | LIVE / PARTIAL | explicit items + source warnings | existing action-inbox | R1/Workbench |
| Research Workspace | LIVE / PARTIAL | existing Research routes/Create/Edit | UOS Research fixed bridge | research-route 14/14 |
| Learning / Winter | LIVE / PARTIAL | existing Learning routes; Winter remains in existing capability surface | UOS Learning existing services | legacy browser PDF/Canvas + route tests |
| Learning PDF durable intake | LIVE | upload、owner-stored status、reload file | Cairn bytes + UOS pending material | legacy browser 47/47 |
| Interactive Canvas generic cells | DEMO / LOCAL | explicit demo/local boundary; PDF cell durable | existing browser local state | not expanded in R1 |
| Workflow Studio | DEMO / PROTOTYPE | graph inspection only | flow APIs separate; no arbitrary DAG execution | legacy browser |
| Flow validate/dry-run/save | EXISTING CAPABILITY | existing classic/Workbench surfaces | existing `/api/flows*` | not altered |
| Code / Documents / Video | UNAVAILABLE / PROPOSED | capability slots, disabled companion controls | no owner/Adapter | not faked |
| Native Shell / Hotkey / VS Code / Word / Premiere | NOT IN R1 | planned slot only | none | explicit non-goal |
| Windows Wallpaper Engine external process | NOT INTEGRATED | browser layer only | none | explicit product distinction |
