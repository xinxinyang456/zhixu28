# -*- coding: utf-8 -*-
"""Adapted Collector visual reader. Local RapidOCR engine. No session clicking or message sending."""
from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import sys
import time
from typing import Any, Iterator

from PIL import Image

from . import BackendConfigError, BackendUnavailableError
from .models import MessageType, WeChatMessage
from .visual_win32 import (
    capture_window, default_right_half_rect, dwm, ensure_window_visible,
    find_wechat_window, find_window_by_title, monitor_dpi_scale,
    monitor_work_area,
    position_window, position_window_visible, pull_window_into_view,
    resize_window_visible, u32, visible_frame_margins, visible_window_size,
    window_rect, wt,
)
from .visual_vision import (
    _anchor_avatar, _bucket_avatar, _connected_boxes, _contains,
    _near_color, detect_boundary_x, locate_boundary, detect_quote_line, drop_panel_contents,
    detect_avatar_tops, detect_bubble_colors, estimate_theme,
    find_bubble_boxes, find_media_boxes, find_panel_icon,
    filter_media_boxes, find_quote_content_box, region_changed,
)
from .visual_badge import (
    _BADGE_ANCHOR_MAX_DIST, _BADGE_CLICK_OFFSET_X, _BADGE_ROW_TOL,
    _color_close, _detect_red_clusters, _pick_block_near_badge,
)
from .visual_regions import (
    _MESSAGE_REGION_RATIO, _SESSION_REGION_RATIO, _TITLE_REGION_RATIO,
    WINDOW_SIZE, parse_title, regions_for_window, target_window_size,
)
from .visual_scale import (
    active_scale, area as _area, k as _k, px as _px, pxr as _pxr,
    set_active_scale,
)
logger = logging.getLogger(__name__)

# 界面主题：两套主题的像素判据分叉点（visual_vision 里按 colors["theme"] 选）。
_THEME_LABELS = {"light": "浅色", "dark": "深色"}
# 选中行高亮色（会话条目背景）两套主题的真机实测值：深色 (13,168,105)、
# 浅色 (21,172,112)（后者与深色默认值各通道差 ≤8，容差 12 内本就判得中，
# 这里按主题给初值是为了首帧就准，不依赖容差兜）。
_SELECTED_ROW_COLOR = {"dark": (13, 168, 105), "light": (21, 172, 112)}

# 强制窗口几何（尺寸+位置）的三个闸（详见 VisualBackend.enforce_window_geometry）：
# 容差管「多大偏移算不一致」，复查间隔管「多久查一次」，静置管「刚调完等多久
# 再查」——调完立刻复查会读到微信重绘前的过渡尺寸，白调一次。
_SIZE_TOL = 4              # 像素：渲染取整/贴边吸附不触发调整
_SIZE_CHECK_INTERVAL = 1.0  # 秒：复查节流（0.5s 轮询下约每秒一次）
_SIZE_SETTLE = 1.5          # 秒：调整后静置期
# 输入面板中心距**窗口底**的固定像素（真机标定，1300x1610：面板占 h-267~h-39，
# 中心 h-149）。窗口高度受工作区限制而变矮时同样成立——面板贴窗口底。
_INPUT_BOX_CENTER_FROM_BOTTOM = 149

# 三区域一律用模块内置常量（visual_regions 的真机标定值）。
# 用户自定义画面标定（wx_ocr_region.json）已撤回：那套几何判据（头像窄带 =
# 框宽 2%~14%、期望头像高 = 框高÷18、媒体/气泡闸全是框的比例）只在"框 ==
# 聊天区"这一前提下成立，而微信布局不是等比的（会话列表固定像素宽、输入框
# 固定像素高），用户手画的大/小框会让这些常量整体漂移——真机事故：自设区域
# 后对方头像整列检不出（消息读不到）、自己侧漏检（自家图片被当对方消息）。
# 撤回后窗口尺寸/布局的适配责任回到程序侧：微信窗口按默认大小使用即可。



# Adapted for the local RapidOCR runtime already shipped with Zhixu.

_OCR_ENGINE = None


def _get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from ..ocr_v5 import CollectorOCR
        _OCR_ENGINE=CollectorOCR()
    return _OCR_ENGINE

def _norm_cjk(text: str) -> str:
    """清理 OCR 输出：中文单字间被 OCR 插入的空格去掉（'联 系 人 丁'→'联系人丁'），
    保留英文/数字内部空格（'20:14' 不受影响）。"""
    if not text:
        return text
    # CJK 与 CJK 之间的空格、CJK 与相邻标点之间的空格删除
    if "@" in text or "＠" in text:return text.strip()
    out = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    out = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[，。！？：；、（）「」『』])", "", out)
    out = re.sub(r"(?<=[，。！？：；、（）「」『』])\s+(?=[\u4e00-\u9fff])", "", out)
    return out.strip()


def _mention_spacing(img,raw):
    """Only restore a visible separator supported by two local recognition passes.
    No configured nickname is used as an OCR hint. Never prefix-match a longer name.
    """
    ref=re.fullmatch(r'[\u4e00-\u9fff]{1,30}[:：][@＠][\u4e00-\u9fff]{3,35}',raw)
    if not ref and not re.fullmatch(r'[@＠][\u4e00-\u9fff]{3,35}',raw):return raw
    import numpy as np
    a=np.asarray(img.convert('L'),dtype=np.int16)
    ink=abs(a-np.median(a))>65
    ys=np.flatnonzero(ink.any(axis=1))
    if len(ys)<8:return raw
    height=ys[-1]-ys[0]+1
    xs=np.flatnonzero(ink.any(axis=0))
    gaps=[(xs[i],xs[i+1]) for i in np.flatnonzero(np.diff(xs)>max(4,.27*height))]
    if not gaps:return raw
    found={}
    for pad in [1,3,4]:
        w,h=img.size
        if h<=2*pad+5:break
        line=''.join(o['text'] for o in ocr_image(img.crop((pad,pad,w-pad,h-pad)),line_only=True))
        if line.count(' ')!=1 or line.replace(' ','')!=raw:continue
        pos=line.index(' ')
        if not 2<=pos<len(raw):continue
        # Require a real blank interval at the proposed break in the CJK run.
        if not any(abs((lo+hi)/2-(xs[0]+(xs[-1]-xs[0])*pos/len(raw)))<=.34*height for lo,hi in gaps):continue
        found[line]=found.get(line,0)+1
    if len(found)==1 and next(iter(found.values()))>=2:return next(iter(found))
    # A detector may consistently glue a short Chinese command to the name.
    # Only split at a single measured blank run, then read BOTH sides twice.
    # The configured name is never supplied to recognition or used to choose x.
    gaps=[(int(l),int(r)) for l,r in gaps if r-l>=max(6,.30*height)]
    if ref:
        after=raw.index('@' if '@' in raw else '＠')+2
        gaps=[(l,r) for l,r in gaps if (l+r)/2>=xs[0]+(xs[-1]-xs[0])*(after-.3)/len(raw)]
    if len(gaps)!=1:return raw
    x=sum(gaps[0])//2
    w,h=img.size
    votes={}
    for pad in (0,1,3):
        if h<=2*pad+5:break
        parts=[''.join(o['text'] for o in ocr_image(img.crop((a,pad,b,h-pad)),line_only=True))
               for a,b in ((0,x),(x,w))]
        if ''.join(parts)!=raw or len(parts[0])<2 or len(parts[1])<2:continue
        if abs(x-(xs[0]+(xs[-1]-xs[0])*len(parts[0])/len(raw)))>.34*height:continue
        line=' '.join(parts)
        votes[line]=votes.get(line,0)+1
    if len(votes)==1 and next(iter(votes.values()))>=2 and not (set(found)-set(votes)):
        return next(iter(votes))
    return raw

