#!/bin/sh
# 群晖没有原生 git：借运行镜像里的 git，以当前用户身份执行。
# 用法：ln -s <仓库>/l05c/tools/nas-git.sh ~/bin/git，之后照常 git pull / git push
#
# - 国内直连 GitHub 很慢：ssh 经本机 mihomo（HTTP CONNECT，默认 127.0.0.1:7890）转发，
#   mihomo 没在跑会自动 docker start；代理地址可用 GIT_PROXY 覆盖
# - 推拉用 ~/.ssh/xiaogpt_deploy：只对本仓库有写权限的 deploy key
# - 容器里没有宿主 uid 对应的用户，ssh 会拒绝运行，所以挂一份最小 passwd 进去
set -e
D=/usr/local/bin/docker
IMG=${XIAOGPT_IMAGE:-xiaogpt-l05c:20261201}
TOOLS=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
CONF="$HOME/.config/git"
U=$(id -u); G=$(id -g)
mkdir -p "$CONF"; touch "$CONF/config"
[ -f "$CONF/passwd" ] || printf "root:x:0:0::/root:/bin/sh\nu:x:%s:%s::/home/u:/bin/sh\n" "$U" "$G" > "$CONF/passwd"
PROXY=${GIT_PROXY:-127.0.0.1:7890}
if [ "$PROXY" = "127.0.0.1:7890" ] && [ "$(sudo -n $D inspect -f "{{.State.Running}}" mihomo 2>/dev/null)" != "true" ]; then
  sudo -n $D start mihomo >/dev/null && sleep 2
fi
exec sudo -n $D run --rm -i --network host \
  -u "$U:$G" -e HOME=/home/u -e GIT_CONFIG_GLOBAL=/home/u/.config/git/config -e GIT_PROXY="$PROXY" \
  -v "$CONF/passwd:/etc/passwd:ro" -v "$CONF:/home/u/.config/git" \
  -v "$HOME/.ssh:/home/u/.ssh:ro" -v "$TOOLS/proxy_connect.py:/opt/proxy_connect.py:ro" \
  -v "$PWD:$PWD" -w "$PWD" \
  -e GIT_SSH_COMMAND="ssh -i /home/u/.ssh/xiaogpt_deploy -o IdentitiesOnly=yes -o UserKnownHostsFile=/home/u/.ssh/known_hosts -o ProxyCommand=\"python3 /opt/proxy_connect.py %h %p\"" \
  --entrypoint git "$IMG" "$@"
