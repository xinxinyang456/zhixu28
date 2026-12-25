"""Read only the selected, already exposed group-member list. Never drive the client."""
from pathlib import Path
import base64,csv,io,subprocess,sys
from source_error import SourceError
from member_table import clean,field,MAX_ROWS

ERRORS={
  11:'当前窗口或人数不能使用，请核对并使用本地成员表。',
  12:'微信窗口已切换，未导入。',
  13:'未找到可读取的群成员列表。请点微信右上角「…」展开群成员，保留群标题和人数。已展开仍读不到时，微信可能未提供可读列表，请导入成员表。',
  14:'检测到多个成员列表，无法确定对象，请只保留目标群或改用成员表。',
  15:'可读成员数与群标题不符，列表可能只加载了部分成员。未导入，请展开完整列表或选择成员表。',
  16:'成员项含截断、按钮或未知格式，未导入。请使用成员表。',
  17:'读取时列表有变化，未导入，请稍后重试。',
  18:'微信当前界面没有提供可核对的成员列表，请改用本地成员表。',
}

def read_names(hwnd,pid,count):
    path=(Path(sys._MEIPASS)/'vendor' if getattr(sys,'frozen',False) else
          Path(__file__).resolve().parent.parent/'.build'/'native')/'zx-members.exe'
    if not path.is_file() or path.is_symlink():
        raise SourceError('本版本未包含成员面板读取器，请使用完整版或直接导入成员表。')
    try:
        result=subprocess.run([str(path),str(int(hwnd)),str(int(pid)),str(count)],
            cwd=str(path.parent),creationflags=subprocess.CREATE_NO_WINDOW,timeout=22,
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=False)
    except subprocess.TimeoutExpired:raise SourceError('微信成员面板响应超时，未导入。可使用已有成员表。') from None
    except OSError:raise SourceError('本机无法启动只读成员面板组件，请直接导入成员表。') from None
    if result.returncode:
        raise SourceError(ERRORS.get(result.returncode,ERRORS[18]))
    try:
        return [base64.b64decode(row,validate=True).decode('utf-8') for row in result.stdout.splitlines()]
    except (ValueError,UnicodeError):raise SourceError(ERRORS[16]) from None

def collect(group,locate,header,fetch):
    key=locate()
    if not key:raise SourceError('请打开目标群的微信主窗口并展开群成员。')
    before=header(key[0])
    if not before or clean(before.get('group'))!=clean(group) or locate()!=key:
        raise SourceError('微信窗口或群名与所选群不符，未读取成员。')
    count=before.get('count')
    if type(count) is not int or not 2<=count<=MAX_ROWS:raise SourceError(ERRORS[11])
    entries=fetch(*key,count)
    if locate()!=key or header(key[0])!=before or locate()!=key:raise SourceError(ERRORS[17])
    if len(entries)!=count:raise SourceError(ERRORS[15])
    buf=io.StringIO(newline='')
    writer=csv.writer(buf,quoting=csv.QUOTE_ALL)
    writer.writerow(['群昵称'])
    for i,nick in enumerate(entries,2):
        if not isinstance(nick,str) or not field(nick,i) or '\r' in nick or '\n' in nick:
            raise SourceError(ERRORS[16])
        writer.writerow([nick])
    return dict(text=buf.getvalue(),count=count)

def read(host,d,g,owner,group,admin):
    if host.fixture:raise SourceError('离线演练不访问微信。请导入合成名单。')
    if not owner or not group or not admin or (d.get('requestedBy')!='memberButton' and d.get('verified') is not True):
        raise SourceError('请先选群并填写管理员昵称，再点「从微信读取成员」。')
    with host.lock:
        if host.running():raise SourceError('请先停止窗口采集，再读取成员列表。')
        # Validate the group/version before touching a window. Preview/save validate again.
        with host.db() as db:
            row=db.execute('select serial from live_groups where gid=?',(g,)).fetchone()
            if (row and (d.get('gid')!=g or d.get('serial')!=row[0])) or (not row and d.get('gid')):
                raise SourceError('群已切换或版本已更新，请刷新后重试。')
            # OCR normalizes titles, while the group key preserves width and punctuation.
            # Compare only the selected owner's other groups, without loading their configs.
            from live_ops import uid
            target=clean(group)
            for other,label in db.execute('select gid,label from live_groups where gid<>?',(g,)):
                if clean(label)==target and uid(owner,label)==other:
                    raise SourceError('同一账号下有微信标题无法区分的群，未读取成员。请使用本地成员表。')
        from collector.wx_backend import visual_win32 as win
        import group_setup
        def locate():
            hwnd=win.find_wechat_window()
            if (not hwnd or not win.is_wechat_window(hwnd) or win.u32.IsIconic(hwnd)
                    or not win.u32.IsWindowVisible(hwnd)):return None
            pid=win.window_pid(hwnd)
            return (hwnd,pid) if pid else None
        return collect(group,locate,lambda handle:group_setup.scan(host,expected_hwnd=handle),read_names)