def ocr_image(img: Image.Image, max_w: int = 0, *, line_only=False) -> list[dict]:
    """对图像做 RapidOCR 识别，返回 [{text, x, y, w, h}]（图像像素坐标）。

    大图先按 max_w 等比缩小（OCR 精度随缩放变化，默认不缩放）。
    返回空列表表示识别失败或无文本。
    """
    engine = _get_ocr_engine()
    if not engine:
        return []
    if max_w > 0 and img.width > max_w:
        ratio = max_w / img.width
        img = img.resize((max_w, int(img.height * ratio)), Image.LANCZOS)
    import numpy as np
    try:
        lines, _ = engine(np.array(img.convert("RGB"))[:,:,::-1].copy(),use_cls=False,use_det=not line_only)
        items = []
        for box,text,_score in lines or ():
            original = str(text).strip()
            text = _norm_cjk(original)
            if not text:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            x, y = min(xs), min(ys)
            x2, y2 = max(xs), max(ys)
            if not line_only and ('@' in text or '＠' in text):
                text=_mention_spacing(img.crop((int(x),int(y),int(x2),int(y2))),text)
            items.append({
                "text": text,
                # Retain a measured word boundary in a message body. Title,
                # nickname and @ parsing continue to use the same "text".
                **({"spaced_body":original} if original != text and
                   '@' not in text and '＠' not in text and re.search(r'打卡\s+',original) else {}),
                "x": int(x), "y": int(y),
                "w": int(x2 - x), "h": int(y2 - y),
            })
        return items
    except Exception as e:
        logger.warning(f"OCR 识别失败: {e}")
        return []

# ---------- 消息块分析（组合层：归属只用头像，用户定案） ----------

def line_title(region, rough, recognize):
    """Read a compact *single* title line, including an isolated 一.
    Segmentation is independent of the target name. Never infer missing glyphs.
    """
    import numpy as np
    w,h=region.size
    if min(w,h)<12:return rough
    a=np.asarray(region.convert('RGB'),dtype=np.int16)
    bg=np.median(a[::2,::3],axis=(0,1))
    mask=np.max(abs(a-bg),axis=2)>52
    mask[:2]=False
    mask[-2:]=False
    mask[:, :2]=False
    mask[:, -2:]=False
    mask[:,mask.sum(axis=0)>h*.88]=False
    mask[mask.sum(axis=1)>w*.85]=False
    ys=np.flatnonzero(mask.sum(axis=1)>=3)
    if not len(ys):return rough
    bands=np.split(ys,np.where(np.diff(ys)>4)[0]+1)
    bands=[v for v in bands if len(v) and v[-1]-v[0]>=7]
    if not bands:return rough
    band=max(bands,key=lambda v:(int(mask[v].sum()),len(v)))
    y0=int(band[0]);y1=int(band[-1])+1
    xs=np.flatnonzero(mask[y0:y1].any(axis=0))
    if not len(xs):return rough
    # A full-width punctuation mark followed by a space may put the count
    # more than one glyph beyond the visible name. Keep it in this line.
    gap=max(14,round((y1-y0)*2.15))
    first=np.split(xs,np.where(np.diff(xs)>gap)[0]+1)[0]
    x0,x1=int(first[0]),int(first[-1])+1
    if x1-x0<y1-y0 or x0>w*.38:return rough
    ys=np.flatnonzero(mask[y0:y1,x0:x1].any(axis=1))
    top,bottom=y0+int(ys[0]),y0+int(ys[-1])+1
    if bottom-top<8:return rough
    # One vote from each independent crop. Keep identity checks outside OCR.
    votes=[]
    for pad in (1,2,0):
        crop=region.crop((max(0,x0-pad),max(0,top-pad),min(w,x1+pad),min(h,bottom+pad)))
        words=recognize(crop,line_only=True)
        title=''.join(t['text'] for t in sorted(words,key=lambda it:it['x']))
        parsed=parse_title(title)
        if parsed[1]:
            votes.append(parsed)
            if votes.count(parsed)>=2:return title
    # If a valid alternate reading was seen, abstain on a conflict.
    if votes and any(v!=parse_title(rough) for v in votes):return ''
    return rough

def _region_fingerprint(img: Image.Image, box: tuple | None) -> int | None:
    """块区域感知哈希（dhash 8×8：9×8 灰度后比较水平相邻像素）。

    用途：群聊全接收模式的「已入史游标」判重。视觉通道没有跨轮消息 id
    （WeChatMessage.id 是批内序号 visual_N），块几何又会随滚动整体位移；
    只有像素内容在重复截帧之间稳定，所以用内容指纹判断「这张图/表情是不是
    刚才已经处理过的那条」。

    动画表情逐帧不同 → 指纹会变（判成新消息，宁可重复识别也不漏）。
    坐标口径与 analyze_blocks 一致（消息区 1x）。
    """
    if not box:
        return None
    try:
        t, b, l, r = (int(box[0]), int(box[1]), int(box[2]), int(box[3]))
        t = max(0, min(t, img.height - 1))
        b = max(t + 2, min(b, img.height))
        l = max(0, min(l, img.width - 1))
        r = max(l + 2, min(r, img.width))
        crop = img.crop((l, t, r, b)).convert("L").resize((9, 8))
        px = list(crop.getdata())
        bits = 0
        for y in range(8):
            row = y * 9
            for x in range(8):
                bits = (bits << 1) | (1 if px[row + x] > px[row + x + 1] else 0)
        return bits
    except Exception:
        return None


def _media_sender(lines: list[dict], media_box: tuple | None,
                  chat: str | None) -> str:
    """媒体消息的发送者名：媒体框上方那一行短文本（群聊发送者名的位置）。

    图片内部/下方的文字一律不算——真机图片里的字（'我不是'）不是消息内容，
    更不是发送者。取不到（私聊本来没有发送者行、OCR 漏读）退回会话名，
    绝不猜别的会话。
    """
    if not lines:
        return chat or ""
    top = media_box[0] if media_box else None
    cands: list[tuple[int, str]] = []
    for l in lines:
        cy = l["y"] + l["h"] // 2
        if top is not None and cy >= top - 2:
            continue
        t = (l.get("text") or "").strip()
        if not t or len(t) > 12 or re.match(r"^[\d:：\s]+$", t):
            continue
        cands.append((cy, t))
    if not cands:
        return chat or ""
    cands.sort()
    return cands[-1][1]


