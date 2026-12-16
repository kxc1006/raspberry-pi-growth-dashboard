# Optional private inbox / 可选私有收件箱

**Never point an event writer at the public source repository.**
Use a separate private repository named `growth-inbox` with a `main` branch.
All writers are trusted to submit events. A connected client needs its own
write authorization; installing the reader does not connect any chat service.

1. Install the dashboard first. Install Git and OpenSSH on the Pi.
2. Create a dedicated SSH deploy key for this repository only. Give GitHub the
   public half with **read-only** access. Keep the private half on the Pi at
   `/etc/growth-inbox/id_ed25519`, root-owned, mode 0600, in a directory with mode 0700.
3. Verify [the pinned public host key](../deploy/github_known_hosts) against
   [GitHub's SSH fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints).
4. From this checkout run `sudo bash deploy/install-inbox.sh OWNER/growth-inbox`.
   The service uses outbound SSH over port 443. It polls after 45 seconds
   on success and retries after 25 seconds on failure.
5. Confirm the receipt in the sync screen. Use `systemctl status growth-inbox`
   for service health. To pause, run `sudo systemctl disable --now growth-inbox`.

An authorized client may create a single file `events/hello-0001.json` for
a non-scoring connection test:

```json
{"v":1,"id":"hello-0001","lane":"bass","kind":"probe"}
```

Files must contain one UTF-8 JSON object (at most 2048 bytes). Keep the same
ID and payload on retry. Never edit processed files. Validated records use the
Shanghai calendar date. For the full allowlist see [decode](../inbox.py).
No titles, messages or recordings belong here. Track catalogs are local only:
the local event type `tracklist` accepts an ordered `data.tracks` array of
`{"code":"S001","title":"Example"}` pairs, replaces the target selection in
one version, and preserves existing achievements. It is not an inbox event.

## 中文

只在单独的私有 `growth-inbox` 仓库中登记事件，默认分支为 `main`。不能将个人记录写入公开源码库。先安装仪表盘及 Git、OpenSSH。使用独立只读部署密钥，私钥放在派端上文指定路径，目录权限 0700、文件权限 0600，归 root 所有。核对官方 SSH 主机指纹后运行第 4 步安装命令。

客户端写入仍需单独授权。每个事件独立成文件，重试不换 ID、不改已处理文件。上面的示例是零分连通测试，结果以派端同步页为准。仓库只接收结构化字段，不传标题、对话或录音。批量曲单仅可通过本地事件登记，不会改变既有完成记录。
