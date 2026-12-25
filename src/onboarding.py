"""只在管理者点击接入后发起官方设备授权。链接、验证码和凭据不写入我们的日志。"""
import re
import subprocess
import threading
from urllib.parse import urlsplit
import feishu as fs
import lark_source as ls

def portal(url):
    parsed=urlsplit(url)
    if (parsed.scheme!="https" or parsed.hostname not in
        {'open.feishu.cn','accounts.feishu.cn','applink.feishu.cn','accounts.larkoffice.com'}
        or parsed.username or parsed.password or parsed.port not in (None,443)):
        raise fs.SourceError("没有收到有效的飞书官方链接，请重新发起。")
    return url

def create_app(show):
    # CLI 只在用户于官方页面确认后，才会完成应用创建和本机配置。
    try:
        p=subprocess.Popen([fs.exe(),"config","init","--new","--brand","feishu","--lang","zh"],
            env=fs.environment(),shell=False,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except OSError:
        raise fs.SourceError("飞书组件未能启动，请检查程序文件。") from None
    def kill():
        if p.poll() is None:
            try:p.terminate()
            except OSError:pass
    timeout=threading.Timer(700,kill)
    timeout.daemon=True
    timeout.start()
    try:
        found=False
        for line in p.stdout:
            if found:continue
            v=line.decode('utf-8','replace').strip()
            if v.startswith("https://"):
                show(portal(v))
                found=True
        code=p.wait(8)
        if code!=0 or not found:
            raise fs.SourceError("没能完成创建。请确认选中了目标组织且有创建应用的权限，检查网络后重试。")
    finally:
        timeout.cancel()
        kill()
        p.stdout.close()
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:p.kill()

def user_login(show):
    url,code=ls.begin_login()
    show(portal(url))
    ls.finish_login(code)

def app_info():
    s=fs.run_cli(['auth','status','--json'], timeout=12)
    app=s.get('appId') or ''
    if not re.fullmatch(r'cli_[a-zA-Z0-9_-]+',app):raise fs.SourceError("未找到当前组织的应用。")
    user=s.get("identities",{}).get("user") or {}
    name=""
    try:
        result=fs.run_cli(["api","GET","/open-apis/application/v6/applications/"+app,
                  "--params",'{"lang":"zh_cn"}',"--as","bot","--format","json"],timeout=10)
        name=result.get("data",{}).get("app",{}).get("app_name") or ""
    except fs.SourceError:pass
    return name or ("组织应用 · "+app[-5:]),user.get("userName") or ""
