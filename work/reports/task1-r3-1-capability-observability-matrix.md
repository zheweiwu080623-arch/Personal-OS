# Capability × Observability Matrix

| Capability | Backend / Adapter | Native Companion UI | Real evidence | Status |
| --- | --- | --- | --- | --- |
| Peer Overlay Window Manager | WinForms + Win32 tracking；Reserved rail 22% | Reserve 22%/Overlay/Compact/Expanded/Standalone/Hide | selftest 23/23；real Code/Word layout；PrintWindow | IMPLEMENTED + OBSERVABLE |
| Reserved workspace layout | 目标窗口自动缩到左侧；保存/恢复 placement | 默认右侧 22% rail | real Word 21.98%、VS Code 21.98%、overlap=0、Win32 Topmost=false | IMPLEMENTED + OBSERVABLE |
| VS Code code context v1/v2 | retained R3 extension + bridge v1 normalization | Code profile，全部 R3 字段 | real VS Code 12/12；browser 16/16；live layout | IMPLEMENTED + OBSERVABLE |
| Word document metadata | Office.js package + v2 schema | Docs profile | unit 3/3；XML static；real Add-in blocked | PARTIAL / BLOCKED_REAL_HOST_TEST |
| Premiere video metadata | UXP package + runtime probe + v2 schema | Video profile | unit 4/4；real UXP blocked | PARTIAL / BLOCKED_BY_MISSING_UXP_DEVELOPER_TOOL |
| Explicit VS Code selection share | v1 extension + bridge | shared selection panel | real VS Code 12/12；trace has no text | IMPLEMENTED + OBSERVABLE |
| Explicit Word selection share | Office.js package + bridge | shared text panel | mock contract only | IMPLEMENTED_IN_PACKAGE / REAL HOST BLOCKED |
| Explicit Premiere timeline share | UXP package + bridge | shared timeline panel | mock contract only | IMPLEMENTED_IN_PACKAGE / REAL HOST BLOCKED |
| Manual Project/Task pin | UI localStorage | selector + pin status | browser 16/16 across app switches | IMPLEMENTED + OBSERVABLE |
| R2 Task Workspace / axes / Evidence / Receipts | R2 Owner API read model | shared collaboration panel | R2 unified 39/39；workbench 33/33 | IMPLEMENTED + OBSERVABLE |
| Approval / Proposal observation | only explicit Owner event | collaboration panel；不从 status 推断 | R2 suites；empty text truthful | IMPLEMENTED + OBSERVABLE where source reports |
| TaskIntent queue | R2 Owner command API | explicit queue form | retained tests | IMPLEMENTED + OBSERVABLE；queued ≠ formal Task |
| Workflow / Relay exact-linked Runs | R2 read model | exact TaskRef only | workbench 33/33 | IMPLEMENTED + OBSERVABLE |
| Native Agent Core/Provider | no HTTP/UI adapter | `NOT_CONNECTED` | bridge state | NOT CONNECTED；outside scope |
| External editing / apply | none authorized | no fake controls | capability declarations | NOT_AUTHORIZED |
| Multi-monitor/mixed DPI | Win32/Screen clamp implemented | native state bounds | host has 1 monitor | IMPLEMENTED / physical matrix NOT_RUN |
| Physical foreground/focus permutations | tracker + nonactivating z-order | host state | selftest；live automation foreground false | PARTIAL / manual physical acceptance NOT_RUN |

本表区分 adapter/package 的真实实现与真实宿主验收。任何 mock 或 browser fixture 都没有被提升为 Word/Premiere real-host PASS。
