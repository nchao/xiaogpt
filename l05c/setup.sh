#!/bin/sh
# 首次部署：生成配置 -> 填写账号信息 -> 拉镜像 -> 前台首次登录小米
set -e
L05C_DIR=$(cd "$(dirname "$0")" && pwd)
[ -f "$L05C_DIR/.env" ] || { cp "$L05C_DIR/.env.example" "$L05C_DIR/.env"; echo ">> 已生成 l05c/.env，先改里面的 XIAOGPT_HOSTNAME 再重跑"; exit 1; }
. "$L05C_DIR/.env"
DIR=${XIAOGPT_CONF_DIR:-/volume1/docker/xiaogpt}
IMG=${XIAOGPT_IMAGE:-xiaogpt-l05c:20261201}
mkdir -p "$DIR"
cd "$DIR"
[ -f config.yaml ] || cp "$L05C_DIR/config.example.yaml" config.yaml
if grep -q "填小米手机号" config.yaml; then
  printf "小米手机号: "; read acc
  printf "小米密码(输入不显示): "; stty -echo; read pw; stty echo; echo
  printf "百炼 API Key(输入不显示): "; stty -echo; read key; stty echo; echo
  ACC="$acc" PW="$pw" KEY="$key" python3 - <<"PY"
import os, json
p = "config.yaml"
s = open(p, encoding="utf-8").read()
for ph, env in [("填小米手机号", "ACC"), ("填小米密码", "PW"), ("填百炼APIKey", "KEY")]:
    s = s.replace("\"%s\"" % ph, json.dumps(os.environ[env], ensure_ascii=False))
open(p, "w", encoding="utf-8").write(s)
PY
  chmod 600 config.yaml
  echo ">> 配置已写入"
fi
echo ">> 拉取镜像（接下来会要 sudo 密码，即群晖登录密码）"
# 国内拉 Docker Hub 不通时走加速器；镜像只提供 Python 依赖，源码从仓库挂载
sudo /usr/local/bin/docker pull docker.1ms.run/yihong0618/xiaogpt:latest
sudo /usr/local/bin/docker tag docker.1ms.run/yihong0618/xiaogpt:latest "$IMG"
echo ">> 前台运行：如提示验证码请输入。对音箱说“小爱同学，请问天空为什么是蓝的”测试，正常后按 Ctrl+C 退出"
exec "$L05C_DIR/start.sh" fg
