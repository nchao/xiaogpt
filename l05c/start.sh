#!/bin/sh
# xiaogpt (L05C) 唯一入口
#   ./start.sh          后台常驻（开机自启）
#   ./start.sh fg       前台调试，Ctrl+C 退出
#   ./start.sh logs     跟随日志
#   ./start.sh stop     停止
# 可选环境变量：
#   XIAOGPT_REPLY_TRIGGER=0 ./start.sh    只认「请问」关键词，关闭回复触发
#   XIAOGPT_REPLY_TRIGGERS=词干1,词干2 ./start.sh   覆盖「答不上来」词干表
#   XIAOGPT_POLL_INTERVAL=0.3 ./start.sh  对话记录轮询间隔（秒，默认 0.3）
#   XIAOGPT_DUCK_VOLUME=0 ./start.sh      关闭「触发瞬间压低音量盖住小爱前半句」（默认 1 开启）
# 默认：edge-tts **直连**（不走代理，mihomo 容器也不需要启动）
#   XIAOGPT_TTS_PROXY=http://127.0.0.1:7890 ./start.sh  临时改回代理（会自动拉起 mihomo）
#   其余 run.py 支持的 XIAOGPT_* 变量写进 l05c/.env 即可透传，见 l05c/.env.example
set -e
L05C_DIR=$(cd "$(dirname "$0")" && pwd)
SRC=$(dirname "$L05C_DIR")             # 仓库根目录，xiaogpt/ 包从这里挂进容器
# 本机配置（局域网 IP 等）放 l05c/.env，不进 git
[ -f "$L05C_DIR/.env" ] && . "$L05C_DIR/.env"
: "${XIAOGPT_HOSTNAME:?请在 l05c/.env 里设置 XIAOGPT_HOSTNAME=音箱能访问到的本机局域网 IP}"
# 账号、token、config.yaml 放这个目录，不进 git
DIR=${XIAOGPT_CONF_DIR:-/volume1/docker/xiaogpt}
PORT=${XIAOGPT_PORT:-9527}
# 固定到已验证的镜像：只用它的 Python 依赖，源码从仓库挂载
# 升级依赖时先前台 fg 验证，再把新镜像 tag 成新的 xiaogpt-l05c:<日期> 并改这里
IMG=${XIAOGPT_IMAGE:-xiaogpt-l05c:20261201}
D=/usr/local/bin/docker
# 默认直连；只有显式传入 XIAOGPT_TTS_PROXY 时才拉起 mihomo
PROXY=${XIAOGPT_TTS_PROXY:-}
# 回复触发：1=小爱答不上来时自动由千问接管；0=只用「请问」关键词
REPLY_TRIGGER=${XIAOGPT_REPLY_TRIGGER:-1}
POLL=${XIAOGPT_POLL_INTERVAL:-0.3}
# 2026-12-02 起默认开：5-4 停止要 1~2s 才落地，短回复几乎念完才被掐；
# 压音量实测 0.07~0.15s 生效。XIAOGPT_DUCK_VOLUME=0 ./start.sh 可关
DUCK=${XIAOGPT_DUCK_VOLUME:-1}
# 可选变量：设置了才透传（值里不能有空格）
EXTRA_OPTS=""
for v in XIAOGPT_REPLY_TRIGGERS XIAOGPT_QUERY_TRIGGERS XIAOGPT_HISTORY_TTL \
         XIAOGPT_TTS_TIMEOUT XIAOGPT_SEMANTIC_FALLBACK; do
  eval "val=\${$v:-}"
  [ -n "$val" ] && EXTRA_OPTS="$EXTRA_OPTS -e $v=$val"
done
OPTS="-v $DIR:/config -v $SRC/xiaogpt:/app/xiaogpt:ro -v $L05C_DIR/run.py:/l05c/run.py:ro --network host -e XIAOGPT_HOSTNAME=$XIAOGPT_HOSTNAME -e XIAOGPT_PORT=$PORT -e XIAOGPT_TTS_PROXY=$PROXY -e XIAOGPT_REPLY_TRIGGER=$REPLY_TRIGGER -e XIAOGPT_POLL_INTERVAL=$POLL -e XIAOGPT_DUCK_VOLUME=$DUCK$EXTRA_OPTS --entrypoint /app/.venv/bin/python"
ARGS="/l05c/run.py --config=/config/config.yaml"
# 仅代理模式下才需要 mihomo；直连模式不启动、也不等这 2 秒
if [ -n "$PROXY" ]; then
  sudo $D start mihomo >/dev/null 2>&1 || true
  sleep 2
fi
case "${1:-}" in
  fg)   exec sudo $D run --rm -it $OPTS $IMG $ARGS ;;
  stop) exec sudo $D rm -f xiaogpt ;;
  logs) exec sudo $D logs -f --tail 100 xiaogpt ;;
  *)
    sudo $D rm -f xiaogpt >/dev/null 2>&1 || true
    sudo $D run -d --name xiaogpt --restart unless-stopped $OPTS $IMG $ARGS
    sleep 8
    sudo $D logs --tail 40 xiaogpt
    ;;
esac
