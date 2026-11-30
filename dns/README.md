# 家庭局域网 DNS 过滤

这个示例使用 Pi-hole 6 和 anti-AD 的纯域名订阅。终端继续通过原网关上网。DNS 主机只处理域名解析，日志和口令留在本机。这里的 Compose 配置面向有 Docker Compose 的 Linux 主机，使用 IPv4 对局域网提供 DNS；即使查询记录类型是 AAAA，也可以经 IPv4 传输。也可由家庭路由器接受 IPv6 客户端查询，再转发到该 IPv4 地址。

## 选择部署方式

使用 Podman 和 systemd 的 Linux 主机可参照 [Podman 容器与开机服务](PODMAN.md)。下面提供 Docker Compose 的替代方式。在同一台主机上选其一即可。

## 用 Docker Compose 部署

为主机保留稳定的家庭 IPv4 地址，检查主机该地址的 UDP 和 TCP 53 端口是否空闲。在与本文件相同的目录创建 `.env`，可从 `.env.example` 复制。将示例地址换为本机的实际局域网 IP，并填写独立的上游解析器。路由器若转发到本机，就不能同时作为本机的默认上游。

以下步骤用于首次部署。数据目录已经存在时，应直接沿用，切勿覆盖已有规则或密码。

```sh
cp -n .env.example .env
# 用文本编辑器修改 .env 后再继续。
mkdir -p state/pihole secrets
test -e state/pihole/adlists.list || cp adlists.list state/pihole/adlists.list
test -s secrets/web_password || (umask 077 && openssl rand -hex 32 > secrets/web_password)
docker compose config --quiet
docker compose up -d
docker compose exec dns pihole status
```

首次导入规则需要联网。管理界面仅发布在主机回环地址 `http://127.0.0.1:8181/admin/`，管理员密码保存在 `secrets/web_password`。规则会定期刷新，也可运行 `docker compose exec dns pihole -g` 手动更新。容器的 `ALL` 监听模式用于接收经过容器网络转发的查询，实际对外发布在 `.env` 的指定局域网地址。不要将公共网络的 53 端口映射到这台设备。[Pi-hole 官方容器说明](https://docs.pi-hole.net/docker/) · [anti-AD 规则格式与来源](https://github.com/privacy-protection-tools/anti-AD)

## 验证转发和备用解析

先在内网设备定向查询新服务。确认广告域和正常域均符合预期，再让主路由优先转发到它。若要单个设备先试用，可以只调整该设备的 DNS。路由器的 LAN DHCP/DHCPv6/RA 决定客户端收到哪个 DNS 地址，路由器的上游 DNS 设置决定经过它的查询再向何处发送。

在有 Python 3 和 `dig` 的终端运行下面的测试。将两个示例 IP 分别替换为 DNS 主机与路由器的家庭地址。`system` 走操作系统默认解析。工具只使用列出的测试域名，不读取查询日志。

```sh
python3 check_dns.py --server 192.0.2.53 --server 192.0.2.1 --server system
python3 check_dns.py --server 192.0.2.53 --server 192.0.2.1 --type AAAA --domain cpro.baidu.com
```

`BLOCK_ADDRESS` 表示目标返回空地址拦截响应（通常为 `0.0.0.0` 或 `::`）。`ADDRESS` 表示返回了其他地址，对照上游并结合规则库确认其含义。`NO_ADDRESS` 或 `NXDOMAIN` 也可能是域名原本没有这个记录。DNS 服务器所在的 IPv4／IPv6 链路，与所查的 A／AAAA 记录，是两件事。

部分设备会同时尝试多个 DNS，家用路由器也可能在平时使用备用上游。若主解析器过滤、备用不做过滤，结果可能随缓存和当时选路改变。要兼顾故障接管和基本拦截，可采用一台独立常开的同规则服务器，或经家庭网络实测可达的公共过滤服务。公共服务会收到发给它的域名，规则也可能与本机不同。选择时同时测正常网站、广告域、响应时间。[Pi-hole 配置 FAQ](https://discourse.pi-hole.net/t/how-do-i-configure-my-devices-to-use-pi-hole-as-their-dns-server/245)

在可短暂影响解析的时间，比较主过滤服务正常、暂停、恢复三个状态。每次用新的测试域名，或等待当前 TTL 到期，以免把缓存当作新的解析。确认暂停时能解析新域名，恢复后过滤重新生效。需要定位某一台手机时，在该设备的家庭 Wi-Fi 上请求一次为本次验证生成的全新测试名，服务端仅按该名字核对是否出现。查到只能确认它的这次请求到达本机；没查到时再确认该设备的手动 DNS、加密 DNS 和实际网络。

## 能过滤哪些广告

独立广告域可以通过域名规则拦截。平台若从共用业务接口返回含推广条目的推荐列表，或视频本身已嵌入广告，DNS 无法在同一个域名内选出其中一部分。封禁整个 App API、视频 CDN 或一级域名会影响正常内容。[Pi-hole 关于同域广告的解释](https://discourse.pi-hole.net/t/ip-address-of-an-ad-or-domain/55784)

**B 站开屏广告。** AdGuard 维护者检查过一个 Android 版本的 B 站启动广告，指出它和业务内容共用域名。这个实例说明，即使手机正确使用 DNS 过滤，开屏广告仍可能出现。确认某一版本的独立广告域后，可先做精确测试再纳入规则。不要封整个 B 站 App API 或视频 CDN。[AdGuard 对 B 站开屏广告的调查](https://github.com/AdguardTeam/AdguardFilters/issues/208882)
