#!/usr/bin/env python3
"""Mechanical scorer for the video-hook-audit skill. Standard library only.

Input JSON:
{
  "video": "story-picturebook-share.mp4",
  "duration": "41.6s",
  "summary": "一句话结论",
  "scores":  {"opening": 8, "hook": 5, "cta": 5, "human": 9},
  "evidence":{"opening": "...", "hook": "...", "cta": "...", "human": "..."},
  "fix": "最该改的一处",
  "boundary": "可选，默认边界文本",
  "solutions": [
    {"issue": "问题", "evidence": "cue3 ... / t16.0 帧", "dim": "hook",
     "fix": "具体到换哪句词", "verify": "可重跑脚本或可抽帧核对的标准", "priority": "P0"}
  ]
}

正式产出（--data）必须带 solutions：1-5 条、P0 恰好一条且对齐最大短板、
每条有证据/可执行动作/客观验收。冲突时退出码 3，不写报告。
可选 --signals signals.json：与 transcript_signals.py 的事实层做机械一致性校验
（cue 引用是否存在、分数是否违反密度锚点封顶/下限）。
"""

import argparse
import json
import re
import sys
from pathlib import Path

DIMS = [
    ("opening", "前三秒抛卖点", 0.30),
    ("hook", "钩子明不明显", 0.25),
    ("cta", "转化点清不清楚", 0.25),
    ("human", "有没有真人感", 0.20),
]
KEYS = [k for k, _, _ in DIMS]
LABEL = {k: cn for k, cn, _ in DIMS}
WEIGHT = {k: w for k, _, w in DIMS}
DEFAULT_BOUNDARY = "无完播 / 互动 / 转化数据，分数只反映内容结构；抽帧为抽检，非全帧核查。"
SOL_DIMS = set(KEYS) | {"other"}
PRIORITIES = {"P0", "P1", "P2"}
SOL_FIELDS = ["issue", "evidence", "dim", "fix", "verify", "priority"]
VAGUE_FIX = ["优化节奏", "加强情绪", "提升质感", "赋能", "打造", "进一步提升", "适当调整"]
EFFECT_VERIFY = ["播放量", "完播率", "会不会爆", "转化提升", "点赞数"]


def grade(total):
    if total >= 8.0:
        return "可发"
    if total >= 6.0:
        return "小改可发"
    if total >= 4.0:
        return "需改"
    return "重做"


def evaluate(data):
    if not isinstance(data, dict):
        raise ValueError("输入必须是 JSON 对象")
    scores = data.get("scores")
    evidence = data.get("evidence", {})
    if not isinstance(scores, dict):
        raise ValueError("缺少 scores 对象")
    missing = [k for k in KEYS if k not in scores]
    if missing:
        raise ValueError("缺少评分项: " + ", ".join(LABEL[k] for k in missing))
    for k in KEYS:
        v = scores[k]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 10:
            raise ValueError(f"{LABEL[k]} 必须是 0-10 的整数，收到 {v!r}")
        e = evidence.get(k, "") if isinstance(evidence, dict) else ""
        if not str(e).strip():
            raise ValueError(f"{LABEL[k]} 缺少可观测证据")

    total = round(sum(scores[k] * WEIGHT[k] for k in KEYS), 1)
    lowest = min(scores[k] for k in KEYS)
    tied = [k for k in KEYS if scores[k] == lowest]
    weakest = tied[0]  # fixed tie-break: opening > hook > cta > human
    return {
        "video": data.get("video", "未命名视频"),
        "duration": data.get("duration", ""),
        "summary": data.get("summary", ""),
        "scores": {k: scores[k] for k in KEYS},
        "evidence": {k: str(evidence[k]).strip() for k in KEYS},
        "total": total,
        "grade": grade(total),
        "weakest": {"key": weakest, "label": LABEL[weakest], "score": lowest},
        "tie": len(tied) > 1,
        "tied_with": [LABEL[k] for k in tied[1:]],
        "fix": str(data.get("fix", "")).strip(),
        "boundary": str(data.get("boundary") or DEFAULT_BOUNDARY).strip(),
    }


