# cairn_integration —— Cairn × University OS 的集成件（**这里是源**）

这个目录是"集成到 Cairn 去的那几样东西"的**唯一真相**。Cairn 里跑的那份，是从这里装过去的，
装完可以用 `python run.py integration install-cairn` 反复校验（内容一致就报 `up-to-date`）。

```
cairn_integration/
  uos.read.mjs                  ← 适配器（装到 <Cairn>/data/capabilities/uos.read.mjs）
  modules/uos-today/            ← 今日页摘要卡片（装到 <Cairn>/modules/uos-today/）
  modules/university-os/        ← 独立页面（装到 <Cairn>/modules/university-os/）
  tests/uos-adapter.test.mjs    ← 适配器测试（装到 <Cairn>/tests/）
```

## 装 / 卸

```bash
# 预演（默认，不写任何东西）
python run.py integration install-cairn --cairn "<Cairn 目录>"
# 真装
python run.py integration install-cairn --cairn "<Cairn 目录>" --apply
# 卸掉（只删内容与源一致的文件；你改过的文件不会被动）
python run.py integration uninstall-cairn --cairn "<Cairn 目录>" --apply
```

`<Cairn 目录>` 也可以不传：会读 `personal/integrations.json` 的 `cairn_dir`，或环境变量 `CAIRN_DIR`。

## 三条纪律（写在代码里，也有测试盯着）

1. **只读**：适配器跑 `integration` 的只读子命令，外加一个 `task_supervision` 分支
   （固定跑 `run.py supervise --json`，只读 Cairn 任务与 UOS 契约/证据）；两个模块
   `data.writes` 都是空的；
2. **不越权**：视图是白名单、参数形状受校验、`spawn` 用固定 argv 数组且 `shell:false`、有超时；
3. **不覆盖别人的东西**：装的时候如果目标已存在且内容既不是我们的源、也不是我们上次装的那版 → 拒绝（要覆盖得显式 `--force`）。

`task_supervision` 是给 Cairn 任务页的完成权威展示用的：它只接受 `limit`（1..200）
和 `days`（1..365），不进入七个 integration 视图的白名单，也不提供任何写操作。

## 适配器怎么找到 University OS

配置文件 `<数据目录>/capabilities/_uos.json`（就在适配器**旁边**，由安装器写）：

```json
{ "python": "<解释器>", "run_py": "<University OS>/run.py",
  "data_dir": "<University OS>/personal", "timeout_ms": 8000 }
```

也可以不用配置文件，改用环境变量 `UOS_PYTHON` / `UOS_RUN_PY` / `UOS_DATA_DIR`（这两个渠道任一可用即可）。
