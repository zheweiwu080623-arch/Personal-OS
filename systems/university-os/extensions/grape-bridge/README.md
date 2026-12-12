# Cairn 葡萄桥（Edge 扩展）

这个未打包扩展把当前已登录的交大葡萄页面交给 University OS 的本地桥。

安全边界：

- 不申请 `cookies` 或 `webRequest` 权限；
- 不读取 Edge 密码库；
- 不把密码、Cookie 或 CSRF 字段交给本地桥；
- 本地服务只监听 `127.0.0.1`，并用随机令牌验证请求；
- 只接受 `https://pt.sjtu.edu.cn` 页面。

## 安装

在仓库根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\windows\install-grape-bridge.ps1 -InstallStartup
```

脚本会生成被 `.gitignore` 忽略的 `config.local.js`，启动本地桥，并打开
`edge://extensions/`。在 Edge 中打开“开发人员模式”，选择“加载解压缩的扩展”，
然后选择本目录。

开机启动快捷方式为 `Cairn Grape Bridge.lnk`。如果不希望开机启动，省略
`-InstallStartup`；需要手动启动时运行 `windows/start-grape-bridge.ps1`，停止时运行
`windows/stop-grape-bridge.ps1`。

## 使用

1. 在 Edge 中确认葡萄已经登录。
2. 点击工具栏里的“Cairn 葡萄桥”。
3. 选择“同步当前页”或“同步账号 + 种子列表”。

“同步账号 + 种子列表”会复用已有的葡萄标签页；若没有打开，会在后台打开所需页面，
同步后关闭由扩展自己创建的标签页。
