"""本机群窗口文字识别。只接受负责人在共享预览中选定的裁剪图片，不访问桌面或客户端。"""
import base64
import io
import re
import threading
import unicodedata
from difflib import SequenceMatcher
from feishu import SourceError

_MODEL=None
_LOCK=threading.Lock()

def normal(value):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(value))).casefold()

def load_image(encoded):
    from PIL import Image
    if not isinstance(encoded,str) or not 80<len(encoded)<3400000:
        raise SourceError("预览画面过小或过大，请调整窗口。")
    try:
        data=base64.b64decode(encoded,validate=True)
        with Image.open(io.BytesIO(data),formats=['PNG','JPEG']) as pic:
            if not (320<=pic.width<=1800 and 220<=pic.height<=1800):
                raise SourceError("请将群聊区域放大，保留顶部含人数的群名。")
            return pic.convert("RGB")
    except (ValueError,OSError,Image.DecompressionBombError):
        raise SourceError("本机预览画面无法解析。") from None

def recognize(encoded):
    global _MODEL
    with _LOCK:
        image=load_image(encoded)
        try:
            from rapidocr_onnxruntime import RapidOCR
            import cv2,numpy as np
            if _MODEL is None:
                cv2.setNumThreads(2)
                _MODEL=RapidOCR(use_angle_cls=False)
            pixels=np.asarray(image)
            # 横向裁剪后保留足够的下边距，减小小字号昵称在检测器中被切碎的概率。
            h,w=pixels.shape[:2]
            pad=max(0,int(w*.903)-h)
            bgr=np.ascontiguousarray(pixels[:,:,::-1])
            if pad:
                tone=int(np.median(pixels[::8,::8]))
                bgr=cv2.copyMakeBorder(bgr,0,pad,0,0,cv2.BORDER_CONSTANT,value=(tone,tone,tone))
            result,_=_MODEL(bgr)
        except Exception as e:
            raise SourceError("离线识别组件未能运行，检查系统运行库和可用内存。"+type(e).__name__) from None
        boxes=[]
        for points,txt,score in (result or []):
            xx,yy=zip(*points)
            if float(score)>=.62 and txt.strip():
                boxes.append((int(min(xx)),int(min(yy)),int(max(xx)),int(max(yy)),txt.strip(),round(float(score),3)))
        return parse(pixels,boxes)

def parse(pixels,boxes):
    import cv2,numpy as np
    h,w=pixels.shape[:2]
    ordered=sorted(boxes,key=lambda b:(b[1],b[0]))
    title=None
    for b in ordered:
        if b[1]>min(h*.24,155) or b[0]>w*.55:continue
        s=unicodedata.normalize("NFKC",b[4]).strip()
        hit=re.match(r'^(.{1,100}?)\s*[\(（]\s*(\d{1,5})\s*[\)）]',s)
        if not hit and len(s)<=100:
            for c in ordered:
                if abs(c[1]-b[1])<12 and 0<=c[0]-b[2]<=60:
                    hit=re.match(r'^(.{1,100}?)\s*\(\s*(\d{1,5})\s*\)',s+unicodedata.normalize('NFKC',c[4]))
                    if hit:break
        if hit and int(hit[2])>=2:
            title=hit[1].strip();header=b[3];break
    if not title:raise SourceError("未读到顶部的群名和人数。请保留类似「学习群 (28)」的标题，放大窗口后重试。")
    # 从中心空白区估计聊天底色，用矩形气泡限定正文。不会将整屏 OCR 结果直接存作发言。
    gray=cv2.cvtColor(pixels,cv2.COLOR_RGB2GRAY)
    bg=int(np.bincount(gray[h//4:,w//4:w*3//4].ravel(),minlength=256).argmax())
    mask=(np.maximum(np.abs(gray.astype('int16')-bg),pixels.max(axis=2)-pixels.min(axis=2))>6).astype('uint8')*255
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    bubbles=[]
    for contour in contours:
        x,y,bw,bh=cv2.boundingRect(contour)
        if y<header+3 or y+bh>=h-1 or bw<24 or bh<20 or bw>.88*w or bh>h*.62:continue
        if cv2.contourArea(contour)<bw*bh*.78:continue
        region=pixels[y:y+bh,x:x+bw]
        # 要求气泡内部具有较大面积的纯色背景，排除大部分相片、视频、昵称和头像。
        color=np.median(region[::3,::3],axis=(0,1))
        solid=(np.abs(region[::3,::3].astype(float)-color).max(axis=2)<8).mean()
        if solid<.57:continue
        outgoing=color[1]-color[0]>22 and color[1]-color[2]>18 and x+bw>w*.54
        if not outgoing and (x<max(30,w*.036) or x>w*.45 or color.max()-color.min()>25):continue
        inside=[b for b in ordered if x-3<=(b[0]+b[2])/2<=x+bw+3 and y<=(b[1]+b[3])/2<=y+bh and b[0]>=x-13 and b[2]<=x+bw+13]
        if not inside:continue
        bubbles.append((x,y,bw,bh,outgoing,inside))
    out=[]
    for x,y,bw,bh,own,inside in sorted(bubbles,key=lambda z:z[1]):
        height=max(12,min(42,inside[0][3]-inside[0][1]))
        names=[b for b in ordered if b[1]>header and -height*.35<=y-b[3]<=height*1.3 and
               abs(b[0]-x)<height*1.55 and b[3]-b[1]<height*1.35 and b[0]<w*.44 and
               not any(other[1]<=b[1]+3<other[1]+other[3] and other[0]<=b[0]<other[0]+other[2] for other in bubbles)]
        sender='我' if own else names[-1][4] if names else '待核对成员'
        lines=[]
        for b in inside:
            if not lines or abs(b[1]-lines[-1][0][1])>height*.55:lines.append([])
            lines[-1].append(b)
        text='\n'.join(''.join(b[4] for b in sorted(line,key=lambda c:c[0])) for line in lines)
        out.append(dict(sender=sender[:80],text=text[:6000],score=min(b[5] for b in inside),y=y))
    return {'title':title,'items':out}

def same(a,b):
    x,y=normal(a["text"]),normal(b["text"])
    u,v=normal(a["sender"]),normal(b["sender"])
    if u!=v and '待核对成员' not in (u,v):return False
    return x==y or (min(len(x),len(y))>=12 and SequenceMatcher(None,x,y).ratio()>=.94)

def delta(old,new):
    if not old:return new,False
    if not new:return [],False
    # 最大连续重叠匹配，保留连续两条同文。没有重叠时标记可见区可能发生跳变。
    for n in range(min(len(old),len(new)),0,-1):
        if all(same(a,b) for a,b in zip(old[-n:],new[:n])):
            return new[n:],False
    if any(all(same(a,b) for a,b in zip(old[i:i+len(new)],new)) for i in range(len(old)-len(new)+1)):
        return [],False
    return new,True
