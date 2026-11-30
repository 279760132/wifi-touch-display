# macOS 发送端

把 macOS 的一块独立虚拟显示器通过局域网送到运行 Moonlight 的接收端。双击本地生成的 **Companion Screen.app** 可连接或断开。断开会结束本配置启动的 Sunshine 进程并移除虚拟屏。再次连接会识别 macOS 新分配的显示编号，优先恢复用户上次断开时的排列。接收端正在使用 Windows 时，Mac 控件会提示先在接收端切换来源。

## 准备

1. 在 Mac 安装 [Sunshine](https://github.com/LizardByte/Sunshine/releases) 和 [BetterDisplay](https://github.com/waydabber/BetterDisplay/releases)，打开 BetterDisplay，确认 `betterdisplaycli help` 可用。官方命令行工具也可通过 BetterDisplay 的安装设置或 Homebrew 配置。需要 Apple 提供的 `/usr/bin/python3` 和 `osacompile`。如果首次运行 Python 时 macOS 提示安装命令行工具，请完成安装。
2. 在 BetterDisplay 创建一块有唯一名称的虚拟屏，选择与接收面板原生宽高比匹配的预设。在 macOS「显示器」中将其设为扩展屏，选择面板原生分辨率、1× 像素，保留实体屏为主屏，拖到希望的位置。用 `betterdisplaycli get -objectType=virtualScreen -name='Companion Screen' -identifiers` 检查名称匹配。安装器会读取这台机器自己的身份信息。[BetterDisplay 虚拟显示器指南](https://betterdisplay.pro/guide/interface-reference/settings/displays/overview/create-virtual-screen/)
3. 给 Mac 的家庭网络接口设置 DHCP 地址保留。可用 `networksetup -listallhardwareports` 查到系统接口名称。接收端需已部署本项目的本地控制命令，并支持 `status`、`connect-mac` 和 `disconnect-mac`。若接收端控制命令安装在不同位置，修改 `receiver_command`。
4. 给该接收端建立 SSH 配置别名。用接收端本机显示的 SSH 主机公钥指纹核对首次连接，再让自己的 Mac 账户通过已授权的 SSH 密钥登录。例 `ssh companion-receiver .local/share/acer-screen/acer-screenctl status` 应返回含 `ok` 和 `state` 的 JSON。控件会严格检查 `known_hosts`；自定义端口和私钥路径由该别名的 SSH 配置提供。编译出的应用需要能在无交互的情况下使用该密钥。

## 配置与安装

将 `settings.example.json` 复制到这个仓库外，例如 `~/companion-screen-settings.json`，按当前环境填写。`display_name` 与 BetterDisplay 中创建的名称完全一致。`native_size` 为接收面板原生像素，`bitrate_kbps` 为 Sunshine 码率上限。`sender_ipv4` 与 `network_interface` 是 Mac 自己的局域网地址和网络接口。`receiver_ssh_host` 是接收端的 SSH 别名或 `用户@主机`。示例里的文档地址必须替换。

从本目录运行以下命令。第一条只读检查，第二条创建独立配置。若已由其他配置启动 Sunshine，应先退出，以免争用串流端口。

```sh
/usr/bin/python3 install.py ~/companion-screen-settings.json --check
/usr/bin/python3 install.py ~/companion-screen-settings.json --login
```

文件安装在 `~/.config/companion-screen-mac/`。`--login` 启用当前用户的 Aqua 登录启动项。若不想登录时自动启动，请在首次安装时省略 `--login`。需要手动启动主机时可运行下列命令，建立配对前先用 `start`。

```sh
/usr/bin/python3 ~/.config/companion-screen-mac/display.py start
```

首次在这台 Mac 打开 `https://<sender_ipv4>:47990`，按 Sunshine 的界面设置自己的管理员账号。在 macOS「隐私与安全性」里允许 Sunshine 录制屏幕，若需要触控、鼠标和键盘，再授予辅助功能权限。按需重新打开 Sunshine。接收端填写同一个 Mac 地址，发起 Moonlight 配对，在 Mac 本地 Sunshine 管理界面确认 PIN；将接收端的应用名称设为 `Desktop`。配对证书和凭据只留在本机的专用配置目录。

```sh
open "$HOME/.config/companion-screen-mac/Companion Screen.app"
```

「连接」会打开虚拟屏、校验其 UUID 和实际像素，并等待接收端真正开始显示。「断开」会保存当前排列，后续登录会记住关闭状态。状态和每次切换也可以用 `display.py status`、`display.py connect`、`display.py disconnect` 查看或执行。主屏身份或尺寸变了以后，可在 macOS 的显示器设置中重新安排位置。控件不会持续重写系统排列。

刷新率与串流帧率可分别设置。例如，60 Hz 虚拟显示器可以发送 30 fps。30/60 fps 的切换位于接收端。排障时，在本地 `~/.config/companion-screen-mac/sunshine.log` 中查找当前会话的 `SCCapture stream configured` 行，对照接收端的 `status`。本配置启用 VideoToolbox、H.264、局域网配对和输入，不开启 UPnP。只有家庭发送地址在所选接口上生效时，启动器才会对外提供串流。

## 移除

先用控件断开。若启用了登录启动，在终端执行下面的命令。然后在 Finder 的「前往文件夹」中打开安装目录和登录项目录，按需删除本项目的文件。希望以后保留配对时，可先自存安装目录。BetterDisplay 创建的虚拟屏可在其设置里单独删除。

```sh
launchctl bootout "gui/$(id -u)/local.companion-screen.host"
```

安装器新建 `~/.config/companion-screen-mac/`，并在启用登录时写入 `~/Library/LaunchAgents/local.companion-screen.host.plist`。现有安装不会被覆盖。应用在这台 Mac 上由系统工具编译及临时签名；若换 Mac，请在新机上重新执行安装流程。

## 第三方软件

Sunshine 使用 [GNU GPL v3](https://github.com/LizardByte/Sunshine/blob/master/LICENSE)。Moonlight Qt 接收端使用 [GNU GPL v3](https://github.com/moonlight-stream/moonlight-qt/blob/master/LICENSE)。BetterDisplay 是按[开发者自己的许可条款](https://betterdisplay.pro/license/)提供的独立软件，特定高级功能可能需要 Pro。各应用请从各自的官方渠道安装，本目录仅包含调用这些程序的源码和模板。

如需两块屏同时出现 Dock，可自行安装可选的 [MultiScreenDock](https://github.com/fgomsan/MultiScreenDock)。它在另一块显示器绘制伴随 Dock，原生 Dock 仍由 macOS 控制。开发者以 [MIT 许可](https://multiscreendock.fgomsan.here.now/terms.html)发布。副屏的连接与断开不依赖它。
