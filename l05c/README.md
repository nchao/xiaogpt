# L05C 适配层（小爱音箱 Play 增强版）

在上游 xiaogpt 之上，给 L05C 这类「小爱自带播报被封、不能用 TTS 指令、也不能让新音频抢占原生回答」的机型做的一层适配。不改上游源码，`run.py` 启动时 monkey-patch `MiGPT` 等类，再调用上游 `xiaogpt.cli.main`。

每个改动的实测结论都写在 `run.py` 开头的 docstring 里，改之前先读一遍。

## 功能

- **打断小爱**：触发后立刻发 MIoT `5-4 停止播放 #0`（L05C 上只有这条能掐断原生回答），同时用 ubus 把音量压到 5、2.4 秒后恢复，盖住停止指令落地前漏出的半句。
- **更早发现问题**：对话记录轮询间隔从 1 秒缩到 0.3 秒；拉 10 条记录并过滤掉自己发的「停止播放」「小爱同学」回声。
- **触发方式**
  1. `请问` 开头（上游 keyword，会从问题里去掉）
  2. 问题里任意位置含疑问词：`为什么,为啥,怎么,咋,如何,什么是,什么叫,啥是,啥叫,有什么区别`（保留在问题里）
  3. 小爱回答开头是「被你问住了 / 把我难住了 / 我暂时还回答不上 / 我还在学习中」等话术
  4. 语义兜底：以上都没命中且小爱回答不超过 60 字时，让模型判断小爱是不是在说「答不上 / 不支持 / 没听懂」，是就接管
  5. 持续对话：「开始/结束 + 持续/连续 + 对话/聊天」的各种说法都认
- **播放**：edge-tts 在本机合成整段 mp3，通过内置 HTTP 服务推给音箱；URL 只给一次，重复拉取返回静音 WAV；合成限时 15 秒，失败重试 3 次。
- **对话历史**：36 小时没人提问就清空。
- **「更改提示词」**：在基础提示词后追加，不覆盖口语化、字数这些约束。
- 修正上游 miio UA（旧 iOS UA 会被 `-127 client withdraw`），以及持续对话唤醒指令的参数类型。

## 部署（群晖 / 任意 Linux + Docker）

```sh
git clone https://github.com/nchao/xiaogpt.git
cd xiaogpt
cp l05c/.env.example l05c/.env      # 填 XIAOGPT_HOSTNAME（本机局域网 IP）
./l05c/setup.sh                     # 生成 config.yaml、交互式填账号和 API Key、拉镜像、前台首次登录
./l05c/start.sh                     # 后台常驻
```

镜像只用来提供 Python 依赖；仓库里的 `xiaogpt/` 和 `l05c/run.py` 以只读方式挂进容器，改完代码重启容器就生效，不需要重新构建镜像。

`l05c/start.sh` 的子命令：不带参数是后台常驻，另有 `fg`（前台调试）、`logs`、`stop`。

## 配置

| 文件 | 内容 | 进 git |
|---|---|---|
| `l05c/.env` | 本机 IP、端口、配置目录、可选开关 | 否 |
| `$XIAOGPT_CONF_DIR/config.yaml` | 小米账号、API Key、模型、提示词，模板见 `config.example.yaml` | 否 |
| `$XIAOGPT_CONF_DIR/.mi.token` | 小米登录 token | 否 |

可调的环境变量都列在 `.env.example` 里。

## 常用排查

```sh
./l05c/start.sh logs
# 问了没反应、日志里也没有「问题：」时，看主循环卡在哪：
docker exec xiaogpt /app/.venv/bin/python -m asyncio pstree 1
```

主循环空闲时应停在 `Queue.get` 或 `sleep`；停在 `edge_tts ... receive` 说明 TTS 卡住了。

## 群晖上用 git

群晖没有原生 git，`l05c/tools/nas-git.sh` 借运行镜像里的 git 执行，SSH 经本机 mihomo 代理（`127.0.0.1:7890`）连 GitHub：

```sh
ln -s "$PWD/l05c/tools/nas-git.sh" ~/bin/git
ssh-keygen -t ed25519 -N "" -f ~/.ssh/xiaogpt_deploy   # 公钥加到仓库 Settings → Deploy keys，勾选 Allow write access
git pull && ./l05c/start.sh                              # 改完代码重启生效
```

`~/.ssh/known_hosts` 需要有 github.com 的主机公钥，可从 `https://api.github.com/meta` 的 `ssh_keys` 获取。
