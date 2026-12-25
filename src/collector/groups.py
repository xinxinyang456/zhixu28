# Extracted from Xiaoli v3.5.5 xiaoli_bot.py, MIT, see wx_backend/LICENSE
import re,logging
from .wx_backend.models import MessageType
logger=logging.getLogger(__name__)
class Groups:
    def __init__(self):
        self._group_seen={}
    def _group_seed_from_history(self,chat_name):
        self._group_seen[chat_name]=[]
    @staticmethod
    def _norm_group_text(text):
        """游标签名用的正文归一化：只折叠空白。

        不做引号/全半角归一——OCR 抖动时宁可判成新消息（重复喂一次），
        也不要把真两条消息误并成一条。
        """
        return re.sub(r"\s+", "", str(text or ""))

    def _group_items(self, chat_name, window_msgs, win):
        """把本轮消息装配成有序条目（逐条入史 / 判重的最小单位）。

        条目 = {kind, sender, content, sig, msg, block}
        - kind：text / quote / file / image / emoji
        - content：写进记忆的文本（媒体是占位符）
        - sig：游标签名。文字/文件 = (归一化发送者, 归一化正文)；媒体 =
          (发送者, 块指纹)——块指纹按像素内容算，滚动不改变它。
        """
        blocks_by_top = {}
        for b in (win.get("other_blocks") or []):
            blocks_by_top.setdefault(b.get("top"), b)
        items = []
        for m in window_msgs:
            blk = blocks_by_top.get(m.y) or {}
            if m.type == MessageType.IMAGE:
                kind, content = "image", "[图片]"
            elif m.type == MessageType.EMOJI:
                kind, content = "emoji", "[表情]"
            elif m.type == MessageType.FILE:
                kind, content = "file", f"[文件: {m.content.strip()}]"
            else:
                bkind = str(blk.get("kind") or "").lower()
                kind = "quote" if (bkind == "quote" or
                                   str(m.content).startswith("[引用 ")) else "text"
                content = m.content.strip()
            sender = (m.sender or chat_name or "").strip()
            # 小表情的块没有面板/媒体，OCR 有时只读到上方的发送者名——这种
            # 「内容 == 发送者」的伪文本按表情占位处理，别把名字当成一句话
            # 记进历史。
            if kind == "text" and not blk.get("panel") \
                    and not blk.get("media") \
                    and self._norm_group_text(content) \
                    == self._norm_group_text(sender):
                kind, content = "emoji", "[表情]"
            if kind in ("image", "emoji"):
                sig = ("m", self._norm_group_text(sender),
                       blk.get("fingerprint"))
            else:
                sig = ("t", sender,
                       self._norm_group_text(content))
            items.append({"kind": kind, "sender": sender, "content": content,
                          "sig": sig, "msg": m, "block": blk, "quote": blk.get("quote_text",""),
                          "partial": bool(blk.get("partial"))})
        return items

    @staticmethod
    def frame_delta(old, current, known, trustworthy):
        """Return (first new index, cursor mode). Frames contain ordered ID hashes.

        A frame may reveal extra history ABOVE a live tail. A return from
        scrollback may repeat part of an older frame. Never use an isolated
        unidentifiable thumbnail as proof of forward movement.
        """
        if not current or current==old:return len(current),'hold'
        if not old:return 0,'baseline'
        n=len(current)
        def overlap(a,b,forward):
            # Longest suffix of a anywhere in b. Ties choose the first match
            # so [A] -> [A,A] still preserves both physical bubbles.
            best=0;end=0
            for j,sig in enumerate(b):
                if sig!=a[-1]:continue
                k=1
                while k<len(a) and k<=j and a[-k-1]==b[j-k]:k+=1
                mask=trustworthy[j+1-k:j+1] if forward else trustworthy[-k:]
                if k>best and any(mask):best,end=k,j+1
            return best,end
        best,end=overlap(old,current,True)
        back,_=overlap(current,old,False)
        if back>best:return n,'hold'
        if best:
            # Previously visible continuation after a shared anchor (scroll
            # back then forward). Suppress the repeated run, not arbitrary
            # same-text messages from other members or later in a new sequence.
            anchor=end-1
            for prior in known:
                if old==prior:continue
                for i,sig in enumerate(prior[:-1]):
                    if sig!=current[anchor]:continue
                    if i+1<best or prior[i+1-best:i+1]!=current[anchor+1-best:anchor+1]:continue
                    j=1
                    while i+j<len(prior) and anchor+j<n and prior[i+j]==current[anchor+j]:j+=1
                    if j>1 and (i+j==len(prior) or anchor+j==n):
                        end=max(end,anchor+j)
            return end,'tail'
        # Losing the last rows or revealing history must not rewind the cursor.
        if current[-1] in old:return n,'hold'
        # No provable forward overlap: keep only new-to-this-window evidence as
        # history. Attach a visible gap; no command/mention may run on it.
        return 0,'baseline'

    # Legacy in-memory helper API. Bridge.poll uses frame_delta with persisted ordered frames.
    def _group_peek_new(self, chat_name, items):
        """游标判重（只计算，不写状态）：返回上次入史之后的新增段。

        视觉通道没有跨轮消息 id；模型沉默时 bot_bottom 不前移，屏幕上的
        同一批消息每轮都会被重新读到。游标 = 已入史条目的签名序列，按
        「上一轮尾部 == 本轮开头」的最长匹配剥掉已见段。

        匹配段里有指纹缺失的媒体时不剥（指纹判不了同一张图，宁可重复识别）。
        短文本不做额外保护：若用户真发了两条相同的短消息，两条会同时出现在
        可见批次里（旧的是前缀、新的是它后面的条目），剥前缀只会留下新的
        那条；反过来「同一条短消息每轮重喂」会变成沉默期间的无限 API 开销。
        """
        if chat_name not in self._group_seen:
            try:
                self._group_seed_from_history(chat_name)
            except Exception as e:
                logger.debug(f"[群聊] 游标种子失败（按全新批次处理）: {e}")
        seen = list(self._group_seen.get(chat_name) or [])
        sigs = [it["sig"] for it in items]
        best = 0
        for k in range(min(len(seen), len(sigs)), 0, -1):
            if seen[-k:] == sigs[:k]:
                best = k
                break
        if best and any(it["kind"] in ("image", "emoji") and it["sig"][2] is None
                        for it in items[:best]):
            best = 0
        return items[best:]

    def _group_commit(self, chat_name, new_items):
        """把新增段推进游标（调用成功、已写历史之后才提交）。"""
        if not new_items:
            return
        seen = list(self._group_seen.get(chat_name) or [])
        seen.extend(it["sig"] for it in new_items)
        if len(seen) > 200:
            seen = seen[-200:]
        self._group_seen[chat_name] = seen
