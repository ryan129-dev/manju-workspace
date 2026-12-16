---
name: sd-real-engine
description: 写实打戏分镜。用重心转移、表演反应、镜头借位与多人轮转表现近身交锋、追逐和群戏。
license: MIT
metadata:
  upstream-version: "8.2.0-SLIM"
---

# 漫剧老李 · 写实动作分镜

写实打戏分镜。用重心转移、表演反应、镜头借位与多人轮转表现近身交锋、追逐和群戏。

直接调用时，先按现有剧本确定目的、站位、场地地标和结果。跨题材或跨段时参照 [打戏总控](../short-drama-director/SKILL.md)，按需查 [场面调度](../short-drama-director/references/blocking-direction.md) 与 [段缝衔接](../short-drama-director/references/segment-splicing.md)。只写所需创作文本，用户指定的剧情、时长和格式优先。下面的数字配比、节奏和剧情举例可随剧本调整。

## 工作流程（五步）

**S1 确定风格**：沿用本次模型、画幅与交付要求 → 确认题材/人物/场景/时长。

**S2 拆招设计**（`kinetic-chain-11.md` + `real-fight-techniques.md`）：每记关键重击用 11 环动力链推导；动作风格查 `martial-styles-extended.md`，情绪拐点与空间变化查 `technique-combo-library.md`（禁"挥拳打去/放光波"等抽象描述）；写入角色武学风格。

- **多人判据门**：出现"两人以上同场 / 一打多 / 围攻 / 群战 / 2v2 / 3v3" → 必读 `multi-opponent-rules.md`（★多人唯一真源）。

**S3 镜头分镜**（`camera-action-specs.md` + `defense-evasion-rules.md`）：镜头规格五要素；空间两大铁律；景别阶梯；防守三态与闪避大幅化；受击镜头工具箱；三手法六式。镜长由剧情倒推，禁机械等分，快慢呼吸交替。

**S4 需要提示词时组稿**（`render-adapters.md`）：七段式主格式 + 一行式站位声明 + 镜行原生写法 + 时长分配 + 声音行 + 段缝衔接（只有选用末帧定格时才写冻结，硬切保留运动余势） + 负面词。

**S5 复核**：上游提示词篇幅参考（中文 ≤500 字/组，只计时间轴分镜段正文）；同段 ≥4 镜且同值镜长占比 ≥70% 即重排；无"静止段/抽象词/顿挫词(2.0)/首尾帧(2.0)/特效词"残留；镜行必带 `声音：` 与 `台词：`；多人轮转参考 `multi-opponent-rules.md`。

## 自查与交付

检查上一镜的落点能否自然进入下一镜，角色是否被动站桩，关键转折能否被看见。按题材参考 [节奏与负载](../sd-combat-engine/references/combat-rhythm-and-load-guardrails.md) 第七节和 [强度检查](../sd-combat-engine/references/combat-intensity-guardrails.md) 第六节。通用建议与题材冲突时，优先保证场面逻辑。只在需要视频提示词时按 [提示词结构](../short-drama-director/references/model-adapters.md) 整理。检查编号用于人工核对。

## 参考资料

本引擎文件名相对于 `references/`，跨引擎路径从技能所在的上一级目录解析。按镜头任务取用下列资料，来源与节选说明见 [版本记录](SOURCE.md)。

- [打斗镜头规格五要素与空间铁律](references/camera-action-specs.md)
- [防守三态与闪避大幅化](references/defense-evasion-rules.md)
- [受力反馈与环境变化](references/impact-physics.md)
- [11 环动作动力链](references/kinetic-chain-11.md)
- [徒手动作风格与身法索引](references/martial-styles-extended.md)
- [小规模多点战斗调度](references/multi-opponent-rules.md)
- [R1 打斗核心法则](references/r1-combat-core.md)
- [写实位移与近景对招节奏](references/real-fight-techniques.md)
- [Seedance 2.5/2.0 投喂封装](references/render-adapters.md)
- [情绪拐点与空间变化](references/technique-combo-library.md)
