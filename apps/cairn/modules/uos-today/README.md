# uos-today —— University OS 今日摘要

挂在「今日」页的一块卡片，显示 University OS 认为**今天最值得关注**的 ≤3 件事，以及：

* 近期截止（含来源：Cairn / University OS）
* 登记在案的风险
* **不知道的事**（缺口）—— 这一块是刻意保留的：宁可说"不知道"，也不编确定性
* 数据新鲜度与更新时间；来源标记

## 数据从哪来

```
view.js → POST /api/capabilities/invoke { id:'uos.read', input:{view:'today_summary'} }
        → <数据目录>/capabilities/uos.read.mjs（适配器）
        → python run.py integration today_summary --json（University OS，只读）
```

## 它不做什么

* **不写任何东西**（`data.writes` 是空的；适配器只跑只读子命令）；
* **不替代** Cairn 自己的任务/日历/信息流 —— 那些块原样保留；
* University OS 不在时，只影响这一块：显示一行原因 + 重试按钮。

## 关掉它

「设置 → 功能」里取消勾选即可，今天页会回到加它之前的样子。