def check_signals(result, sig):
    """校验证据中的 cue 引用，以及分数是否与转录信号锚点矛盾。

    锚点来自 transcript_signals.py 的事实层；这里只做机械一致性检查，
    不代替评分者给分。返回冲突说明列表，空列表表示通过。
    """
    issues = []
    rows = sig.get("rows", [])
    anchors = sig.get("anchors", {})
    flags = sig.get("flags", {})
    n = len(rows)
    scores = result["scores"]

    for k, ev in result["evidence"].items():
        for m in re.findall(r"cue\s*(\d+)", ev, re.I):
            if not 1 <= int(m) <= n:
                issues.append(f"{LABEL[k]} 证据引用了不存在的 cue{m}（底稿共 {n} 句）")

    opening = anchors.get("opening", {})
    if opening.get("jargon_hits", 0) >= 3 and opening.get("max_score_cn", 0) >= 10 and scores["opening"] < 8:
        issues.append("opening 低于 8，但开场 cue 术语命中 ≥3 且密度 ≥10")
    if (not opening.get("cue_ids") or opening.get("max_score_cn", 0) < 5) and scores["opening"] > 5:
        issues.append("opening 高于 5，但无开场 cue 或开场密度 <5")

    if flags.get("mid_density_hole") and scores["hook"] > 5:
        holes = "、".join(f"cue{c}" for c in flags["mid_density_hole"])
        issues.append(f"hook 高于 5，但底稿存在中段密度空洞 {holes}")
    if flags.get("no_question_anywhere") and scores["hook"] >= 8:
        mids = set(anchors.get("middle", {}).get("cue_ids", []))
        if not any(r.get("turn_marker") for r in rows if r.get("cue") in mids):
            issues.append("hook 给到 8 以上，但全片无提问且中段无转折标记")

    if not flags.get("first_person_cues") and scores["human"] >= 7:
        issues.append("human 给到 7 以上，但底稿无任何第一人称 cue")
    return issues


def validate_solutions(result, sig):
    """校验问题→方案表：每条有证据、可执行动作与客观验收，P0 对齐最大短板。"""
    issues = []
    sols = result.get("solutions")
    if not isinstance(sols, list) or not sols:
        return [], ["正式报告必须带 solutions 数组（1-5 条），逐条给出问题与解法"]
    if len(sols) > 5:
        return [], [f"方案表最多 5 条，现有 {len(sols)} 条；不凑数，只留证据最硬的问题"]
    cleaned = []
    n_cues = len(sig.get("rows", [])) if sig else 0
    for i, s in enumerate(sols, 1):
        if not isinstance(s, dict):
            issues.append(f"第 {i} 条不是对象")
            continue
        miss = [f for f in SOL_FIELDS if not str(s.get(f, "")).strip()]
        if miss:
            issues.append(f"第 {i} 条缺字段: {', '.join(miss)}")
            continue
        row = {f: str(s[f]).strip() for f in SOL_FIELDS}
        if row["priority"] not in PRIORITIES:
            issues.append(f"第 {i} 条 priority 必须是 P0/P1/P2，收到 {row['priority']}")
        if row["dim"] not in SOL_DIMS:
            issues.append(f"第 {i} 条 dim 非法: {row['dim']}")
        for w in VAGUE_FIX:
            if w in row["fix"]:
                issues.append(f"第 {i} 条 fix 含空话「{w}」，要具体到换哪句词 / 改哪页 / 加哪个画面")
        for w in EFFECT_VERIFY:
            if w in row["verify"]:
                issues.append(f"第 {i} 条 verify 是效果预测「{w}」，验收必须可复核")
        for m in re.findall(r"cue\s*(\d+)", row["evidence"], re.I):
            if not sig:
                issues.append(f"第 {i} 条 evidence 引用 cue{m}，但未提供 --signals 底稿")
            elif not 1 <= int(m) <= n_cues:
                issues.append(f"第 {i} 条 evidence 引用了不存在的 cue{m}（底稿共 {n_cues} 句）")
        cleaned.append(row)
    p0 = [r for r in cleaned if r["priority"] == "P0"]
    if len(p0) != 1:
        issues.append(f"P0 必须恰好一条，现有 {len(p0)} 条")
    elif p0[0]["dim"] != result["weakest"]["key"]:
        issues.append(f"P0 的 dim 必须是最大短板 {result['weakest']['key']}，收到 {p0[0]['dim']}")
    cleaned.sort(key=lambda r: ["P0", "P1", "P2"].index(r["priority"]))
    return cleaned, issues


def anchor_digest(sig):
    a, f = sig.get("anchors", {}), sig.get("flags", {})
    return {"cue_count": sig.get("cue_count"), "mean_score_cn": sig.get("mean_score_cn"),
            "thin_cue": a.get("thin", {}).get("cue_id"),
            "mid_density_hole": f.get("mid_density_hole", []),
            "cta_markers": a.get("closing", {}).get("cta_markers", [])}


