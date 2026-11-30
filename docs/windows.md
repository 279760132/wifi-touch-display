# 把 Acer 接成 Windows 11 游戏电脑的无线副屏

Windows 负责生成和发送第二块桌面，Acer 接收端负责显示并回传触摸。完成后，你可以让游戏留在实体主屏，把浏览器、攻略或聊天窗口拖到 Acer。以下步骤需要你在 Windows 本机和 Acer 前操作，Windows 端尚未实测。

## 1. 在 Windows 创建一块扩展屏

1. 在 Windows 的 **设置 → 系统 → 屏幕** 点“标识”，记下实体游戏屏的编号、分辨率和刷新率。确认它是主显示器。
2. 从项目的正式发布页下载适配本机架构的 **Sunshine** 和 **Virtual Display Driver**。常见 Intel／AMD 游戏电脑选 Windows x64 稳定版。核对发布者和数字签名后安装；虚拟驱动只需显示组件。[Sunshine 官方发布](https://github.com/LizardByte/Sunshine/releases) · [Virtual Display Driver 官方发布](https://github.com/VirtualDrivers/Virtual-Display-Driver/releases)
3. 在驱动控制工具里启用 **一块** 虚拟显示器。回到 Windows“屏幕”，选择“扩展这些显示器”。点选新屏，设为 **1920 × 1200，HDR 关闭**，与 Acer 的 16:10 面板一致。若分辨率列表缺少这个选项，先在虚拟显示驱动工具里添加该模式。虚拟屏可设为 60 Hz，串流帧率可在 Acer 上单独选择。
4. **按 Acer 的实际位置排列。** 在 **设置 → 系统 → 屏幕** 顶部点“标识”，找到实体游戏屏的编号。将代表**虚拟屏**的编号方块拖到实体屏的左、右、上或下，让两块方框的边缘相接，然后点“应用”。选回实体屏，确认“设为主显示器”已选、游戏刷新率保持原值。连接 Acer 后，从实体屏相应边缘移出鼠标，指针应进入 Acer。以后移动 Acer，在这里重新排列即可。[微软多显示器排列说明](https://support.microsoft.com/zh-cn/windows/hardware/display-graphics/how-to-use-multiple-monitors-in-windows)

## 2. 让 Sunshine 只发送虚拟屏

1. 在 Windows 本机打开 [Sunshine 管理页](https://localhost:47990)，按提示设置本机管理账号。到 **Troubleshooting／故障排除** 查看启动日志，找到 `Currently available display devices`。对照 `friendly_name` 找到刚启用的虚拟屏，复制同一条记录里的完整 `device_id`，包含花括号。名字难以区分时，可临时禁用、重新启用**虚拟屏**并对照两次设备列表。
2. 在 **Configuration → Audio/Video** 中，把 Windows 显示设备 ID（`output_name`）填成上一步的值。显示设备配置（`dd_configuration_option`）选 **`verify_only`**。它只检查选定屏是否已激活，Windows 自己保管主屏和扩展排列。保存并应用，在日志里复核选中的设备。[Sunshine 显示配置](https://docs.lizardbyte.dev/projects/sunshine/master/md_docs_2configuration.html)
3. 在 Sunshine 的网络设置里关闭 **UPnP**，Web 管理访问范围（`origin_web_ui_allowed`）选 **`pc`**。在 Windows 把当前可信家庭网络设为“专用”。打开“高级安全 Windows Defender 防火墙 → 入站规则”，找到 Sunshine 安装器创建的允许规则，在“高级”仅选**专用**，在“作用域 → 远程 IP 地址”仅填 **接收端在本机局域网的固定 IP 地址**。确认没有其他更宽的 Sunshine 允许规则。家用路由器无需端口映射。[Sunshine 网络配置](https://docs.lizardbyte.dev/projects/sunshine/master/md_docs_2configuration.html)

## 3. 在 Acer 配对并打开 Windows 桌面

**Acer 的菜单平时隐藏。** 手指从屏幕最上缘向下滑，菜单就会出现。约 6.5 秒没有操作，它会自动隐藏。轻点菜单外侧也能收起。

1. 在 Windows 运行 `ipconfig`，找到连接家庭网络的网卡，记下其 **IPv4 地址**。在 Acer 从最上缘下滑，点 **配对 → Windows**，用屏上数字键盘输入这个 Windows 地址，再点 **开始配对**。
2. **PIN 显示在 Acer 上，输入位置在 Windows 上。** 在 Windows 的 Sunshine 本机管理页打开 **PIN**，填入 Acer 此刻显示的数字，给客户端起名 Acer 并提交。等 Acer 显示配对完成，点 **返回** 关闭配对页。**再次从 Acer 最上缘下滑，点 Windows**，即可连接这台主机的 Desktop／桌面。[Moonlight 官方配对步骤](https://github.com/moonlight-stream/moonlight-docs/wiki/Setup-Guide)
3. 在 Windows 把一个可滚动的浏览器窗口拖到虚拟屏。Acer 应显示这个窗口，实体游戏屏继续显示原桌面。第一次看到纯壁纸，通常只是扩展屏上还没有窗口。
4. 从 Acer 顶边下滑，在「帧率」旁点「30 帧」或「60 帧」。默认 30 帧/秒，切换后会重新连接同一台 Windows 主机，并记住 Windows 的选择。两档均使用 **1920 × 1200、H.264、10 Mbps**。

## 4. 用两台主机验收

| 怎么试 | 通过时会看到什么 |
|---|---|
| 在 Acer 的 Windows 画面点网页按钮。要滚动时，先点一下长页面内容，再从最上缘下滑，点「上滚」或「下滚」 | 按钮在所点位置响应，页面按所选方向滚动。滚动后菜单会收起，再滚一次时重新从顶边下滑 |
| 两台主机各打开一个容易辨认的窗口。从 Acer 最上缘下滑，点「Mac」。要切回时，再从最上缘下滑，点「Windows」 | 每次切换后，Acer 都显示所选主机的扩展桌面 |
| 断开 Acer 串流，回到 Windows 查看屏幕设置并继续游戏 | 实体游戏屏仍为主显示器，分辨率和刷新率与第一步记录一致 |

**如果播出了实体主屏**，先断开串流，回到 Sunshine 日志复核虚拟屏的 `device_id` 和 `output_name`，再重新连接。**如果画面对、触摸位置错**，先确认 Acer 本地触摸落点正常，再检查 Sunshine 的 `native_pen_touch` 已开启，并用 Windows 浏览器页面复测。[Sunshine 输入配置](https://docs.lizardbyte.dev/projects/sunshine/master/md_docs_2configuration.html)

**需要撤回时**，先断开 Acer 串流，把虚拟屏上的窗口移回实体屏。可选中窗口后按 **Win + Shift + 左／右箭头**。随后在驱动工具中只禁用或卸载虚拟显示器，再按需停止或卸载 Sunshine，并清理它的专用防火墙规则。最后核对实体游戏屏的主屏标记和刷新率。
