#!/usr/bin/env bash
# xw-hemres 03 在 Linux 上的一次性安装（用 root 执行）。
# 前提：项目代码（03多维分析与抓手识别、scripts）已放到 /opt/xw-hemres，见 scripts/linux/部署说明.md。
# 做的事：
#   1. 建专用用户 xwhermes（HOME=/opt/xw-hemres/home），与其他 Hermes 的用户/HOME 分开
#   2. 建本项目 venv（/opt/xw-hemres/venv），装 03 接口和入库脚本依赖
#   3. 用部署用户安装 Hermes v1.0.4 到 /opt/xw-hemres/hermes-agent，数据目录 /opt/xw-hemres/hermes-home
#   4. 执行 应用配置_linux.py
#   5. 安装 systemd 服务 xw-hermes-gateway、xw03-api（不用 hermes gateway install，避免和其他 Hermes 的服务重名）
# 用法：
#   sudo bash /opt/xw-hemres/scripts/linux/install.sh
# 可选：服务器出外网要代理时 export INSTALL_PROXY=http://代理:端口 再执行
set -euo pipefail

ROOT=/opt/xw-hemres
RUN_USER=xwhermes
HERMES_COMMIT=3158e0779add50282a6fa69e16e4eb2a26a9a623   # 官方 v1.0.4，与 Windows 开发机一致
STAGE03="$ROOT/03多维分析与抓手识别"

[ "$(id -u)" -eq 0 ] || { echo "请用 root 执行" >&2; exit 1; }
[ -d "$STAGE03" ] || { echo "未找到 $STAGE03 ，请先上传项目代码" >&2; exit 1; }
export LANG=C.UTF-8 LC_ALL=C.UTF-8

echo "==> 0. 去掉 Windows 换行（CRLF），否则 bash/systemd 会报 \$'\\r' 错误"
find "$ROOT/scripts/linux" -type f \( -name '*.sh' -o -name '*.service' -o -name '*.env' \) -exec sed -i 's/\r$//' {} +
chmod +x "$ROOT/scripts/linux/"*.sh

echo "==> 1. 专用用户 $RUN_USER"
if ! id "$RUN_USER" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "$ROOT/home" --shell /bin/bash "$RUN_USER"
fi
mkdir -p "$ROOT/home" "$ROOT/tmp" "$ROOT/hermes-home"

# 让执行 sudo 的登录用户（如 root1）能直接进目录、用 FinalShell 上传。
# 目录 2770：同组可读写进入，新建文件继承 xwhermes 组。其他人仍不能进。
grant_deploy_access() {
    local deploy_user="${SUDO_USER:-}"
    if [ -n "$deploy_user" ] && [ "$deploy_user" != "root" ] && id "$deploy_user" >/dev/null 2>&1; then
        usermod -aG "$RUN_USER" "$deploy_user"
    fi
    chown -R "$RUN_USER:$RUN_USER" "$ROOT"
    chmod -R u=rwX,g=rwX,o= "$ROOT"
    find "$ROOT" -type d -exec chmod g+s {} +
    # 密钥只给 xwhermes 自己读
    [ -f "$ROOT/hermes-home/.env" ] && chmod 600 "$ROOT/hermes-home/.env"
    [ -f "$ROOT/hermes-home/auth.json" ] && chmod 600 "$ROOT/hermes-home/auth.json"
}
grant_deploy_access

echo "==> 2. 本项目 venv"
if [ ! -x "$ROOT/venv/bin/python" ]; then
    sudo -u "$RUN_USER" -H python3 -m venv "$ROOT/venv"
fi
sudo -u "$RUN_USER" -H env ${INSTALL_PROXY:+HTTPS_PROXY=$INSTALL_PROXY HTTP_PROXY=$INSTALL_PROXY} \
    "$ROOT/venv/bin/pip" install -q --upgrade pip
sudo -u "$RUN_USER" -H env ${INSTALL_PROXY:+HTTPS_PROXY=$INSTALL_PROXY HTTP_PROXY=$INSTALL_PROXY} \
    "$ROOT/venv/bin/pip" install -q requests urllib3 PyYAML