def render(r):
    lines = [f"# 视频钩子体检 · {r['video']}"]
    head = f"**{r['total']} / 10 · {r['grade']}**"
    if r["duration"]:
        head += f" · {r['duration']}"
    if r["summary"]:
        head += f" · {r['summary']}"
    lines += [head, "", "| 项 | 分 | 证据 |", "|---|---|---|"]
    for k in KEYS:
        lines.append(f"| {LABEL[k]} | {r['scores'][k]} | {r['evidence'][k]} |")
    tie = f"（同分：{'、'.join(r['tied_with'])}，按固定顺序裁决）" if r["tie"] else ""
    lines += ["", f"**最大短板：{r['weakest']['label']}（{r['weakest']['score']}）**{tie}"
              f" — {r['evidence'][r['weakest']['key']]}"]
    if r["fix"]:
        lines.append(f"**最该改的一处**：{r['fix']}")
    if r.get("solutions"):
        lines += ["", "## 问题 → 解决方案", "",
                  "| 优先级 | 问题（证据） | 怎么改 | 改完怎么验 |", "|---|---|---|---|"]
        for s in r["solutions"]:
            lines.append(f"| {s['priority']} | {s['issue']} · {s['evidence']} | {s['fix']} | {s['verify']} |")
        lines.append("")
    lines += [f"> 边界：{r['boundary']}", ""]
    return "\n".join(lines)


def build_parser():
    p = argparse.ArgumentParser(description="视频钩子体检 · 机械算分")
    p.add_argument("--data", help="输入 JSON 文件")
    p.add_argument("--scores", help="快速模式：四项分数，逗号分隔 8,5,5,9")
    p.add_argument("--evidence", help="快速模式：四项证据，用 | 分隔")
    p.add_argument("--video", default="未命名视频", help="快速模式片名")
    p.add_argument("--fix", default="", help="最该改的一处")
    p.add_argument("--report", help="把 markdown 报告写到该路径")
    p.add_argument("--signals", help="transcript_signals.py 产出的 signals.json，用于机械锚点校验")
    p.add_argument("--json", action="store_true", help="stdout 输出完整 JSON（默认只输出摘要）")
    return p


def main():
    args = build_parser().parse_args()
    if args.data:
        p = Path(args.data)
        if not p.is_file():
            print(f"找不到输入文件: {p}", file=sys.stderr)
            return 2
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"JSON 解析失败: {e}", file=sys.stderr)
            return 2
    elif args.scores:
        try:
            nums = [int(x.strip()) for x in args.scores.split(",")]
        except ValueError:
            print("--scores 必须是四个整数，逗号分隔", file=sys.stderr)
            return 2
        if len(nums) != 4:
            print("--scores 需要恰好四个值: opening,hook,cta,human", file=sys.stderr)
            return 2
        ev = [x.strip() for x in (args.evidence or "").split("|")]
        if len(ev) != 4 or not all(ev):
            print("--evidence 需要恰好四段，用 | 分隔，且每段非空", file=sys.stderr)
            return 2
        data = {"video": args.video, "scores": dict(zip(KEYS, nums)),
                "evidence": dict(zip(KEYS, ev)), "fix": args.fix}
    else:
        print("需要 --data <json> 或 --scores 8,5,5,9 --evidence '...|...|...|...'", file=sys.stderr)
        return 2
    try:
        result = evaluate(data)
    except ValueError as e:
        print(f"校验失败: {e}", file=sys.stderr)
        return 2
    sig = None
    if args.signals:
        sp = Path(args.signals)
        if not sp.is_file():
            print(f"找不到信号底稿: {sp}", file=sys.stderr)
            return 2
        try:
            sig = json.loads(sp.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"signals.json 解析失败: {e}", file=sys.stderr)
            return 2
        issues = check_signals(result, sig)
        if issues:
            print("锚点冲突（请按 scoring-rubric.md 改分或补证据，不要绕过）:", file=sys.stderr)
            for s in issues:
                print(f"  - {s}", file=sys.stderr)
            return 3
        result["anchors"] = anchor_digest(sig)

    if args.data:
        sols, sol_issues = validate_solutions({**result, "solutions": data.get("solutions")}, sig)
        if sol_issues:
            print("方案表不合格（按 solution-spec.md 补齐，不要绕过）:", file=sys.stderr)
            for s in sol_issues:
                print(f"  - {s}", file=sys.stderr)
            return 3
        result["solutions"] = sols
    else:
        print("提示：快速模式不生成方案表；正式产出请用 --data 并带 solutions。", file=sys.stderr)

    md = render(result)
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(md if not args.report else f"报告已写入 {args.report}")
        if not args.report:
            pass
        else:
            print(json.dumps({"total": result["total"], "grade": result["grade"],
                              "weakest": result["weakest"]["label"], "score": result["weakest"]["score"],
                              "tie": result["tie"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
