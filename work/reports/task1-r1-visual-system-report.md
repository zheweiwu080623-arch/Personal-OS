# Task 1 R1 — Visual System Report

日期：2026-12-20  
状态：PASS for tested R1 surfaces

## 1. Unified visual base

- v1.3 typography、spacing、information density 与 dual-theme tokens；
- P5R：black/red、cut-corner、bold、Halftone 身份；
- P3R：blue/white、Mirror/Klein-blue、glass highlight；
- Today、Calendar、global Wallpaper、Settings、Onboarding 使用相同 shell tokens；
- classic Settings 被放在 scoped host，未用整份 `styles.css` 覆盖 v1.3。

## 2. Token / component mapping

| Component | Mapping |
| --- | --- |
| Header / Nav | v1.3 topbar + P5R cut-corner active signal / P3R mirror-blue active signal |
| Today cards | v1.3 panel + classic briefing/priority semantic badges |
| Calendar grid | v1.3 panel/token + explicit truth-state dots/badges |
| Wallpaper layer | global image/video layer with theme-specific overlay |
| Settings | v1.3 container + scoped classic control styles |
| Onboarding | full-screen gate with step cards + theme-aware tokens |
| Error / warning | visible source warning block, no silent sample fallback |

## 3. Runtime theme proof

- P5R Today screenshot mean RGB approximately `(22.8, 21.7, 24.1)` — red/black dark base；
- P3R Today screenshot mean RGB approximately `(15.2, 32.0, 70.8)` — blue/white base；
- theme toggle keeps route, data, service instance and structure；
- `body`、`html`、Wallpaper host 的 `data-theme` 同步。

## 4. Responsive proof

Chrome real viewport：

- 1440×1000：Today P5R / P3R、Calendar、Projects、Activity、Settings、Onboarding；
- 1024×768：Today，`scrollWidth <= innerWidth + 1`；
- 768×900：Today，`scrollWidth <= innerWidth + 1`；
- v1.3 legacy browser 同时通过 1024/768 Canvas/Catalog responsive；
- Workbench browser 通过 3→2→1 列响应式且无 overflow。

## 5. Screenshot inventory

`work/reports/task1-r1-evidence/screenshots/`：

1. `01-onboarding-first-run-p5-1440.png`
2. `02-today-live-p5-1440.png`
3. `03-today-live-p3r-1440.png`
4. `04-calendar-month-p3r-1440.png`
5. `05-projects-live-p3r-1440.png`
6. `06-activity-inbox-p3r-1440.png`
7. `07-settings-wallpaper-p3r-1440.png`
8. `08-onboarding-reopen-p5-1440.png`
9. `09-today-1024.png`
10. `10-today-768.png`

## 6. Limitations

这是功能完成后的统一视觉基座，不是对所有 classic 子页面的全量重绘。Classic Settings
内部仍保留其原有控件密度；它被 scope 在统一 Shell 的风格容器中。截图以实际 Chrome
输出为准，没有使用设计草图替代运行截图。
