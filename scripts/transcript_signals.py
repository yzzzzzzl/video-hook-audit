#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中文逐句信号底稿：把口播转录变成可复核的事实层，供四项打分引用。

本脚本只产出事实与机械信号，不给四项打分、不裁决最大短板（那是
score.py 的职责）。信号口径沿用 master-skill transcript_scorer 的定义：
  +1 术语命中 / +1 决策动词 / +2 专名 / +1 数字 / +1 缩写
  -2 开场寒暄或广告句 / -1 短句（英文分词下 <10 words）
中文适配：原工具用 len(text.split())，中文恒为 1，密度会失真。这里用
中文字符数作分母，并加回那 1 分短句扣减，公式为
  raw / max(chars, 10) * 100
与 score_cn.py 的中文适配版完全一致，便于和既有分析产物逐位核对。

输入 JSONL 每行至少含 start / end / text；若已带 scoring 字段（参考工具
的 scored.jsonl），直接复用其信号计数，保证与上游结果一致。

用法：
  python transcript_signals.py --transcript cues.jsonl --jargon jargon.txt --out signals.json
  python transcript_signals.py --transcript cues.jsonl --json     # 打到 stdout
"""

import argparse
import json
import re
import sys
from pathlib import Path

# ---- 与参考工具一致的信号定义 ------------------------------------------------
PROPER_NOUN = re.compile(r"\b([A-Z][a-zA-Z]{1,29}(?:[\s\-][A-Z][a-zA-Z]{1,29}){0,3})\b")
NUMBER_OR_PCT = re.compile(r"\b(?:\d{1,4}(?:\.\d+)?%|\d{2,}(?:[,，]\d{3})*(?:\.\d+)?)\b")
ACRONYM = re.compile(r"\b([A-Z]{2,6})\b")

DECISION_VERBS = [
    r"\bwe use\b", r"\bwe chose\b", r"\bwe went with\b", r"\bI prefer\b",
    r"\bI'd go with\b", r"\bI recommend\b", r"\byou should\b",
    r"\binstead of\b", r"\bthe trick is\b", r"\bthe key is\b",
    r"\brule of thumb\b", r"\bthe right call\b",
    "选择", "推荐", "决定", "用[^,，。]{0,10}的方式", "我会(?:选|用|走|去)",
    "建议", "应该", "千万不要", "不要", "宁可", "宁愿",
    "[关键诀窍核心]在于",
]
DECISION_RE = re.compile("(" + "|".join(DECISION_VERBS) + ")", re.IGNORECASE)

OPENER_CLOSER_AD = [
    r"^welcome to\b", r"^hi\s+(?:everyone|guys|all)\b", r"^hello\s+(?:everyone|guys|all)\b",
    r"^thanks for (?:listening|joining)",
    r"\b(?:like|subscribe|share)\b.{0,40}\b(?:channel|podcast|video)\b",
    r"\bsponsored by\b", r"\bbrought to you by\b", r"\b(?:promo|coupon)\s+code\b",
    r"\bgo to .* and use code\b",
    r"^欢迎", r"^大家好", r"^各位听众",
    r"\b(?:订阅|关注|点赞)\s*(?:我们的)?\s*(?:频道|节目|播客)",
    r"\b本期由.{0,30}赞助\b", r"\b感谢收听\b", r"^[嗯哦呃嗯啊喂哎]",
]
OPENER_RE = re.compile("(" + "|".join(OPENER_CLOSER_AD) + ")", re.IGNORECASE)

# ---- 本 skill 新增的结构信号（只报事实，不判分）-----------------------------
TURN_RE = re.compile(r"怎么办|为什么|怎么|其实|但是|可是|结果|没想到|反而|问题是|查不到|失败|坑|翻车|然而|却")
QUESTION_RE = re.compile(r"[?？]|怎么办|为什么|怎么")
CTA_RE = re.compile(r"评论区|留言|私信|链接|自取|主页|简介|领|发我|下载|关注|扣[0-9１-９一二]")
FIRST_PERSON_RE = re.compile(r"我|咱|这两天|最近做了|自己做")


def load_jargon(path):
    if not path or not Path(path).is_file():
        return set()
    out = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].strip().lower()
        if s:
            out.add(s)
    return out


def score_cue(text, jargon):
    """复用参考工具的信号计数（英文 word_count 仍照原样，便于对齐上游）。"""
    lower = text.lower()
    proper = [p for p in PROPER_NOUN.findall(text)
              if p.lower() not in {"i", "the", "and", "but", "we", "you", "they"}]
    n_openers = len(OPENER_RE.findall(text))
    if n_openers >= 2:
        return {"hard_zeroed": True, "raw_score": 0.0, "word_count": len(text.split()),
                "proper_nouns": 0, "numbers": 0, "acronyms": 0,
                "decision_verbs": 0, "openers_ads": n_openers,
                "jargon_hits": 0}
    raw = (2.0 * len(proper)
           + len(NUMBER_OR_PCT.findall(text))
           + len([a for a in ACRONYM.findall(text) if a not in {"I", "II", "III"}])
           + len(DECISION_RE.findall(text))
           + sum(1 for j in jargon if j and j in lower)
           - 2.0 * n_openers)
    wc = len(text.split())
    if wc < 10:
        raw -= 1.0
    return {"raw_score": round(raw, 2), "word_count": wc,
            "proper_nouns": len(proper), "numbers": len(NUMBER_OR_PCT.findall(text)),
            "acronyms": len([a for a in ACRONYM.findall(text) if a not in {"I", "II", "III"}]),
            "decision_verbs": len(DECISION_RE.findall(text)), "openers_ads": n_openers,
            "jargon_hits": sum(1 for j in jargon if j and j in lower)}


def to_seconds(value):
    """SRT 时间码 / 秒数 / mm:ss 统一转秒。"""
    s = str(value).strip().replace(",", ".")
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return float(s)
    parts = s.split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
    except ValueError:
        pass
    return 0.0


def read_cues(path):
    cues = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            c = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"第 {i} 行不是合法 JSON: {e}")
        if not str(c.get("text", "")).strip():
            raise ValueError(f"第 {i} 行缺少 text")
        cues.append(c)
    if not cues:
        raise ValueError("转录文件没有任何 cue")
    return cues


def analyze(path, jargon_path):
    cues = read_cues(path)
    jargon = load_jargon(jargon_path)
    rows = []
    for i, c in enumerate(cues, 1):
        text = str(c["text"])
        s = c.get("scoring") if isinstance(c.get("scoring"), dict) else None
        reused = s is not None
        if s is None:
            s = score_cue(text, jargon)
        raw = float(s.get("raw_score", 0))
        if s.get("word_count", 99) < 10 and not s.get("hard_zeroed"):
            raw += 1  # 抵消英文分词对中文恒为 1 的短句扣分
        chars = len(text)
        rows.append({
            "cue": i, "start": str(c.get("start", "")), "end": str(c.get("end", "")),
            "start_s": round(to_seconds(c.get("start", 0)), 3),
            "end_s": round(to_seconds(c.get("end", 0)), 3),
            "duration_s": round(to_seconds(c.get("end", 0)) - to_seconds(c.get("start", 0)), 3),
            "text": text, "chars": chars, "raw": round(raw, 2),
            "score_cn": round(raw / max(chars, 10) * 100.0, 2),
            "jargon": int(s.get("jargon_hits", 0)),
            "decision": int(s.get("decision_verbs", 0)),
            "proper": int(s.get("proper_nouns", 0)),
            "numbers": int(s.get("numbers", 0)),
            "openers_ads": int(s.get("openers_ads", 0)),
            "reused_upstream": reused,
            "turn_marker": bool(TURN_RE.search(text)),
            "question": bool(QUESTION_RE.search(text)),
            "cta_markers": sorted(set(CTA_RE.findall(text))),
            "first_person": bool(FIRST_PERSON_RE.search(text)),
        })

    mean = round(sum(r["score_cn"] for r in rows) / len(rows), 2)
    opening = [r for r in rows if r["start_s"] < 3.0]
    closing = rows[-1]
    middle = [r for r in rows if r not in opening and r is not closing]
    min_density = min(rows, key=lambda r: r["score_cn"])
    # 中段信息空洞：非开场非结尾、够长、密度不足均值一半、且无转折或提问。
    # 过渡短句（如「看一下效果」）密度虽为 0，但不构成塌陷，靠时长门槛排除。
    holes = [r for r in middle if r["duration_s"] >= 5.0
             and r["score_cn"] < mean * 0.5
             and not r["turn_marker"] and not r["question"]]
    # thin 供 hook 项引用：优先取最长的信息空洞，否则退回全局最薄句。
    thin = max(holes, key=lambda r: r["duration_s"]) if holes else min_density

    return {
        "source": str(path),
        "jargon_terms": len(jargon),
        "cue_count": len(rows),
        "duration_s": round(rows[-1]["end_s"] - rows[0]["start_s"], 3),
        "mean_score_cn": mean,
        "rows": rows,
        "anchors": {
            "opening": {"cue_ids": [r["cue"] for r in opening],
                        "max_score_cn": max([r["score_cn"] for r in opening], default=0),
                        "decision_verbs": sum(r["decision"] for r in opening),
                        "jargon_hits": sum(r["jargon"] for r in opening)},
            "middle": {"cue_ids": [r["cue"] for r in middle],
                       "mean_score_cn": round(sum(r["score_cn"] for r in middle) / len(middle), 2) if middle else None},
            "closing": {"cue_id": closing["cue"], "text": closing["text"],
                        "score_cn": closing["score_cn"], "cta_markers": closing["cta_markers"]},
            "thin": {"cue_id": thin["cue"], "start": thin["start"], "end": thin["end"],
                     "duration_s": thin["duration_s"], "score_cn": thin["score_cn"],
                     "ratio_to_mean": round(thin["score_cn"] / mean, 2) if mean else 0,
                     "turn_marker": thin["turn_marker"], "question": thin["question"],
                     "is_mid_hole": bool(holes)},
            "min_density": {"cue_id": min_density["cue"], "text": min_density["text"],
                            "score_cn": min_density["score_cn"]},
        },
        "flags": {
            "mid_density_hole": [r["cue"] for r in holes],
            "no_question_anywhere": not any(r["question"] for r in rows),
            "no_decision_verbs_in_first_half": not any(r["decision"] for r in rows[:max(1, len(rows) // 2)]),
            "zero_signal_cues": [r["cue"] for r in rows if r["jargon"] == 0 and r["decision"] == 0],
            "cta_marker_cues": [r["cue"] for r in rows if r["cta_markers"]],
            "first_person_cues": [r["cue"] for r in rows if r["first_person"]],
        },
        "note": "信号层只报事实；四项分数由评分者按 scoring-rubric.md 判定，总分与短板由 score.py 机械裁决。",
    }


def main():
    p = argparse.ArgumentParser(description="视频钩子体检 · 中文逐句信号底稿")
    p.add_argument("--transcript", required=True, help="逐句转录 JSONL（start/end/text）")
    p.add_argument("--jargon", help="术语表 txt，一行一词，# 后为注释")
    p.add_argument("--out", help="写 signals.json 到该路径")
    p.add_argument("--json", action="store_true", help="把完整结果打到 stdout")
    a = p.parse_args()
    if not Path(a.transcript).is_file():
        print(f"找不到转录文件: {a.transcript}", file=sys.stderr)
        return 2
    try:
        res = analyze(a.transcript, a.jargon)
    except (ValueError, OSError) as e:
        print(f"解析失败: {e}", file=sys.stderr)
        return 2
    if a.out:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif not a.out:
        a_ = res["anchors"]
        f_ = res["flags"]
        print(f"cues={res['cue_count']} 均分={res['mean_score_cn']} 时长={res['duration_s']}s")
        for r in res["rows"]:
            print(f"  cue{r['cue']} {r['start']}→{r['end']} 密度={r['score_cn']:>6} "
                  f"术语={r['jargon']} 决策={r['decision']} 转折={int(r['turn_marker'])} {r['text']}")
        print(f"最薄句: cue{a_['thin']['cue_id']} ({a_['thin']['duration_s']}s, {a_['thin']['score_cn']}) "
              f"| 中段空洞: {f_['mid_density_hole']} | 全片无提问: {f_['no_question_anywhere']}")
        print(f"开场 cue: {a_['opening']['cue_ids']} | 结尾 CTA 标记: {a_['closing']['cta_markers']}")
    else:
        print(f"底稿已写入 {a.out} | cues={res['cue_count']} 均分={res['mean_score_cn']} "
              f"最薄句=cue{res['anchors']['thin']['cue_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
