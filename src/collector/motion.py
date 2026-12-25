# Adapted from https://github.com/Hongweo/wechat-chat-extractor/blob/7c2cf651803359c8ce558f8fe9bc22ea6495d14d/wxextract/imaging.py
# MIT License
# 
# Copyright (c) 2026 张鸿伟 (Hongweo)
# 
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
# 
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
# 
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""图像处理：相邻截图的重叠检测与长图拼接。

思路：
- 滚动截图时相邻两帧存在大片重叠。对灰度图做块平均降采样后，
  枚举「下一帧相对上一帧下移了多少行」，找到让重叠区差异最小的位移。
- 先粗后细：先在 1/4 分辨率上找候选，再在原分辨率附近细化到 1px。
- 优先选择「能对上的最小位移」（即最大重叠），避免在纯色区域误判。
"""

from __future__ import annotations

import numpy as np
from PIL import Image

# 允许拼接超长图（默认 PIL 会在约 1.8 亿像素时抛 DecompressionBombError）



def to_gray(img: Image.Image) -> np.ndarray:
    """转成 float32 灰度矩阵。"""
    return np.asarray(img.convert("L"), dtype=np.float32)


def frame_diff(a: np.ndarray, b: np.ndarray) -> float:
    """两帧整体平均绝对差（灰度级）。"""
    return float(np.abs(a - b).mean())


def _block_mean(gray: np.ndarray, f: int) -> np.ndarray:
    h, w = gray.shape
    h2, w2 = (h // f) * f, (w // f) * f
    return gray[:h2, :w2].reshape(h2 // f, f, w2 // f, f).mean(axis=(1, 3))


def find_shift(
    prev_gray: np.ndarray,
    next_gray: np.ndarray,
    min_overlap: float = 0.05,
    max_overlap: float = 0.97,
    tex_min: float = 4.0,
) -> tuple[int, float]:
    """计算 next 相对 prev 向下移动的像素数 s（0 < s < H）。

    prev 是内容更靠上的帧，next 是向下滚动后的帧：
    next[0 : H-s] 应与 prev[s : H] 相同。

    评分 = 重叠区平均绝对差 + 纹理不足惩罚：只有几行纯色背景的"假匹配"
    误差也很小，但内容纹理（标准差）几乎为 0，会被惩罚掉。
    返回 (shift_px, match_error)。match_error 为重叠区平均绝对差，
    越小越可信（正常 < 1.5）。
    """
    H, W = prev_gray.shape
    # 去掉左右边缘，避免滚动条/边框干扰
    x0, x1 = int(W * 0.04), max(int(W * 0.96), int(W * 0.04) + 8)
    A_full = prev_gray[:, x0:x1]
    B_full = next_gray[:, x0:x1]

    f = 4
    A = _block_mean(A_full, f)
    B = _block_mean(B_full, f)
    h = A.shape[0]

    min_ov_rows = max(4, int(h * min_overlap))
    max_s = min(h - min_ov_rows, int(h * max_overlap))
    if max_s < 1:
        return 0, float("inf")

    # 前缀和：快速求 A[s:] 的均值与标准差（纹理）
    flat = A.reshape(h, -1).astype(np.float64)
    rows = flat.shape[1]
    csum = np.concatenate([[0.0], np.cumsum(flat.sum(axis=1))])
    csq = np.concatenate([[0.0], np.cumsum((flat * flat).sum(axis=1))])
    total_n = h * rows

    errs = np.empty(max_s + 1, dtype=np.float64)
    texs = np.empty(max_s + 1, dtype=np.float64)
    errs[0] = np.inf
    texs[0] = 0.0
    for s in range(1, max_s + 1):
        ov = h - s
        errs[s] = float(np.abs(A[s:] - B[:ov]).mean())
        n = total_n - s * rows
        if n > 0:
            mean = (csum[h] - csum[s]) / n
            var = max(0.0, (csq[h] - csq[s]) / n - mean * mean)
            texs[s] = float(np.sqrt(var))
        else:
            texs[s] = 0.0

    # 评分：误差 + 纹理不足惩罚
    score = errs + 0.6 * np.maximum(0.0, tex_min - texs)
    score[0] = np.inf
    best_score = float(score[1:].min())
    tol = max(0.5, best_score * 0.15 + 0.25)
    cand = np.where(score[1:] <= best_score + tol)[0] + 1
    # 在同样好的候选里优先选「纹理更足」的，其次选重叠更大的（s 更小）
    if len(cand) > 1:
        tex_c = texs[cand]
        good = cand[tex_c >= tex_c.max() * 0.6]
        s = int(good[0]) if len(good) else int(cand[0])
    else:
        s = int(cand[0]) if len(cand) else int(errs[1:].argmin() + 1)

    # 原分辨率细化
    lo = max(1, (s - 1) * f)
    hi = min(H - 1, (s + 1) * f)
    best = (float("inf"), s * f)
    for sf in range(lo, hi + 1):
        ov = H - sf
        if ov < 8:
            continue
        e = float(np.abs(A_full[sf:] - B_full[:ov]).mean())
        if e < best[0]:
            best = (e, sf)
    return best[1], best[0]



def scan(owner,image,header,ocr):
    """Upward scroll. Always re-read header. Match only textured, unchanged overlap."""
    old=getattr(owner,'last_page',None)
    owner.motion_shift=0
    owner.reused_lines=0
    width,height=image.size
    def save(lines):
        owner.last_page=(image,header,lines)
        return lines
    if not old or old[0].size!=image.size or old[1]!=header or height-header<240:
        return save(ocr(image))
    prev,_,lines=old
    if image.crop((0,0,width,header)).tobytes()!=prev.crop((0,0,width,header)).tobytes():
        return save(ocr(image))
    box=(0,header,width,height)
    a,b=to_gray(image.crop(box)),to_gray(prev.crop(box))
    if np.array_equal(a,b):
        return save(ocr(image))
    shift,err=find_shift(a,b,min_overlap=.38,max_overlap=.62)
    pad=max(12,width//40)
    if shift<12 or err>1.2 or shift>=a.shape[0]-120:
        return save(ocr(image))
    # Ignore outer borders and scroll bar, but reject changed text, animation and flat backgrounds.
    x=a[shift+8:-8,pad:-pad]
    y=b[8:-shift-8,pad:-pad]
    if not x.size or x.std()<6 or not np.array_equal(x,y):
        return save(ocr(image))
    owner.motion_shift=shift
    # Place the seam between text lines, not through a bubble label.
    seam=header+shift+60
    for it in sorted(lines,key=lambda z:z['y']):
        top=it['y']+shift
        if top-10<seam<top+it['h']+10:seam=top+it['h']+10
    if seam+48>height*.82:
        return save(ocr(image))
    reuse=[dict(it,y=it['y']+shift) for it in lines if it['y']+shift>=seam and it['y']+it['h']+shift<=height-3]
    if not reuse:return save(ocr(image))
    fresh=ocr(image.crop((0,0,width,seam+40)))
    if not any(it['y']+it['h']//2<header for it in fresh) or any(it['y']<seam<it['y']+it['h'] for it in fresh):
        return save(ocr(image))
    owner.reused_lines=len(reuse)
    return save([it for it in fresh if it['y']<seam]+reuse)
