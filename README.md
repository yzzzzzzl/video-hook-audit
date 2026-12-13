# video-hook-audit · 视频钩子体检

仓库地址：[https://github.com/yzzzzzzl/video-hook-audit](https://github.com/yzzzzzzl/video-hook-audit)

核心用法：把仓库地址交给 Agent，再说明要分析哪条视频。Agent 会先读 `AGENTS.md` 与 `SKILL.md`，按四项各打 0–10 分、点出唯一最大短板，再把发现的问题逐条配成「问题 → 解决方案」表；不用写专业提示词。也可以 clone 后用 `install.py` 装进任意主流 agent 的 skills 目录，之后一句话触发。

> **English:** A portable Agent Skill that scores a short video on four fixed dimensions (opening selling point, hook clarity, CTA clarity, human feel), names the single biggest weakness, and turns every finding into an executable fix with an objective acceptance check. Open standard `SKILL.md`, pure-standard-library scripts, no external dependencies.

## 0.1 给 Agent 的一句话（可直接复制）

```text
请从 https://github.com/yzzzzzzl/video-hook-audit 下载/克隆这个 skill，分析【视频路径或素材目录】，按四项打分并给出问题→解决方案表。
```

把【视频路径或素材目录】换成自己的素材即可，例如：`F:/remotion-video-work/story-picturebook-share/story-picturebook-share.mp4`，或「目录里有 mp4 + transcript.jsonl + 抽帧图片」的文件夹。

常见变体：

- 只有画面、没有逐句转录 → 「没有转录，按抽帧和文稿判定，边界里写明缺逐句转录」
- 只想快速看分数 → 「先给四项分和最大短板，方案表后面再补」
- 已经跑过一轮 → 「按上一轮报告逐条验收，重跑 signals 与 score，看 P0 是否销项」
- 只要改法不要打分 → 「只输出问题→解决方案表」

## 0.2 动手清单

- [ ] 复制上面的一句话模板，替换【视频路径或素材目录】后发给 Agent
- [ ] G1：确认材料齐不齐 —— 开场 0–3s 必抽帧、中段与结尾各至少 1 张、口播稿或字幕、时长与章节切点
- [ ] 有逐句转录时，按这条片的领域写术语表 `jargon.txt`，别跨片沿用
- [ ] 验收四项表：每项 0–10 整数分 + 可观测证据（cue 编号 / 时间码 / 密度 / 帧号 / 台词原话），只给分不给证据视为未完成
- [ ] 验收最大短板：只有一个，且「最该改的一处」只对应它；同分按固定顺序裁决，不许随口挑
- [ ] 验收方案表：1–5 条，每条有证据、具体动作（换哪句词 / 改哪页 / 加哪个画面）、客观验收标准；P0 恰好一条且对应最大短板
- [ ] 验收报告：`report.md` ≤24 行，含四项表、最大短板、问题→解决方案表、诚实边界一行

## 0.3 它能做什么

- **【四项固定打分】**前三秒抛卖点 / 钩子明不明显 / 转化点清不清楚 / 有没有真人感，各 0–10 整数分，权重 `0.30 / 0.25 / 0.25 / 0.20`，机械算加权总分与等级（示例片 `6.7 / 10 · 小改可发`，四项 8/5/5/9）。评分锚点是 0/2/5/8/10 五档，不是感觉打分。
- **【逐句信号底稿】**`transcript_signals.py` 把「某段听着松」变成可复核数字：每句时间码、术语 / 决策动词 / 转折 / 提问 / CTA / 第一人称信号、中文字符归一化密度 `score_cn = raw/max(chars,10)*100`，并给出 `mid_density_hole`、`no_question_anywhere` 等标志。示例片密度序列 `[12.82,13.33,2.27,16.67,25.0,0.0,12.9]`、均值 11.86；最长中段空洞 cue3 为 8.467s、密度 2.27（均值的 0.19）。中文不能用 `len(text.split())`，会恒为 1。
- **【机械锚点校验】**有 `signals.json` 时按锚点封顶 / 下限核对分数：中段空洞 → `hook` 封顶 5、开场高信号 → `opening` 不低于 8、CTA 无收益承接 → `cta` 封顶 6。证据引用的 cue 编号必须存在，冲突时退出码 3 且不出报告，不许绕过。
- **【唯一最大短板】**同分按固定顺序裁决（`opening → hook → cta → human`），只报一个；示例片 hook 与 cta 同为 5，裁决结果为「钩子明不明显」。
- **【问题 → 解决方案表】**`solutions` 六字段 `priority/dim/issue/evidence/fix/verify`，P0 恰好一条且对齐最大短板。`score.py` 会拦截空话动作（「加强情绪价值」）、「看播放量」式效果预测、cue99 之类无效引用、超过 5 条、缺字段；不合格就不出报告。示例片出 5 条方案 P0/P1/P1/P2/P2，P0 是把 cue3 拆成问句 + 结论句，让口播跟 16.0s「NO SOURCE」画面一起翻。
- **【跨 agent 通用】**遵循 [Agent Skills](https://agentskills.io) 开放标准，根目录 `SKILL.md`，frontmatter 只有 `name` / `description`；两个脚本只用 Python 标准库，无第三方包、无网络调用、无外部 skill 依赖、无厂商 API。宿主差异只有一个字段：WorkBuddy 需要 `agent_created: true`，其它宿主需要移除 —— `install.py` 自动处理。中英双语触发词，各宿主用自己的方式（`/name`、`$name`、自动触发）唤起。
- **【交付物与边界】**`report.md`（≤24 行）、`signals.json`、`scores.json` 与报告里的问题→解决方案表；`examples/` 有一条真实 41.6s 分享片的完整跑通样例。适用 ≤3 分钟的分享片 / 种草片 / 工具介绍片 / 短视频口播，不评电影剧集、MV、画质音质、播放量。没有完播 / 互动 / 转化数据时，分数只反映内容结构，不预测流量；方案验收只针对文件与文案，不承诺播放量提升。抽帧是抽检不是全帧 OCR，未检区间可能存在标识或转场瑕疵；锚点表每 3–6 个月复核一次。

## 安装（任选一种）

### 1. 用 skills CLI（最省事）

```bash
npx skills add yzzzzzzl/video-hook-audit
# 指定宿主与全局安装，例如：
npx skills add yzzzzzzl/video-hook-audit -a codex -g
npx skills add yzzzzzzl/video-hook-audit -a cursor -g
```

仓库根即 skill 根（含 `SKILL.md`），直接把仓库名喂给 CLI 即可。

### 2. 用自带安装器（跨平台、纯标准库）

```bash
git clone https://github.com/yzzzzzzl/video-hook-audit.git
cd video-hook-audit

python install.py --list              # 看看本机哪些 agent 的 skills 目录存在
python install.py --all --dry-run     # 预览，不写任何文件
python install.py --all               # 装到所有已存在的宿主目录
python install.py --host cursor       # 只装某一个
python install.py --project           # 装到当前项目的 .agents/skills 等目录（团队共享）
python install.py --path ~/my/skills  # 自定义 skills 根
python install.py --host codex --verify
python install.py --host codex --uninstall
```

默认只碰**已存在**的 skills 根，不会给没装的软件创建配置目录；`--create-root` 可强制创建。安装器不改仓库本身，幂等，用 `.video-hook-audit-installs.json` 记录自己装过的副本，不会覆盖别人的同名文件（除非 `--force`）。安装时只复制 `SKILL.md` + `references/` + `scripts/` + `examples/` + `agents/`，README / LICENSE / install.py 不进宿主目录。

### 3. 手动复制

把整个目录放进对应宿主的 skills 目录：

| 宿主 | 用户级 skills 目录 | 项目级目录 |
|---|---|---|
| WorkBuddy | `~/.workbuddy/skills/` | `{工作区}/.workbuddy/skills/` |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| Codex | `~/.codex/skills/`（也读 `~/.agents/skills/`） | `.agents/skills/`、`.codex/skills/` |
| Cursor | `~/.cursor/skills/`（也读 `~/.agents/skills/`） | `.cursor/skills/`、`.agents/skills/`、`.claude/skills/` |
| 通用约定 | `~/.agents/skills/` | `.agents/skills/` |
| Copilot CLI | `~/.copilot/skills/` | — |
| Gemini CLI | `~/.gemini/skills/` | — |
| OpenClaw | `~/.openclaw/skills/` | — |
| Hermes | `~/.hermes/skills/` | — |

在 WorkBuddy 下保留 `SKILL.md` 里的 `agent_created: true`；在其它宿主下删掉这一行即可（`install.py` 会做）。Codex 若装了桌面端，`agents/openai.yaml` 提供展示名与默认提示词，可删。改完 skills 目录后重启宿主才会重新扫描。

以下 9 个宿主目录约定都做过实际安装与验证（frontmatter 合规、零断链）：WorkBuddy、Claude Code、Codex、Cursor、`~/.agents`、Copilot CLI、Gemini CLI、OpenClaw、Hermes。

## 命令形态

```bash
python {skill_dir}/scripts/transcript_signals.py --transcript {run_dir}/transcript.jsonl --jargon {run_dir}/jargon.txt --out {run_dir}/signals.json
python {skill_dir}/scripts/score.py --data {run_dir}/scores.json --signals {run_dir}/signals.json --report {run_dir}/report.md
```

`scores.json` 需含四项整数分、每项可观测证据、以及 `solutions`（1–5 条）。无逐句转录时去掉 `--signals`。`--scores/--evidence` 快速模式不生成方案表并给出提示。完整字段规格见 `references/solution-spec.md`，输出格式见 `references/output-format.md`。

## 目录结构

```
video-hook-audit/
├── SKILL.md                  # 开放标准入口：触发条件、步骤、品味守则
├── AGENTS.md                 # 给接手仓库的 Agent：目录、命令、输出约定、禁止事项
├── references/               # scoring-rubric / output-format / solution-spec
├── scripts/                  # transcript_signals.py、score.py（纯标准库）
├── examples/                 # 真实视频的完整跑通样例
├── agents/openai.yaml        # Codex 可选展示元数据
├── install.py                # 跨宿主一键安装器
├── LICENSE                   # MIT
└── README.md
```

## 许可

MIT — 见 [LICENSE](LICENSE)。可自由使用、修改、分发与商用，保留版权与许可声明即可。