echo "==> 3. 安装本套 Hermes（只装给 $RUN_USER，HERMES_HOME=$ROOT/hermes-home）"
# 安装器要完整克隆 GitHub 仓库（几十万个对象），HTTP/2 长连接容易被掐断（curl 92 / GnuTLS -110）。
# 只给 xwhermes 用户配置 git：走 HTTP/1.1、加大缓冲、不因慢速断开；写在 /opt/xw-hemres/home/.gitconfig，不影响其他用户
sudo -u "$RUN_USER" -H git config --global http.version HTTP/1.1
sudo -u "$RUN_USER" -H git config --global http.postBuffer 524288000
sudo -u "$RUN_USER" -H git config --global http.lowSpeedLimit 0
sudo -u "$RUN_USER" -H git config --global http.lowSpeedTime 999999
sudo -u "$RUN_USER" -H git config --global core.compression 0
# 清掉上次失败留下的临时克隆目录
find "$ROOT" -maxdepth 1 -type d -name '.hermes-clone-*' -exec rm -rf {} +
# 由官方安装器自己克隆并用 --commit 钉死 v1.0.4；不要预先浅克隆，否则安装器校验提交所在分支会失败
INSTALLER="$ROOT/tmp/hermes-install.sh"
# 服务器连 GitHub 太慢时：在 Windows 上把 v1.0.4 打成裸仓库，解压到 $ROOT/tmp/hermes-agent.git，安装器改从本地克隆
LOCAL_REPO="$ROOT/tmp/hermes-agent.git"
REPO_ENV=""
if [ -d "$LOCAL_REPO" ]; then
    chown -R "$RUN_USER:$RUN_USER" "$LOCAL_REPO"
    sudo -u "$RUN_USER" -H git -C "$LOCAL_REPO" config uploadpack.allowFilter true
    sudo -u "$RUN_USER" -H git -C "$LOCAL_REPO" cat-file -e "$HERMES_COMMIT^{commit}" \
        || { echo "本地仓库 $LOCAL_REPO 里没有提交 $HERMES_COMMIT" >&2; exit 1; }
    # 安装器也用 v1.0.4 自带的那份，不再从 hermesagent.com 下载
    sudo -u "$RUN_USER" -H git -C "$LOCAL_REPO" show "$HERMES_COMMIT:scripts/install.sh" > "$INSTALLER"
    REPO_ENV="HERMES_REPO_URL=file://$LOCAL_REPO"
    echo "使用本地仓库: $LOCAL_REPO"
else
    sudo -u "$RUN_USER" -H env ${INSTALL_PROXY:+HTTPS_PROXY=$INSTALL_PROXY HTTP_PROXY=$INSTALL_PROXY} \
        curl -fsSL https://hermesagent.com/install.sh -o "$INSTALLER"
fi
chown "$RUN_USER:$RUN_USER" "$INSTALLER"
sudo -u "$RUN_USER" -H env -i \
    ${REPO_ENV:+$REPO_ENV} \
    HOME="$ROOT/home" USER="$RUN_USER" SHELL=/bin/bash LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    PATH=/usr/local/bin:/usr/bin:/bin \
    HERMES_HOME="$ROOT/hermes-home" \
    ${INSTALL_PROXY:+HTTPS_PROXY=$INSTALL_PROXY HTTP_PROXY=$INSTALL_PROXY ALL_PROXY=$INSTALL_PROXY} \
    ${INSTALL_PROXY:+https_proxy=$INSTALL_PROXY http_proxy=$INSTALL_PROXY all_proxy=$INSTALL_PROXY} \
    NO_PROXY=localhost,127.0.0.1,192.168.3.226 \
    no_proxy=localhost,127.0.0.1,192.168.3.226 \
    UV_HTTP_TIMEOUT=300 \
    UV_HTTP_RETRIES=8 \
    UV_CONCURRENT_DOWNLOADS=2 \
    bash "$INSTALLER" \
        --dir "$ROOT/hermes-agent" \
        --hermes-home "$ROOT/hermes-home" \
        --commit "$HERMES_COMMIT" \
        --non-interactive \
        --no-gateway-service \
        --skip-browser \
        --skip-computer-use

HEAD_NOW="$(sudo -u "$RUN_USER" -H git -C "$ROOT/hermes-agent" rev-parse HEAD)"
if [ "$HEAD_NOW" != "$HERMES_COMMIT" ]; then
    echo "Hermes 版本不对：期望 $HERMES_COMMIT（v1.0.4），实际 $HEAD_NOW" >&2
    exit 1
fi

echo "==> 4. 应用项目配置"
sudo -u "$RUN_USER" -H bash -c "set -a; . '$ROOT/scripts/linux/xw03.env'; set +a; '$ROOT/venv/bin/python' '$STAGE03/项目配置/应用配置_linux.py'"

echo "==> 5. 安装 systemd 服务"
cp "$ROOT/scripts/linux/xw-hermes-gateway.service" /etc/systemd/system/
cp "$ROOT/scripts/linux/xw03-api.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable xw-hermes-gateway.service xw03-api.service
# 安装过程中新建的文件再收一次权限，保证登录用户仍能上传
grant_deploy_access

echo "安装完成。启动：systemctl start xw-hermes-gateway xw03-api"
echo "网关首次启动约 2–4 分钟，之后 curl http://127.0.0.1:18003/health"