def analyze_blocks(img: Image.Image, colors: dict, bot_tops: list[int],
                   other_tops: list[int], skip_bot: int = 0) -> dict:
    """头像锚定的消息块分析（纯像素、无 OCR）：一条消息 = 一个头像。

    用户定案的流程（视觉层唯一入口，analyze_window 与 get_messages 共用）：
    1. 先确认 bot 最后一条消息 = 右侧头像 y 最大者（skip_bot 再往前数 N 条，
       占位回复语义保留）；2. 分析区上沿 = 该消息之后的下一条**对方**头像
       上边界，只有该上沿以下才是本轮对方新内容；3. 逐对方头像锚定一条
       消息，块 = 归属该头像的面板/媒体框并集，类型 text / image / file。
    归属只用头像（_anchor_avatar），气泡颜色只用于「找面板/媒体框」这类
    结构判定，不再参与 self/对方 判定；头像检测不到 = 该侧无新消息，
    不做任何颜色/中线降级。

    返回 dict：
      bot_last_top   int|None   bot 最后一条消息的头像 top
      region_top     int|None   分析区上沿（= 对方新消息第一条的上边框）
      other_new_tops [int,...]  本轮对方新消息的头像 top（升序）
      all_tops       [int,...]  全部头像 top（升序）
      blocks         [dict,...] 每个对方头像一条：{avatar_top, top, bottom,
                                left, right, kind, panel, media, icon, quote}
                                kind ∈ text / quote（面板下方引用竖线命中，
                                块底延伸到线底）/ image / file
      has_text       bool       含文字类消息块（text / quote）
      has_media      bool       含多媒体块（图片或文件卡片；quote 不算——
                                引用内容物不点击不裁剪，也不触发媒体防抖）
    """
    import numpy as np
    arr = np.asarray(img.convert("RGB"), dtype=np.int16)
    rh, rw = img.height, img.width
    all_tops = sorted(set(bot_tops) | set(other_tops))
    last_bot_top = None
    if bot_tops:
        skip = min(skip_bot, len(bot_tops) - 1)
        last_bot_top = sorted(bot_tops)[-(1 + skip)]
    # Collector 3.1: preserve left-side blocks even above our own replies.
    other_new_tops = sorted(other_tops)
    region_top = other_new_tops[0] if other_new_tops else None
    bubbles = find_bubble_boxes(img, colors)
    panels_all = [(t, b, l, r) for (t, b, l, r, is_self) in bubbles if not is_self]
    media_raw = find_media_boxes(img, colors)
    # 面板 ↔ 媒体框互含剔除（两个方向都要）：
    # - 媒体框在面板内 = 文件卡片的类型图标，不是图片（点它会打开用户文件）
    # - 面板在媒体框内 = 图片内容里与气泡色相近的色块（真机 fixture：图片块
    #   838~1117 内被判出「气泡框」869~928），不是消息
    panels = [p for p in panels_all
              if not any(_contains(m, p) for m in media_raw)]
    media = drop_panel_contents(media_raw, panels_all)
    icons = {}
    for p in panels:
        ic = find_panel_icon(arr, p, colors)
        if ic is not None:
            icons[p] = ic
    blocks = []
    for T in other_new_tops:
        anchored = sorted(p for p in panels if _anchor_avatar(p[0], all_tops) == T
                          and -_pxr(8)<=p[0]-T<=_pxr(85)
                          and _pxr(72)<=p[2]<=_pxr(169))
        anchored_media = [m for m in media if _anchor_avatar(m[0], all_tops) == T]
        nxt = [t for t in all_tops if t > T]
        cap = (min(nxt) - 1) if nxt else (rh - 1)
        boxes = anchored + anchored_media
        panel = anchored[0] if anchored else None
        if boxes:
            bottom = min(max(b[1] for b in boxes), cap)
            left = min(b[2] for b in boxes)
            right = max(b[3] for b in boxes)
        else:
            # No visible bubble: never promote free-floating labels to a body.
            bottom, left, right = cap, 0, rw
        # 引用竖线只对「有面板」的块检测（真图片消息没有面板）。命中即引用
        # 消息：面板外的游离媒体框是引用内容物（缩略图/文件图标），不当图片。
        quote = detect_quote_line(arr, colors, panel) if panel is not None else None
        quote_media = None
        if quote:
            # 引用内容物专用检测（低阈值）：通用媒体判据 40px 闸漏窄缩略图
            # （真机 30×55），这里在竖线条带内 24px 起判
            if quote[1]>cap:
                quote=None
            elif quote[1]-quote[0]+1>=_pxr(38):
                candidate=find_quote_content_box(arr, colors, panel, quote)
                if candidate and candidate[1]-candidate[0]+1>=_pxr(38):
                    quote_media=candidate
        if panel is not None and icons.get(panel) is not None:
            kind = "file"
        elif panel is not None:
            # 有气泡面板 = 文字类消息（真图片媒体裸奔无面板）——面板下方
            # 竖线命中 → quote（块底延伸到线底，引用行才读得到）；否则 text
            # （游离媒体框若竖线漏检也按 text 处理，文字优先，绝不误判图片）。
            kind = "quote" if quote else "text"
        elif anchored_media:
            kind = "image"
        else:
            kind = "text"
        if quote:
            # 块底沿延伸到引用区底部：引用文字行在面板下方，按旧底沿（面板
            # 底）会被行归位整行丢弃（真机实测：引用文字从未进过模型）。
            bottom = min(cap,max(bottom, quote[1] + 2))
        # 内容指纹（仅媒体/空块需要）：图片取媒体框，小表情取块顶一段窄带
        # （块底会延伸到下一个头像，带上下邻消息，不能整块哈希）。
        fp_src = None
        if kind == "image":
            fp_src = (anchored_media[0] if anchored_media
                      else (T, bottom, left, right))
        elif panel is None and quote is None:
            fp_src = (T, min(bottom, T + _pxr(80)), 0, rw)
        blocks.append({
            "avatar_top": T, "top": min(T, boxes[0][0]) if boxes else T,
            "bottom": bottom, "left": left, "right": right, "kind": kind,
            "panel": panel, "media": (anchored_media[0] if anchored_media else None),
            "icon": (icons.get(panel) if panel is not None else None),
            "quote": quote, "quote_media": quote_media,
            "fingerprint": _region_fingerprint(img, fp_src),
        })
    return {
        "bot_last_top": last_bot_top,
        "region_top": region_top,
        "other_new_tops": other_new_tops,
        "all_tops": all_tops,
        "blocks": blocks,
        "has_text": any(b["kind"] in ("text", "quote") for b in blocks),
        "has_media": any(b["kind"] in ("image", "file") for b in blocks),
    }

# 会话名匹配键：引号变体（全半角/弯直）与空白类字符一律剥掉。
# 与 xiaoli_app.memory_store.memory_key 同口径——但那在上层包，这里内联一份
# 避免底层（wx_backend）反向依赖上层（分层纪律）。
_KEY_QUOTE_CHARS = (
    "\u201c\u201d\u2018\u2019\u201e\u201f"
    "\u00ab\u00bb\u2039\u203a"
    "\u300c\u300d\u300e\u300f"
    "\uff02\u02bc\u0060\u00b4\"'"
)


def _norm_chat_key(name: str) -> str:
    """会话名归一化：剥引号变体与空白，供「按名找会话」匹配用。

    OCR 对引号半/全角极不稳（真机：「“闲聊”集团」会读出「闲聊”集团」
    「"闲聊"集团」「“ 闲聊 ” 集团」等变体），原样比较会找不到目标会话。
    """
    s = str(name or "").translate(str.maketrans("", "", _KEY_QUOTE_CHARS))
    return re.sub(r"\s+", "", s)


def _same_chat_name(a: str, b: str) -> bool:
    """两个会话名是否同一会话（容忍 OCR 变体与漏字）。

    归一化后相等，或一方是另一方的前缀。真机 OCR 会把「“闲聊”集团」读成
    「闲聊"集团」「闲聊”」等残缺形态；严格相等会把"同一会话"判成"不同会话"，
    于是对已选中的条目白点一下 → toggle 取消选中 → 消息区变空。
    """
    ka, kb = _norm_chat_key(a), _norm_chat_key(b)
    if not ka or not kb:
        return False
    return ka == kb or ka.startswith(kb) or kb.startswith(ka)


# 引用判型的文件名信号（用户定案：按「发送人：简笔画图标+文件名文字+类型
# 图标」的格式判文件引用，不看扩展名是否精确）。宽松文件名 token 作并联
# 信号——覆盖冒号被 OCR 吃掉、后缀读花（真机 xlsx→xIsx）的残缺形态；完整
# 文件名提取在上层 xiaoli_app.file_text——底层不反向依赖上层，这里内联。
_QUOTE_FILE_HINT_RE = re.compile(
    r"[\w\u4e00-\u9fff][\w\u4e00-\u9fff\-.+()（）]+?"
    r"\.[A-Za-z][A-Za-z0-9]{1,4}(?![A-Za-z0-9])")


def _line_overlaps_box(l, content_box, pad=4):
    """OCR 行的 x 跨度是否与内容物框相交（容差 pad）。行缺坐标（测试桩）
    返回 False——无法判定时不剔除。"""
    x, w = l.get("x"), l.get("w")
    if x is None or w is None:
        return False
    bl, br = content_box[2], content_box[3]
    return x < br + pad and x + w > bl - pad


def _quote_file_text_signal(below_lines, content_box):
    """「冒号后有正文文字」的几何判定：存在一行，其 x 跨度与内容物框**不相交**
    （文件名文字在类型图标左侧；缩略图内嵌文字的行落在缩略图框里 → 不算），
    且行内冒号后还有实质内容。行缺坐标（测试桩）时不给信号。"""
    if not content_box or len(content_box) != 4:
        return False
    for l in below_lines:
        if _line_overlaps_box(l, content_box):
            continue  # 与内容物框相交 → 缩略图内嵌文字，不算文件名
        text = str(l.get("text") or "")
        m = re.search(r"[:：]", text)
        if m and text[m.end():].strip():
            return True
    return False


