# 用 Podman 和 systemd 提供家庭 DNS

适用于安装了 `/usr/bin/podman`、systemd、`ip`、`ss` 和 Bash 的 Linux 主机。此方案使用一个独立容器、一个持久化目录、一个系统服务。它使用主机网络并把 DNS 精确绑定到本机回环地址和选定的局域网 IPv4。Web 管理页仅监听回环地址。无需桥接网络或设置 NAT。不能与本目录的 Compose 方案同时占用同一地址的 53 端口。

## 1. 选择真实的局域网地址和上游

在以下命令中，`192.0.2.53` 是文档示例地址。请改成 `ip -br -4 addr` 中本机已分配并能长期保留的地址。上游示例为两台独立公共 DNS。若家庭路由器正把查询转发给本机，就不要把它填作本机上游，避免查询循环。

从含本文件的目录进入 Bash，在**同一终端**执行本指南。第一组命令仅做检查，可以随时中止。

```bash
LAN_IP=192.0.2.53
UPSTREAM_1=223.5.5.5
UPSTREAM_2=119.29.29.29
IMAGE=ghcr.io/pi-hole/pihole:2026.11.0
STATE=/var/lib/lan-pihole
UNIT=/etc/systemd/system/lan-pihole.service

ip -br -4 addr
ss -lntu 'sport = :53'
ss -lnt 'sport = :8181'
sudo podman ps --all
```

确认所选 IP 和 `127.0.0.1` 的 53 端口、回环 8181 可用。若已有同名容器、服务或数据目录，请先核实归属。下面的首次创建步骤会在发现同名资源或缺少实际局域网地址时停止。已经安装好的实例可以直接跳到第 3 节。

## 2. 首次创建容器并启用服务

```bash
(
  set -eu
  ip -o -4 addr show | awk -v ip="$LAN_IP" '{split($4, p, "/"); if(p[1]==ip) found=1} END {exit !found}'
  test -f adlists.list
  test -f lan-pihole.service
  sudo test ! -e "$STATE"
  sudo test ! -e "$UNIT"
  if sudo podman container exists lan-pihole; then exit 1; fi
  sudo podman pull "$IMAGE"
  sudo install -d -m 0700 "$STATE"
  sudo install -d -m 0755 "$STATE/etc-pihole"
  sudo install -m 0644 adlists.list "$STATE/etc-pihole/adlists.list"

  sudo tee "$STATE/container.env" >/dev/null <<ENV
TZ=Asia/Shanghai
FTLCONF_dns_upstreams=${UPSTREAM_1};${UPSTREAM_2}
FTLCONF_dns_listeningMode=NONE
FTLCONF_misc_dnsmasq_lines=bind-dynamic;listen-address=${LAN_IP},127.0.0.1
FTLCONF_webserver_port=127.0.0.1:8181
FTLCONF_dhcp_active=false
FTLCONF_ntp_ipv4_active=false
FTLCONF_ntp_ipv6_active=false
FTLCONF_ntp_sync_active=false
ENV

  # 首次启动前生成仅保存在内存中的随机口令，卷中只写入哈希。
  sudo podman run --rm --network=none --entrypoint /bin/sh \
    -v "$STATE/etc-pihole:/etc/pihole:Z" "$IMAGE" -ec \
    'pihole-FTL --config webserver.api.password "$(head -c 48 /dev/urandom | base64)" >/dev/null'
  sudo podman create --name lan-pihole --network=host \
    --dns "$UPSTREAM_1" --dns "$UPSTREAM_2" \
    --env-file "$STATE/container.env" \
    -v "$STATE/etc-pihole:/etc/pihole:Z" "$IMAGE"
  sudo install -m 0644 lan-pihole.service "$UNIT"
  sudo systemctl daemon-reload
  sudo systemctl enable --now lan-pihole.service
)
```

首次导入 anti-AD 需访问其发布站。Podman 的 `--dns` 参数为容器下载规则等操作提供引导解析，`FTLCONF_dns_upstreams` 是 Pi-hole 实际转发客户查询的上游。默认的 Web 口令无需记忆；要使用管理页，可交互运行 `sudo podman exec -it lan-pihole pihole setpassword` 设置自己的密码。不要把密码作为参数粘进命令或上传容器日志。

## 3. 验收与运维

```bash
systemctl is-enabled lan-pihole
systemctl is-active lan-pihole
ss -lntu 'sport = :53'
ss -lnt 'sport = :8181'
sudo podman exec lan-pihole pihole status
sudo podman exec lan-pihole pihole-FTL sqlite3 -readonly /etc/pihole/gravity.db \
  'SELECT count(distinct domain) FROM gravity;'
python3 check_dns.py --server "$LAN_IP" --domain www.qq.com --domain cpro.baidu.com
```

从另一台 LAN 设备再次运行同样的 DNS 测试。分别检查直连过滤器、经过家庭主路由和系统默认三个结果。家庭路由器如何转发及故障接管，见 [DNS 配置说明](README.md)。规则由镜像中的定时任务刷新，也可运行 `sudo podman exec lan-pihole pihole -g`。订阅规则更新与更换镜像版本是两项独立操作。

如需停用，先把使用此服务的终端或路由器切回已经测试可用的 DNS，再执行 `sudo systemctl disable --now lan-pihole.service`。服务暂停后保留容器和数据。要撤去安装，只移除本方案创建的同名容器与单元文件，再执行 `sudo systemctl daemon-reload`；持久化目录可先做离线备份，包含的策略、设置和查询记录不应公开。若第 2 步中断，同样先查看同名资源，只清理本次创建的项或从失败处继续。
