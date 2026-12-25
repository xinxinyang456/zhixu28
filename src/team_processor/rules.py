"""纯规则。附件正文由上游提取，不执行附件内容。"""

import re
from rapidfuzz import process, fuzz

QUESTION = re.compile(r"[?？]|怎么|如何|为什么|几点|哪里|请问|是否|能否|什么时候|吗$")
CHECK = re.compile(
    r"^(?:今日|今天|我来|我要|补)?(?:#?打卡|提交作业|交作业|补交)(?:[：:\s，,]|$)"
)
LEAVE = re.compile(r"^(?:今天|今日|我想|我要|申请|我)?请假")


def split(m):
    intents = {}
    body = []
    text = re.sub(r"(?<!^)(?=请问)", "。", m.get("text", ""))
    for part in re.split(r"[。！!\n；;，,]|(?<=[?？])", text):
        s = part.strip()
        if not s:
            continue
        if CHECK.match(s) and QUESTION.search(s):
            rest = CHECK.sub("", s).strip()
            boundary = re.search(
                r"(?:今晚|今天)?(?:几点|怎么|如何|能否|是否|什么时候)", rest
            )
            if boundary and boundary.start() > 0:
                intents["打卡"] = True
                body.append(rest[: boundary.start()])
                s = rest[boundary.start() :]
        if QUESTION.search(s):
            intents.setdefault("答疑", []).append(s)
        elif LEAVE.match(s):
            intents["请假"] = LEAVE.sub("", s).strip(" ：:")
        elif CHECK.match(s):
            intents["打卡"] = True
            body.append(CHECK.sub("", s).strip())
        else:
            if "请假" in intents:
                intents["请假"] += s
            else:
                body.append(s)
    if "打卡" in intents or m.get("submission") is True:
        intents["打卡"] = "".join(body)
    return intents


def normalize(s):
    return re.sub(r"[\W_]|请问", "", s).lower()


class AnswerBank:
    def __init__(self, faq):
        self.approved = [
            (normalize(alias), f)
            for f in faq
            if f["approved"] is True
            for alias in f["questions"]
        ]
        self.index = {}

    def candidates(self, task):
        if task not in self.index:
            rows = [(q, f) for q, f in self.approved if f.get("task") in (None, task)]
            exact = {}
            for q, f in rows:
                exact.setdefault(q, {})[f["id"]] = f
            self.index[task] = (rows, [q for q, _ in rows], exact)
        return self.index[task]


def answer(question, bank, task):
    q = normalize(question)
    if len(q) < 3 or q in (
        "这个可以吗",
        "怎么办",
        "可以吗",
        "怎么弄",
        "怎么做",
        "这个呢",
    ):
        return "需追问", "缺少具体问题", "请补充任务编号和你遇到的具体问题。"
    choices, aliases, exact = bank.candidates(task)
    if q in exact:
        if len(exact[q]) != 1:
            return "待人工", "审核答案有冲突", None
        f = next(iter(exact[q].values()))
        return "已拟答", f"{f['id']} · 精确匹配", f["answer"]
    hits = process.extract(q, aliases, scorer=fuzz.ratio, limit=None, score_cutoff=92)
    if hits:
        _, score, i = hits[0]
        f = choices[i][1]
        ambiguous = any(
            choices[j][1]["id"] != f["id"] and score - v < 5 for _, v, j in hits
        )
        safe = score == 100 or (
            len(q) >= 10
            and not re.search("不|没|无|非|别|[0-9]|明天|昨天", q + choices[i][0])
        )
        if safe and not ambiguous:
            return "已拟答", f"{f['id']} · 相似度 {score:.1f}", f["answer"]
    return "待人工", "没有唯一可信的已审核答案", None


def verify(m, body, task):
    if m.get("read") is not True:
        return "待核验", "原消息未完整读取"
    materials = [("文字", body)] if body else []
    for a in m.get("attachments", []):
        kind = a["type"]
        if kind in task["accept"] and (
            a.get("read") is not True or not a.get("content", "").strip()
        ):
            return "待核验", kind + "原件或正文未能读取"
        materials.append((kind, a.get("content", "")))
    reasons = []
    for kind, content in materials:
        if kind not in task["accept"]:
            reasons.append(kind + "不符合材料类型")
            continue
        clean = re.sub(r"[\W_]", "", content)
        missing = [w for w in task["required"] if w not in content]
        if len(clean) >= task["min_chars"] and not missing:
            return "已通过", f"{kind}正文 {len(clean)} 字，满足要求"
        reasons.append(
            f"{kind}需至少 {task['min_chars']} 字"
            + ("，缺少" + ",".join(missing) if missing else "")
        )
    return (
        "需补充材料",
        "；".join(reasons) or "未附材料，请提交" + "、".join(task["accept"]) + "之一",
    )