def _quote_marker(below_lines, has_content=False, content_box=None):
    """引用区 OCR 行 → 注入前缀（纯函数，单测直测）。

    has_content：该引用块检出了内容物（缩略图/文件图标，find_quote_content_box
    或通用媒体框）。判型按用户定案的格式规则：
    - **文件引用** = 「发送人：简笔画图标+文件名文字+类型图标」——文字信号取
      `_quote_file_text_signal`（冒号后的正文行在内容物框左侧不相交）或宽松
      文件名 token（冒号被 OCR 吃掉/后缀读花的残缺形态，xlsx→xIsx 真机事故）
      任一命中；标注整行进模型，交按名定位的文件流程（定位不到就带着文件
      名文字降级为文字引用，绝不判成图片去点类型图标）；
    - **图片引用**：标注只留名字（「[引用 X发来的图片]」），缩略图内嵌的 OCR
      文字（真机事故：图上印的「好耶」被读走）不进标注——原图会被捕获随调
      发给模型，文字留着反而误导判型。
    无内容物保持旧逻辑（名字行以冒号结尾 = 图片引用）。
    """
    # 内容物框内的 OCR 行（缩略图内嵌文字/类型图标的字形，真机「好耶」、
    # Excel 图标「X」）不进标注——图被捕获随调/文件按名走流程，这些字留着
    # 只会误导判型与模型。
    kept = [l for l in below_lines
            if not (has_content and content_box
                    and _line_overlaps_box(l, content_box))]
    q = re.sub(r"\s+", " ",
               " ".join(l["text"] for l in kept)).strip()
    if not q:
        return ""
    if has_content:
        if _QUOTE_FILE_HINT_RE.search(q.replace("·", ".")) \
                or _quote_file_text_signal(kept, content_box):
            return f"[引用 {q}] "
        name = below_lines[0]["text"].strip().rstrip(":：").strip()
        return f"[引用 {name}发来的图片] "
    name = q.rstrip(":：").strip()
    if name and q.endswith((":", "：")):
        return f"[引用 {name}发来的图片] "
    return f"[引用 {q}] "

def _inside_box(line,box):
    t,b,l,r=box
    return t<=line['y']+line['h']/2<=b and l<=line['x']+line['w']/2<=r

def _reply_preview(lines,span,left,right,media=None):
    """Quote is display evidence only. Never mix it into the current speaker/body."""
    if not span:return ''
    area=(span[0]-2,span[1]+2,left,right)
    selected=sorted((i for i in lines if _inside_box(i,area)),key=lambda i:(i['y'],i['x']))
    label=_quote_marker(selected,has_content=bool(media),content_box=media)
    return label[4:-2].strip() if label else '引用内容未识别'

def _bubble_body(items,box):
    # Keep joined OCR fragments on the same visual line conservative. Joining
    # adjacent fragments must not create a nickname boundary absent in pixels.
    inside=sorted([it for it in items if _inside_box(it,box)],key=lambda it:(it['y'],it['x']))
    rows=[]
    for it in inside:
        if not rows or abs(rows[-1][0]['y']-it['y'])>max(3,it['h']*.5):rows.append([])
        rows[-1].append(it)
    result=[]
    for row in rows:
        last=None
        text=''
        for it in sorted(row,key=lambda it:it['x']):
            if last and it['x']-(last['x']+last['w'])>max(4,it['h']*.22):text+=' '
            text+=it.get('spaced_body',it['text'])
            last=it
        result.append(text)
    return re.sub(r'\s+',' ',' '.join(result)).strip()

# ---------- 后端实现 ----------

