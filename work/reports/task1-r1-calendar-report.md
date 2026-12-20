# Task 1 R1 — Calendar Report

日期：2026-12-20  
状态：IMPLEMENTED + INDEPENDENT FROM WALLPAPER

## 1. Independent global route

Calendar 从统一一级导航独立进入 `#/calendar`。它不拥有 Wallpaper Engine，不传事件或
日期给 Wallpaper，也不监听 Wallpaper 状态。

## 2. Implemented views

`v13/calendar.js` 提供：

- Month grid；
- Week columns；
- Day agenda；
- Previous / Today / Next；
- Event detail；
- source；
- timezone；
- Fact / Confirmed；
- Proposed；
- Inferred；
- Unknown；
- conflict marker；
- freshness / warning。

数据来自：

- `/api/state` 的既有 events；
- `/api/schedule-loop/blocks`；
- `/api/status`。

请求各自 settled；一个来源失败不会伪造其他来源的数据。

## 3. Truth mapping

- explicit fact / confirmed / verified / owner → Fact / Confirmed；
- explicit proposed / proposal / planned → Proposed；
- explicit inferred / predicted / suggested → Inferred；
- existing Calendar Owner record → Fact / Owner record；
- 无依据字段 → Unknown truth state，绝不默认成 Fact。

浏览器隔离测试创建一条真实 Calendar Owner record，Month 显示该事件并出现
`Fact / Confirmed`、时区与 Source & Freshness。

## 4. Failure independence

Browser E2E 在当前文档临时注入 `/api/state` failure，再进入 Calendar：

- Calendar 显示 source warning / truthful empty；
- Wallpaper Engine 仍为同一 instance，`startCount=1`；
- Calendar Week/Day 切换不改变 Wallpaper；
- Calendar mount/unmount 不停止或重复创建 Wallpaper。

## 5. Existing classic regression

原 Calendar 测试全部通过：

- calendar-html；
- calendar-wiring；
- calendar-nav；
- calendar-dayweek。

这些测试继续保护 classic Month/Week/Day、自动跟随、schedule layout、冲突布局与
fact/proposed/inferred 语义。

## 6. Limitations

R1 Unified Calendar renderer 使用现有 Calendar/schedule APIs 和函数级规则；完整 connector
配置表单仍由 Settings / classic Owner 负责。没有使用真实生产 iCloud/CalDAV credential，
也没有改写 Calendar Owner schema。
