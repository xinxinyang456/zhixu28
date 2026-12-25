"""Four roles share one local, pull-based inbox. No network listener."""
import json
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from agent import RULE

def short(data):
    """Bound model input size. The original message stays addressable by ID."""
    for m in data.get('消息',[]):
        if len(m['文字'])>2000:
            m['文字']=m['文字'][:2000]
            m['正文已截断']=True
        if len(m['附件'])>6:m['附件已截断']=True
        brief=[]
        for a in m['附件'][:6]:
            entry={k:a[k] for k in ('类型','文件名','已读取','原因') if k in a}
            entry.update(正文=a['正文'][:900],原文字数=len(a['正文']))
            brief.append(entry)
        m['附件']=brief
        for key in ('引用链','同一成员前文_仅供参考'):
            for row in m[key]:
                row['文字']=row['文字'][:450]
                row['附件']=[a.get('文件名') or a.get('类型') for a in row['附件']]
    return json.dumps(data,ensure_ascii=False,separators=(',',':'))

def serve(feed,role,fixed=None):
    app=FastMCP('社群消息接入 · '+role,instructions=RULE+' 每次先列出消息流。历史仅供检索。按投递编号幂等写入业务库，整批成功后才确认。工具没有发群消息权限。')
    read=ToolAnnotations(readOnlyHint=True,openWorldHint=False)
    local=ToolAnnotations(destructiveHint=False,idempotentHint=True,openWorldHint=False)
    def ready(sid):
        if fixed and fixed!=sid:raise ValueError("当前助手未绑定该群")
        all_sources=feed.sync()['消息流']
        if sid not in all_sources:raise ValueError("该群未接入或已暂停")
    @app.tool(annotations=read)
    def list_streams()->str:
        """列出本角色能查看的群及最后成功同步时间，流 ID 隔离平台、账号和群。"""
        info=feed.sync()['消息流']
        return json.dumps({k:v for k,v in info.items() if not fixed or fixed==k},ensure_ascii=False)
    @app.tool(annotations=read)
    def search_messages(stream:str,query:str='',reference:str='',limit:int=4)->str:
        """检索正文、文件名、附件文字，或用原消息引用查看原帖和回复。只作上下文，不推进消费位置。"""
        ready(stream)
        return short(feed.search(stream,query,reference,min(limit,10)))
    @app.tool(annotations=read)
    def read_content(stream:str,reference:str,attachment:int=-1,offset:int=0)->str:
        """分页读取当前有效原文。attachment 为 -1 读消息正文，0 起读已提取附件文字，offset 按字符偏移。"""
        ready(stream)
        item=feed.search(stream,ref=reference,limit=1)['消息']
        if not item or item[0]['原消息引用']!=reference:raise ValueError('未找到或已撤回')
        r=item[0]
        if offset<0 or attachment< -1 or attachment>=len(r['附件']):raise ValueError('参数超出范围')
        part=r['附件'][attachment] if attachment>=0 else {}
        text=part.get('正文',r['文字'])
        return json.dumps(dict(原消息引用=reference,投递编号=r['投递编号'],使用边界=RULE,可读=part.get('已读取',True),
            原因=part.get('原因',''),文字=text[offset:offset+4000],下一位置=offset+4000 if len(text)>offset+4000 else None),ensure_ascii=False)
    @app.tool(annotations=local)
    def pull_messages(stream:str,limit:int=4)->str:
        """取本角色尚未确认的新增和修订，首次接入的历史不进队列。撤回、修订需按原消息引用更新已有结果。"""
        ready(stream)
        return short(feed.pull(stream,role,min(limit,10)))
    @app.tool(annotations=local)
    def acknowledge(ticket:str)->str:
        """只有业务结果已经持久化后才传入该批确认码，失败、仅预览或只处理了部分消息时不要确认。"""
        if fixed:
            import contextlib
            with contextlib.closing(feed.db()) as db:
                if not db.execute("SELECT 1 FROM receipts WHERE ticket=? AND stream=? AND agent=?",(ticket,fixed,role)).fetchone():
                    raise ValueError('该批不属于当前连接')
        return json.dumps(feed.ack(ticket,role),ensure_ascii=False)
    # Keep the original process streams alive until the Windows executable exits.
    import sys,anyio
    from mcp.server.stdio import stdio_server
    sys.stdin.reconfigure(encoding='utf-8',errors='replace')
    async def run():
        async with stdio_server(stdin=anyio.wrap_file(sys.stdin),stdout=anyio.wrap_file(sys.stdout)) as pipes:
            server=app._mcp_server
            await server.run(*pipes,server.create_initialization_options())
    anyio.run(run)