class VisualBackend:
    """PrintWindow + 本地 OCR 的微信视觉后端。

    实现 wx_backend.WeChatBackend 协议。所有读操作：截图 → 区域 diff →
    有变化才 OCR。发送：坐标点击聚焦 + 键盘输入 + Enter。

    双主题：微信浅色/深色两套界面的像素判据不同（气泡与背景的明暗关系相反、
    色差量级也不同），初始化时识别一次主题并落 `_theme`，运行时每次分析由
    `detect_bubble_colors` 回带本帧主题、变化即跟随（用户在设置里切主题不用
    重启程序）。判据分叉点全在 visual_vision 的 `colors["theme"]` 上。
    """

    name = "visual"

    def __init__(self, poll_region: bool = True, **kwargs: Any):
        self._hwnd = None
        self._last_shot: Image.Image | None = None
        self._poll_region = poll_region
        self._closed = False
        self._session_coords: dict[str, tuple[int, int]] = {}  # 会话名 → 屏幕中心点
        self._current_chat: str | None = None  # 当前选中的会话（微信 toggle 行为：已选中再点会取消）
        self._current_title: str | None = None  # 当前会话标题（read_title 权威名称）
        self._current_is_group: bool = False  # 当前会话是否群聊（标题含括号人数）
        # 界面主题：None = 尚未识别（connect 时按会话列表区∪消息区判定）。
        # 未知期间一律按深色判据（历史行为，且深色判据在浅色下只是退化不会崩）。
        self._theme: str | None = None
        # 选中行高亮色：命中该色 = 微信已选中该会话，调用方不点击防 toggle
        # 取消选中——像素判定零 OCR，事件热路径第一道闸。默认值按主题取真机
        # 实测色（深色 (13,168,105) / 浅色 (21,172,112)）；点击成功后
        # _learn_selected_row_color 会重采样覆盖，主题切换时回到该主题初值。
        self._selected_row_color: tuple[int, int, int] = _SELECTED_ROW_COLOR["dark"]
        # 强制窗口几何的复查节流时间戳（见 enforce_window_geometry）
        self._size_check_at: float = 0.0
        # 实测会话|聊天分界列（_measure_boundary）：窗口逻辑宽 < 标定宽时
        # 微信压缩会话列，静态锚 543.4×k 失准——空谷扫描实测值覆盖之。
        # 同尺寸窗口也可能改变列表宽度。
        self._boundary_x: int | None = None
        self._boundary_key: tuple | None = None
        # 三区域恒为模块内置常量（用户自定义标定已撤回，见文件头注释）
        self._apply_regions()

    def _apply_regions(self, size: tuple[int, int] | None = None) -> None:
        """按窗口**实际尺寸**算三区域（比例口径不变，下游无需感知）。

        竖向锚点由 `regions_for_window` 分「距顶固定」与「距底固定」两类：
        窗口高度受工作区限制而变矮时（任务栏可见的机器），消息区底沿跟着
        输入面板上沿一起上移，不会把输入框算进聊天记录。无尺寸（测试桩 /
        connect 之前）用标定窗口 WINDOW_SIZE，与改前完全一致。
        """
        w, h = size if size else target_window_size(None)
        self._session_region, self._message_region, self._title_region = \
            regions_for_window(w, h, active_scale(),
                               boundary_px=self._boundary_x)

    def _measure_boundary(self, shot: Image.Image) -> None:
        """The pane can move without a window resize. Never retain stale regions."""
        scale=active_scale()
        bx,method=locate_boundary(shot,scale)
        key=(shot.size,scale,bx,method)
        if key==self._boundary_key:return
        self._boundary_key=key
        self._boundary_x=bx
        self.boundary_method=method
        self.boundary_scale=scale
        self.accepted_frame=None
        self.checked_pixels=None
        self.last_title_pixels=None
        self._apply_regions(shot.size)

    # ---- 强制窗口几何（尺寸强制 + 出屏救援；位置不钉死）----

    def enforce_window_geometry(self, force: bool = False,
                                now: float | None = None) -> bool:
        """把微信窗口钉回标定的**逻辑尺寸**（物理 = 标定 × k，放不下则按工作区收口）。

        为什么强制尺寸：三区域比例与全部像素判据（头像窄带 = 区域宽 2%~14%、
        气泡/媒体闸、媒体框尺寸闸）都按那台 1300x1610 的窗口标定——窗口尺寸
        一变这些常量整体错位（真机事故：窗口拉大后聊天区左边界从 0.415 挪到
        0.246，消息区左沿切进聊天区 → 整列头像检不出、消息读不到）。

        为什么按工作区收口：任务栏**没有隐藏**的机器上工作区只有 ~1516 高，
        1610 的窗口放不下，系统会把窗口截短——不改目标就会每轮复查都判
        "尺寸不对"、每秒重设一次并作废截图（真机事故：任务栏一显示，读取
        全废）。收口后目标 = 工作区高度，窗口矮一截由 `regions_for_window`
        的顶/底锚点接住（消息区仍是「聊天记录」那一段）。

        为什么位置只救援不钉死：点击是屏幕绝对坐标，窗口（部分）移出屏幕后
        pyautogui 点到屏幕外（切会话、点图片、发送全失灵），所以出屏必须拉回
        （`pull_window_into_view`，按窗口所在显示器工作区、可见内容口径）；
        但屏幕内的位置由用户说了算——历史缺陷：曾按「启动瞬间锚定 + 之后
        钉死」实现，启动时窗口恰好被用户挪在旁边（348,0）就把那当成用户的
        位置，用户想把窗口拖回右半屏被拽回 13 次（真机日志）。现在可见范围
        内的移动一概不管，只有越出工作区才出手。

        - `connect()` 里 `force=True` 调一次（对齐尺寸 + 出屏救援）；
        - 消息监听每轮（`iter_unread_sessions`）与每次截图分析入口
          （`analyze_window` / `get_messages`）复查一次。

        节流：复查间隔 `_SIZE_CHECK_INTERVAL`，调整后静置 `_SIZE_SETTLE`
        再复查（等微信重绘，避免和用户拖动打架打成一串调整）。容差
        `_SIZE_TOL` 像素（渲染取整/贴边吸附不折腾）。最大化窗口先
        SW_RESTORE 再改（SetWindowPos 对最大化窗口行为不可靠）。
        返回是否发生了调整。"""
        # getattr 兜底：测试常用 VisualBackend.__new__ 直构桩（不走 __init__），
        # 本方法挂在监听/分析热路径上，不能因为桩缺属性就抛异常
        if getattr(self, "_hwnd", None) is None or getattr(self, "_closed", False):
            return False
        t = time.monotonic() if now is None else now
        if not force and t < getattr(self, "_size_check_at", 0.0):
            return False
        self._size_check_at = t + _SIZE_CHECK_INTERVAL
        # Read-only session: bind regions to the captured image, never reposition
        # the user's window. _measure_boundary handles actual size changes.
        if getattr(self,'keep_geometry',False):
            self._ensure_not_iconic()
            scale=monitor_dpi_scale(self._hwnd)
            if scale and scale!=active_scale():
                set_active_scale(scale)
                self._boundary_key=None
            return False
        rect = window_rect(self._hwnd)
        if not rect:
            return False
        # 档位实时复查：窗口被拖到另一块缩放不同的屏时，判据口径随之换算
        # （窗口目标只看工作区，与档位无关——下轮复查生效）
        scale = monitor_dpi_scale(self._hwnd)
        if scale and scale != active_scale():
            set_active_scale(scale)
            logger.info(f"📏 显示缩放变化 → {scale}%，判据口径已跟随")
        area = monitor_work_area(self._hwnd)
        # 目标尺寸 = 工作区右半（用户定案：物理尺寸恒为半屏，跨档位不变）；
        # 工作区读不到时回退标定尺寸再按现有 rect 收口
        want_w, want_h = target_window_size(area)
        if area:
            want_w = min(want_w, max(1, area[2] - area[0]))
            want_h = min(want_h, max(1, area[3] - area[1]))
        touched = []
        if abs(rect[2] - want_w) > _SIZE_TOL \
                or abs(rect[3] - want_h) > _SIZE_TOL:
            try:
                if u32.IsZoomed(self._hwnd):
                    u32.ShowWindow(self._hwnd, 9)  # SW_RESTORE
                    time.sleep(0.3)
            except Exception:
                pass
            # 只改尺寸，位置保持当前左上角（不钉死）
            if not position_window(self._hwnd, rect[0], rect[1], want_w, want_h):
                logger.warning("[窗口] 强制窗口尺寸失败（句柄异常？），下一轮重试")
                return False
            touched.append(f"尺寸 {want_w}x{want_h}（原 {rect[2]}x{rect[3]}）")
            rect = window_rect(self._hwnd) or rect
        # 出屏救援：可见内容越出工作区才拉回（完整可见时不做任何事）
        final = pull_window_into_view(self._hwnd)
        if final is not None and final != (rect[0], rect[1]):
            touched.append(f"位置拉回可见范围 {final}（原 {rect[0]},{rect[1]}）")
        # 区域随窗口实际尺寸重算（矮窗口下消息区底沿贴住输入面板上沿；
        # 尺寸没变也重算一次，纯本地换算，代价可忽略）
        self._apply_regions((rect[2], rect[3]))
        if not touched:
            return False
        logger.info("[窗口] 微信窗口已强制回标定几何：" + "、".join(touched))
        # 几何一变，上一帧截图（及其坐标系）作废：丢弃，免得拿旧坐标算点位
        self._last_shot = None
        self._size_check_at = t + _SIZE_SETTLE
        return True

    # ---- 界面主题（浅色 / 深色）----

    @property
    def theme(self) -> str | None:
        """当前生效的界面主题："light" / "dark"；尚未识别时为 None。"""
        return self._theme

    def detect_theme(self, shot: Image.Image | None = None) -> str | None:
        """识别微信界面主题（"light"/"dark"），截图失败返回 None。

        取会话列表区 ∪ 消息区的像素中位亮度判定。**不喂整窗**：微信 4.x 的
        窗口顶栏两套主题下都是深色（跟系统主题走），整窗中位会被它带偏；也不
        只看消息区：窗口刚打开时消息区可能空着。两区判定不一致时以会话列表区
        为准（列表任何时候都有内容，消息区可能被一张大图占满）。
        """
        if shot is None:
            shot = self._refresh(force=True, foreground=False)
        if shot is None:
            return None
        w, h = shot.size
        themes = []
        for (rl, rt, rr, rb) in (self._session_region, self._message_region):
            crop = shot.crop((int(w * rl), int(h * rt), int(w * rr), int(h * rb)))
            themes.append(estimate_theme(crop))
        return themes[0] if themes[0] == themes[1] else themes[0]

    def _note_theme(self, theme: str | None) -> None:
        """记录本帧主题；变化时套用主题相关默认值并记日志（主题未知忽略）。"""
        if theme not in ("light", "dark") or theme == self._theme:
            return
        prev = self._theme
        self._theme = theme
        self._selected_row_color = _SELECTED_ROW_COLOR[theme]
        if prev is not None:
            logger.info(f"🎨 微信界面主题切换：{_THEME_LABELS[prev]} → "
                        f"{_THEME_LABELS[theme]}（像素判据已跟随）")

    # ---- 协议：连接 ----

    def connect(self) -> bool:
        hwnd = find_wechat_window()
        if hwnd is None:
            raise BackendUnavailableError("未找到微信主窗口（请确认微信已登录并打开）")
        # 显示缩放档位：判据常量全部按 175% 真机标定，微信布局按逻辑像素
        # 固定（150% 真机实测验证），任意档位均可工作——窗口逻辑尺寸钉在
        # 标定值（物理 = 标定 × k），判据经 visual_scale 口径表换算。检测
        # 不出缩放（0）fail-open：按标定档口径工作并告警。
        scale = monitor_dpi_scale(hwnd)
        if scale:
            set_active_scale(scale)
            logger.info(f"📏 显示缩放 {scale}%——判据按 k={_k():.3f} 换算"
                        "（窗口恒为工作区右半屏）")
        else:
            logger.warning("📏 未能检测显示缩放，按标定档 175% 口径工作")
        self._hwnd = hwnd
        # 窗口几何：尺寸不再交给用户设置——逻辑尺寸钉在标定值（物理尺寸
        # 随档位 = 标定 × k，三区域与判据口径同源）；位置由用户自由摆放，
        # 只在（部分）移出屏幕导致点击失效时拉回可见范围。这里先对齐一次，
        # 之后每轮消息监听与每次分析入口复查（enforce_window_geometry）。
        self._ensure_not_iconic()
        self.enforce_window_geometry(force=True)
        shot = capture_window(hwnd)
        if shot is None:
            raise BackendUnavailableError("PrintWindow 截图失败")
        self._last_shot = shot
        if getattr(self,'keep_geometry',False):self._measure_boundary(shot)
        theme = self.detect_theme(shot)
        self._note_theme(theme)
        if theme:
            logger.info(f"🎨 识别到微信界面：{_THEME_LABELS[theme]}模式"
                        f"（气泡/媒体判据按该主题工作）")
        else:
            logger.warning("🎨 未识别到微信界面主题（截图区域为空），暂按深色判据工作")
        logger.info(f"✅ 视觉后端已连接（窗口 0x{hwnd:x} {shot.size[0]}x{shot.size[1]}）")
        return True

    def _foreground(self):
        return self._hwnd and u32.GetForegroundWindow()==self._hwnd

    def _ensure_not_iconic(self):
        if self._hwnd and u32.IsIconic(self._hwnd):
            raise BackendUnavailableError("请展开微信主窗口")
        return False

    def _refresh(self, force: bool = False,
                 foreground: bool = True) -> Image.Image | None:
        """截图并做区域变化检测；无变化且非 force 时返回 None。

        foreground=True（默认）：截图前先 _foreground 置前微信——微信被
        完全遮挡时 PrintWindow 返回黑图，OCR 读不到消息。
        foreground=False：后台静默截图（红圈轮询用）——每轮轮询都置前
        会反复打断用户；用户实测后台像素检测红圈可靠，不置前也能截图。
        点击/读取/发送前的截图仍置前（那是检测到新消息后的动作）。
        """
        if self._hwnd is None:
            raise BackendUnavailableError("后端未连接")
        if foreground:
            self._foreground()  # 被遮挡时 PrintWindow 返回黑图，先置前
        shot = capture_window(self._hwnd)
        if shot is None:
            return None
        # 尺寸骤缩哨兵：最小化/占位残帧（真机 276x45）远小于正常窗口面积，
        # 丢弃本帧并触发恢复（第二道防线，IsIconic 哨兵之外兜底）
        last = self._last_shot
        if last is not None:
            lw, lh = last.size
            if lw * lh > 0 and shot.size[0] * shot.size[1] < (lw * lh) * 0.15:
                logger.warning("[哨兵] 截图尺寸骤缩（疑似最小化占位帧），丢弃本帧")
                self._ensure_not_iconic()
                return None
        # 每帧按当前分栏实测，命中即
        # 覆盖静态锚并重算三区域——本帧随后的区域裁剪立即用新值。
        self._measure_boundary(shot)
        if not force and self._last_shot is not None:
            w, h = shot.size
            region = (
                int(w * self._session_region[0]), int(h * self._session_region[1]),
                int(w * self._session_region[2]), int(h * self._session_region[3]),
            )
            if not region_changed(self._last_shot, shot, region):
                return None
        self._last_shot = shot
        return shot

    def read_title(self, foreground: bool = False) -> str | None:
        """读右侧消息区顶部的当前会话标题（OCR）。

        标题是当前会话的权威名称：私聊即会话名，群聊形如
        '闲聊"集团(5)'（括号内人数）。返回标题原文；区域为空/失败返回 None。
        调用方用 parse_title 解析会话名与群聊标记。

        foreground：默认 False 后台静默截图（只读轮询用）；微信被其他窗口
        遮挡时 PrintWindow 黑图导致 OCR 空——处理新消息的路径（get_messages）
        传 True 置前截图保证可靠。
        """
        shot = self._refresh(force=True, foreground=foreground)
        if shot is None:
            return None
        w, h = shot.size
        region = shot.crop((
            int(w * self._title_region[0]), int(h * self._title_region[1]),
            int(w * self._title_region[2]), int(h * self._title_region[3]),
        ))
        if getattr(self,'boundary_method',None)=='ambiguous':return None
        # 1x 原生 OCR（去 2x）：新引擎小字 1x 精度与 2x 持平（真机 conf 1.0），
        # 省一次 LANCZOS 放大和一半 OCR 耗时（820ms → ~110ms）
        region_key=(region.size,region.mode,region.tobytes())
        if (getattr(self,'history_mode',False) and getattr(self,'last_title_pixels',None)==region_key
                and time.monotonic()-self.title_stamp<8):
            return self.cached_title
        items = ocr_image(region)
        # 标题可能被 OCR 拆成多段（真机：'"闲聊"' + '集团(5)' 两个独立项），
        # 按 x 排序拼接，而非只取最长单行——否则群聊标题缺左半
        # A one-glyph item can be the final punctuation of the group name or
        # one of the three separate tokens in "(5)". Never drop those glyphs.
        title="".join(it['text'].strip() for it in sorted(items,key=lambda it:it['x']))
        title=self._verified_header(shot,title)
        if title and getattr(self,'history_mode',False):
            self.cached_title=title
            self.last_title_pixels=region_key
            self.title_stamp=time.monotonic()
        return title or None

    def _verified_header(self,shot,title):
        if getattr(self,'keep_geometry',False):
            w,h=shot.size
            l,t,r,b=self._title_region
            crop=shot.crop((int(w*l),int(h*t),int(w*r),int(h*b)))
            signature=(crop.size,crop.mode,crop.tobytes(),title)
            if signature==getattr(self,'checked_pixels',None) and time.monotonic()-self.checked_at<8:
                return self.checked_name
            title=line_title(crop,title,ocr_image)
            if parse_title(title)[1]:
                self.checked_pixels=signature
                self.checked_name=title
                self.checked_at=time.monotonic()
        if parse_title(title)[1] or not getattr(self,'keep_geometry',False):
            return title
        # Only retry unreadable titles. An explicit different group stays different.
        # All crops use this same frame; do not combine a prior title with later text.
        from group_setup import read_header
        from source_error import SourceError
        x=self._boundary_x
        if x is None:x=int(shot.width*self._title_region[0])
        try:
            found=read_header(shot,x,(active_scale() or 125)/125,ocr_image)
        except SourceError:
            return title
        return found['group']+'('+str(found['count'])+')'

    def _switch_chat(self,*args,**kwargs):
        raise RuntimeError("请在微信中手动打开目标群。")

    def get_messages(self, chat: str | None, limit: int | None = None,
                     assume_switched: bool = False,
                     skip_bot: int = 0,
                     include_media: bool = False) -> list[WeChatMessage]:
        """返回会话 chat **本轮对方新消息**（最近 limit 条）。消息区 OCR + 头像锚定合并。

        用户定案的分块规则（与 analyze_window 共用 analyze_blocks）：
        - 归属只用头像：一条消息 = 一个头像，消息文字范围 = [该消息头像上
          边界, 该消息块下边界]；块外文字（时间/日期分隔行、bot 自己的消息、
          更早的历史消息）一律不读；
        - 头像区域内的 OCR 文字按几何剔除（头像窄带 x ∩ 头像竖直区间）——
          头像图片上的字（真机幻影行「用户已无生命体征」）不是消息内容；
        - 块类型 image：块内文字全部丢弃（图片上的字不是消息）；块类型
          file：文字保留（文件名是文件流程唯一凭据），消息 type=FILE 供上层
          直接判文件，不再依赖 OCR 扩展名正则。
        sender：私聊 = 会话名；群聊 = 面板（气泡）外、气泡上方的短文本行
        （发送者名）；取不到就退回会话名。skip_bot 与 analyze_window 同源
        （占位回复剔除），必须传同一个值，否则分析区上沿会错位。

        include_media：把图片/小表情也产出为消息（type=IMAGE/EMOJI，content
        为 `[图片]`/`[表情]`，sender 取媒体框上方的发送者名行）。默认 False
        ——既有私聊/仅@路径只看文字与文件，媒体走专用捕获链路；群聊全接收
        模式需要逐条消息入史与游标判重，才打开它。

        assume_switched：同一处理事件里 analyze_window 刚完成「切换 + 读
        标题」时置 True——跳过重切与标题重读（省一次点击、两次 OCR，是
        事件热路径提速的核心）。标题/群聊标记直接用缓存；消息区读空时
        仍会走 force 重切兜底（toggle 取消选中防线保留）。
        """
        # 强制窗口尺寸：分析前复查（处理事件途中被改尺寸 → 本轮就拉回，
        # 免得按旧尺寸算出的坐标写进记忆/发送）
        self.enforce_window_geometry()
        if assume_switched and (chat is None or self._current_chat == chat):
            # 诊断行降 DEBUG：每个含文件/媒体的事件跑两遍读取管线（10s 防抖），
            # INFO 级会刷爆前端日志（bot_run.log）；排障看 bot.log 全量
            logger.debug(f"[读取] {chat!r} 标题={self._current_title!r}（复用切换结果）")
        else:
            if chat is None:
                logger.warning("[读取] 位置模式下未走联合路径（assume_switched=False），"
                               "无法确定会话 → 放弃本次读取")
                return []
            # 先切换到目标会话（visual 通道必须点击切换，无法像 wxauto4 ChatWith 直达）
            self._switch_chat(chat)
            # 读当前会话标题：会话名权威来源 + 群聊判定（标题带括号人数）。
            # 处理新消息的动作路径，置前截图保证微信不被遮挡时也能读到标题。
            title = self.read_title(foreground=True)
            if not title:
                # 标题区空（toggle 取消选中或截图失败）→ force 重切恢复后再读
                # 一次。名字比较退出切换判定——群名全半角/符号/emoji 的 OCR
                # 差异会让 startswith 误失败，白点 force 点击已选中会话导致
                # toggle 取消选中（真机日志：群聊名字后多带（数字）反复点击）。
                logger.warning(f"[读取] {chat!r} 标题={title!r}（空），force 重切")
                self._switch_chat(chat, force=True)
                title = self.read_title(foreground=True)
            logger.debug(f"[读取] {chat!r} 标题={title!r}")
            if title:
                name, is_group, _ = parse_title(title)
                self._current_title = name or chat
                self._current_is_group = is_group
        region = None
        items = []
        info: dict = {}
        for attempt in range(2):
            shot = self._refresh(force=True)
            if shot is None:
                logger.warning(f"[读取] {chat!r} 截图失败（capture_window 返回 None，句柄失效/窗口关闭？）attempt={attempt}")
                return []
            w, h = shot.size
            if getattr(self,'boundary_method',None)=='ambiguous':return []
            region_1x = shot.crop((
                int(w * self._message_region[0]), int(h * self._message_region[1]),
                int(w * self._message_region[2]), int(h * self._message_region[3]),
            ))
            # 1x 原生 OCR（去 2x）：新引擎小字 1x 精度与 2x 持平（真机逐行
            # 对比无内容丢失，省略号/头像噪声反而更好），消息区联合 OCR
            # 1579ms → 631ms。坐标口径全线 1x，几何阈值线性减半行为不变。
            region = region_1x
            if assume_switched and (chat is None or self._current_chat == chat):
                # ---- 联合裁剪 OCR（用户定案：事件内 OCR 一次）----
                # 标题带 + 消息区一次读：联合区 = 标题区 ∪ 消息区，下边框
                # 钉在标定消息区下沿（输入框永不入镜）。标题行 = 联合区内
                # 消息区上沿以上（1x 坐标）；消息行平移回消息区 1x 坐标系，
                # 下游气泡/头像/合并逻辑与旧路径完全共用。
                u_l = int(w * min(self._title_region[0], self._message_region[0]))
                u_t = int(h * min(self._title_region[1], self._message_region[1]))
                u_r = int(w * max(self._title_region[2], self._message_region[2]))
                u_b = int(h * max(self._title_region[3], self._message_region[3]))
                union = shot.crop((u_l, u_t, u_r, u_b))
                if getattr(self,'fast_live',False):
                    self.frame_key=(union.size,union.mode,u_l,u_t,tuple(self._message_region),tuple(self._title_region),union.tobytes())
                    if (self.frame_key==getattr(self,'accepted_frame',None)
                            and time.perf_counter()-self.accepted_at<12):
                        return None
                if getattr(self,'history_mode',False):
                    from ..motion import scan
                    all_items = scan(self,union,int(h*self._title_region[3])-u_t,ocr_image)
                else:
                    all_items = ocr_image(union)
                # 标题带钉在标定标题区内（center-y < 标题区下沿）——标题区
                # 下沿与消息区上沿之间夹缝的内容（真机实测：群聊首行
                # 「群友甲:[图片]」会混进标题串）不得污染标题，全部归消息带
                t_bot = int(h * self._title_region[3]) - u_t
                title_items = [it for it in all_items
                               if (it["y"] + it["h"] // 2) < t_bot]
                if getattr(self,'keep_geometry',False):
                    right=int(w*self._title_region[2])-u_l
                    title_items=[it for it in title_items if it['x'] < right]
                title = "".join(it["text"] for it in
                                sorted(title_items, key=lambda i: i["x"])).strip()
                title=self._verified_header(shot,title)
                # 空标题防线（自 analyze_window 迁入）：标题区读空多为
                # toggle 取消选中/黑图——force 重切，attempt 循环兜底重试
                if not title:
                    if chat is None:
                        # 位置模式：没有会话名可切，且标题区空说明窗口状态不可信
                        # （多为 toggle 取消选中）→ 放弃本次读取，让上层下一轮
                        # 重新按红圈定位。**不得**回落到列表/整窗 OCR 找会话。
                        logger.warning("[读取] 位置模式下标题区空（疑似取消选中），"
                                       "放弃本次读取，等下一轮红圈定位")
                        return []
                    logger.warning(f"[读取] {chat!r} 标题区空（联合 OCR），force 重切")
                    self._switch_chat(chat, force=True)
                else:
                    logger.debug("[读取] 已执行同帧标题识别")
                    name, is_group, _ = parse_title(title)
                    self._current_title = name or chat
                    self._current_is_group = is_group
                    if chat is None:
                        # 位置模式（红圈几何链路）：调用方只知道条目位置，会话名
                        # 正是由这次联合 OCR 给出的——回填 chat，供私聊 sender
                        # 与每条消息的 chat 字段使用。不回填的话 sender=None 会被
                        # 上层的「对方消息」过滤整条丢掉（实测：消息读到但被丢）。
                        chat = self._current_title
                # 消息行平移回消息区 1x 坐标系（几何检测沿用消息区子图）；
                # 标题区下沿与消息区上沿夹缝的内容一并归消息带
                dx = int(w * self._message_region[0]) - u_l
                dy = int(h * self._message_region[1]) - u_t
                items = [dict(it, x=it["x"] - dx, y=it["y"] - dy)
                         for it in all_items if (it["y"] + it["h"] // 2) >= t_bot]
            else:
                # 单片 OCR（v2.1.3 废弃分片）：分片左右切边界会把整字切成两半
                # 误识（真机：「排」被切左半成「非」，产碎片「非序错乱」；探针
                # 稳定复现碎片「丙」「马」）。RapidOCR limit_side_len="min" 是
                # 短边不足才放大，宽图不压缩——分片解决的「压缩截断」不存在，
                # 单片读 40+ 字超长行一字不差。
                items = ocr_image(region)
            if items:
                # 头像检测 + 头像锚定的消息块分析（与 analyze_window 同一核心、
                # 同一张截图——OCR 坐标与块几何必须同源）。气泡颜色只用于结构
                # （找面板/媒体框/文件卡片图标），归属一律走头像。
                colors = detect_bubble_colors(region_1x)
                self._note_theme(colors.get("theme"))
                self.own_preview = []
                self.own_rows = []
                self.own_quotes = {}
                self.own_partial = set()
                self.history_lines = [it['text'] for it in sorted(items,key=lambda j:(j['y'],j['x'])) if it['y']>=0]
                bot_tops = detect_avatar_tops(region_1x, colors.get("bg"), "right")
                other_tops = detect_avatar_tops(region_1x, colors.get("bg"), "left")
                import numpy as np
                own_pixels=None
                for top,bottom,left,right,ours in find_bubble_boxes(region_1x,colors):
                    if not ours or not _pxr(64)<=region_1x.width-right<=_pxr(176):continue
                    if bottom-top<_pxr(32) or not any(abs(top-y)<=max(10,_pxr(26)) for y in bot_tops):continue
                    text=_bubble_body(items,(top,bottom,left,right))
                    if text:
                        self.own_preview.append(text)
                        self.own_rows.append((top,text))
                        if bottom>=region_1x.height-2:self.own_partial.add(top)
                        if own_pixels is None:own_pixels=np.asarray(region_1x.convert('RGB'),dtype=np.int16)
                        span=detect_quote_line(own_pixels,colors,(top,bottom,left,right),outgoing=True)
                        if span and not any(top+_pxr(26)<y<=span[1] for y in bot_tops+other_tops):
                            self.own_quotes[top]=_reply_preview(items,span,span[2],right+4)
                info = analyze_blocks(region_1x, colors, bot_tops, other_tops,
                                      skip_bot=skip_bot)
                break
            # 消息区空白：可能 toggle 取消选中了（微信再点一次恢复选中）
            if attempt == 0:
                logger.info(f"[读取] {chat!r} 消息区读到 0 条，可能 toggle 取消选中，再点一次")
                return []
        if not items:
            return []
        # 归属只用头像（用户定案）：analyze_blocks 给出本轮对方新消息的逐头像
        # 消息块；没有块 = 无对方新消息（头像检测不到也走这里，不做降级）。
        blocks = info.get("blocks") or []
        self.frame_blocks = blocks
        self.frame_pixels = region_1x
        if not blocks:
            return []
        region_w, region_h = region_1x.width, region_1x.height
        # 头像带高 = 标定 63px 按档位换算（旧 region_h//18 在工作区收口的
        # 矮窗口下会小于真实头像，头像带竖直范围随之失准）
        avatar_h = max(_pxr(24), _pxr(63))
        # 头像窄带（与 detect_avatar_tops 的 x 窗口同源）：头像图片上的文字
        # 不是消息内容，必须按几何剔除——真机幻影行「用户已无生命体征」悬在
        # 头像上、且正好落在该条消息的文字范围内，不剔除会混进文件名 OCR。
        # 头像带 = 距区域左右缘的固定逻辑距离 ×k（与 detect_avatar_tops 同源）
        left_band = (_pxr(15), _pxr(105))
        right_band = (region_w - _pxr(120), region_w - _pxr(15))

        def _in_avatar(cy: int, cx: int) -> bool:
            for (x0, x1), tops in ((left_band, other_tops),
                                   (right_band, bot_tops)):
                if not (x0 <= cx <= x1):
                    continue
                for t in tops:
                    if t <= cy <= t + avatar_h:
                        return True
            return False

        def _is_noise(text: str) -> bool:
            """OCR 噪音：空文本，或全部是标点/符号/异常字符（无 CJK 无字母无数字）。

            单字符（如「1」「好」「在」「嗯」）是合法消息，不得当噪声过滤——
            用户实测发「1」是真实测试消息，曾被 len<2 规则误杀。
            """
            if not text:
                return True
            # 全部是标点/符号/异常字符（无 CJK 无字母无数字）
            if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", text):
                return True
            return False

        # 逐行归位：剔噪 → 剔头像区文字 → 剔输入框"发送"按钮 → 按消息块收行。
        # 不属于任何消息块的文字（时间/日期分隔行、bot 自己的消息、更早的
        # 历史）一律丢弃——块边界由头像锚定，不猜、不降级。
        by_block: dict[int, list[dict]] = {}
        for it in items:
            text = it["text"]
            if _is_noise(text):
                continue
            cy = it["y"] + it["h"] // 2
            cx = it["x"] + it["w"] // 2
            if _in_avatar(cy, cx):
                continue
            # 输入框按钮噪声：微信输入框"发送"按钮固定在消息区右下角，OCR 会
            # 把它读成消息（真机日志：latest content='发送'）；同时防 x 靠右
            # 的按钮被并进消息尾部。
            if text == "发送" and it["x"] > 0.85 * region_w \
                    and it["y"] > 0.8 * region_h:
                continue
            hit = None
            for bi, blk in enumerate(blocks):
                if blk["top"] <= cy <= blk["bottom"]:
                    hit = bi
                    break
            if hit is None:
                continue
            by_block.setdefault(hit, []).append(it)

        msgs: list[WeChatMessage] = []
        seq = 0
        for bi, blk in enumerate(blocks):
            lines = by_block.get(bi) or []
            lines.sort(key=lambda i: (i["y"], i["x"]))
            if include_media and blk["kind"] == "image":
                # 图片本体由媒体捕获链路处理，这里只产出占位 + 发送者，供
                # 群聊全接收逐条入史/判重；图片内部的字仍然丢弃。
                seq += 1
                msgs.append(WeChatMessage(
                    id=f"visual_{seq}", chat=chat or "",
                    sender=_media_sender(lines, blk.get("media"), chat),
                    content="[图片]", type=MessageType.IMAGE,
                    y=blk["top"]))
                continue
            if not lines:
                if include_media and blk["kind"] == "text" \
                        and blk.get("panel") is None and not blk.get("media"):
                    # 无面板、无媒体的空块 = 微信自带小表情（❤ 实测 33x28
                    # 过不了通用媒体 40px 闸，OCR 也读不出字）。全接收模式
                    # 按消息记占位，否则这批消息在记忆里会整条消失。
                    seq += 1
                    msgs.append(WeChatMessage(
                        id=f"visual_{seq}", chat=chat or "", sender=chat or "",
                        content="[表情]", type=MessageType.EMOJI,
                        y=blk["top"]))
                continue
            if blk["kind"] == "image":
                # 图片消息：块内 OCR 文字全部丢弃——图片上的字不是消息内容
                # （真机 '我不是'）。图片本体由媒体捕获路径处理。
                continue
            panel = blk["panel"]
            if panel is None:continue
            pt,pb,pl,pr=panel
            heads=[i['text'].strip() for i in lines
                   if blk['avatar_top']-_pxr(5)<=i['y']+i['h']/2<pt
                   and abs(i['x']-pl)<=_pxr(35) and 0<len(i['text'].strip())<=80]
            sender = heads[0] if len(heads)==1 else chat
            content=_bubble_body(lines,panel)
            if not content or _is_noise(content):continue
            if pb>=region_h-2 or pr>=region_w-2:blk['partial']=True
            if blk["kind"]=="quote":
                blk['quote_text']=_reply_preview(lines,blk.get('quote'),pl,region_w-_pxr(86),
                                                 blk.get('quote_media'))
            seq += 1
            mtype = MessageType.FILE if blk["kind"] == "file" else MessageType.TEXT
            msgs.append(WeChatMessage(
                id=f"visual_{seq}",
                chat=chat,
                sender=sender,
                content=content,
                type=mtype,
                y=blk["top"],
            ))
            logger.debug("[归位] kind=%s anchor=%s",blk["kind"],blk["avatar_top"])

        if limit:
            msgs = msgs[-limit:]
        return msgs

    # ---- 协议：发送 ----

    def close(self) -> None:
        self._closed = True
        self._hwnd = None
        self._last_shot = None


