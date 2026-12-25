"""已有明文消息的内容适配器，只处理普通 SQLite 值及 Zstandard 压缩正文。"""
import hashlib
import xml.etree.ElementTree as ET

LIMIT = 8 * 1024 * 1024
TYPES = {1:"文字",3:"图片",34:"语音",37:"验证",42:"名片",43:"视频",47:"表情",
         48:"位置",49:"应用消息",50:"通话",10000:"系统",10002:"系统"}
SUBTYPES = {5:"链接",6:"文档",19:"合并转发",33:"小程序",36:"小程序",57:"引用",62:"拍一拍"}
try:
    import zstandard
except ImportError:
    zstandard = None


def table_for(room):
    # 仅按快照中既有的表名约定定位消息表，会话名本身不能作为 SQL。
    return "Msg_"+hashlib.md5(room.encode(),usedforsecurity=False).hexdigest()


def qualify(path):
    if not path.is_file() or path.is_symlink():
        return False
    with path.open("rb") as fd:
        return fd.read(16)==b"SQLite format 3\x00"


def unpack(value):
    if value is None:
        return ""
    if isinstance(value,str):
        return value
    raw = bytes(value)
    if raw.startswith(b"\x28\xb5\x2f\xfd"):
        if not zstandard:
            raise ValueError("缺少 zstandard")
        try:
            length = zstandard.frame_content_size(raw)
            if length > LIMIT:
                raise ValueError("正文超过 8 MiB")
            dec = zstandard.ZstdDecompressor(max_window_size=32768)
            if length >= 0:
                raw = dec.decompress(raw, max_output_size=LIMIT)
            else:
                with dec.stream_reader(raw) as stream:
                    raw = stream.read(LIMIT+1)
        except zstandard.ZstdError as ex:
            raise ValueError("压缩正文读取失败") from ex
    if len(raw)>LIMIT:
        raise ValueError("正文超过 8 MiB")
    try:
        return raw.decode("utf-8")
    except UnicodeError as ex:
        raise ValueError("非 UTF-8 正文") from ex


def details(text,kind,ref):
    """返回可见文字和材料引用。未提供附件原件或转发子项时绝不将标题标作全文。"""
    if kind == "文字":
        return text,[],None,"已读取" if text.strip() else "空正文待核验"
    node = None
    if "<msg" in text and "<!DOCTYPE" not in text.upper():
        try:
            node = ET.fromstring(text[text.index("<msg"):])
        except (ET.ParseError,ValueError):
            pass
    title,summary,parent = "","",None
    if node is not None:
        title = (node.findtext("appmsg/title") or "").strip()
        summary = (node.findtext("appmsg/des") or "").strip()
        parent = node.findtext("appmsg/refermsg/svrid") or None
    if kind == "引用" and title:
        return title,[],parent,"已读取"
    if kind in ("图片","语音","视频","文档","表情","合并转发","链接","小程序","名片"):
        material = {"类型":kind,"原消息引用":ref,"标题":title,"已读取":False,"正文":"",
                    "原因":"仅有聊天记录，材料原件或转发正文未核验"}
        return "\n".join(x for x in (title,summary) if x),[material],parent,"仅引用"
    if title:
        return "\n".join(x for x in (title,summary) if x),[],parent,"仅标题或摘要"
    if not text.strip() or text.lstrip().startswith("<"):
        return "",[],parent,"结构化消息待核验"
    return text,[],parent,"已读取"



