# AGENTS.md · 给接手本仓库的 Agent

本仓库是一个可移植的 Agent Skill（`video-hook-audit`），不是视频工程项目。仓库根即 skill 根。

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 技能入口：触发条件、执行步骤、品味守则、诚实边界 |
| `references/scoring-rubric.md` | 四项 0/2/5/8/10 档锚点、权重、机械锚点、等级与同分裁决 |
| `references/output-format.md` | ≤24 行的固定输出格式与方案表模板 |
| `references/solution-spec.md` | `solutions` 字段规格、处方库、客观验收标准、红线 |
| `scripts/transcript_signals.py` | 逐句转录 → 中文密度与结构信号底稿 |
| `scripts/score.py` | 证据/锚点/方案表校验 → 加权算分 → 生成报告 |
| `examples/` | 一条真实 41.6s 分享片的全套跑通样例 |
| `install.py` | 把技能装进任意主流 agent 的 skills 目录 |
| `agents/openai.yaml` | Codex 桌面端可选展示元数据 |

## 命令

两条脚本都是纯 Python 标准库，无第三方依赖、无网络调用。

```bash
python {skill_dir}/scripts/transcript_signals.py --transcript {run_dir}/transcript.jsonl --jargon {run_dir}/jargon.txt --out {run_dir}/signals.json
python {skill_dir}/scripts/score.py --data {run_dir}/scores.json --signals {run_dir}/signals.json --report {run_dir}/report.md
```

无逐句转录时去掉 `--signals`。`--scores/--evidence` 快速模式不生成方案表。

## 输出约定

- 报告 ≤24 行：四项表 → 唯一最大短板 → 最该改的一处 → 问题→解决方案表 → 边界行。
- 四项分固定为 `opening/hook/cta/human`（0–10 整数），权重 `0.30/0.25/0.25/0.20`。
- `scores.json` 必须带 `solutions`（1–5 条，字段 `priority/dim/issue/evidence/fix/verify`），P0 恰好一条且 `dim` 等于最大短板。
- 证据必须可复核：cue 编号 / 时间码 / 密度 / 帧号 / 台词原话；没有材料就写「抽检未见」。

## 禁止事项

- 不把内容层分数说成播放量或转化预测；不写「看播放量」式验收。
- 不编没看过的帧、没听到的台词、没有的数据。
- 不改四项名称、权重、同分裁决顺序与密度锚点；要改就同步改 `references/` 与测试样例。
- 不在技能目录里生成运行产物（转录、抽帧、报告放调用方的工作目录）。
- 不用第三方包替换标准库实现，不引入对其他 skill 或厂商 API 的依赖。
