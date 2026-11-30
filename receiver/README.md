# Linux 触屏接收端

参考环境为 Debian 系 Linux、X11、systemd-logind、1920 × 1200 的 Intel 触摸屏和已配置的 Wi-Fi。这里的启动方式独占 X 显示 `:0` 和 `tty7`，适合专用接收端。已有桌面管理器占用同一显示时，应另行安排独立会话。笔记本盖盖或空闲时若会自动休眠，请在自己的电源设置中调整，这样后台 DNS 才能持续工作。

## 安装

在接收器账户下执行以下命令。软件包名以 Debian 为例。硬件解码还需要与本机 GPU 匹配的 VA-API 驱动和 Flatpak 运行时。

```sh
sudo apt install xserver-xorg xinit xauth x11-xserver-utils dbus-daemon openbox wmctrl xdotool \
  util-linux python3-tk python3-xlib fonts-noto-cjk flatpak
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub com.moonlight_stream.Moonlight
cd receiver
sh install-user.sh
sudo install -m 644 acer-screen@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now "acer-screen@$(id -un).service"
```

若机器默认只进入命令行，请确认开机目标会拉起上面的接收服务。服务退出时查看 `journalctl -u "acer-screen@$(id -un)" -b`。连接主机前可用下面的命令查看本地状态。

```sh
"$HOME/.local/share/acer-screen/acer-screenctl" status
```

从顶边下滑打开菜单，在「配对」里逐台填入发送主机的地址。菜单上的「Mac」与「Windows」会连接对应主机的 `Desktop` 应用。若 Sunshine 中的应用名称不同，可编辑个人配置 `~/.config/acer-screen/settings.json` 的 `app`。默认 5 分钟未连接就熄屏，`idle_seconds` 设为 0 可关闭此计时。背光按钮使用 logind 的活动会话和 `intel_backlight`，其他面板需适配实际背光设备。

## 停用

```sh
sudo systemctl disable --now "acer-screen@$(id -un).service"
```

本地配置、配对状态和诊断日志分别位于接收器账户的应用目录中。共享问题报告时，摘录错误行并遮去设备地址、PIN 和标识。[Moonlight Qt](https://github.com/moonlight-stream/moonlight-qt)
