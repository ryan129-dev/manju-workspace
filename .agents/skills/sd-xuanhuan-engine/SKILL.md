---
name: sd-xuanhuan-engine
description: 玄幻仙侠打戏分镜。设计仙侠斗法、神魔大战、法阵及巨型异象的攻守变化、特效层次、空间尺度和结尾。
license: MIT
metadata:
  upstream-version: "8.2.0-SLIM"
---

# 漫剧老李 · 玄幻仙侠分镜

玄幻仙侠打戏分镜。设计仙侠斗法、神魔大战、法阵及巨型异象的攻守变化、特效层次、空间尺度和结尾。

直接调用时，先按现有剧本确定目的、站位、场地地标和结果。跨题材或跨段时参照 [打戏总控](../short-drama-director/SKILL.md)，按需查 [场面调度](../short-drama-director/references/blocking-direction.md) 与 [段缝衔接](../short-drama-director/references/segment-splicing.md)。只写所需创作文本，用户指定的剧情、时长和格式优先。下面的数字配比、节奏和剧情举例可随剧本调整。

## 工作流程（五步）

**第1步 确定风格**：沿用本次模型、画幅与交付要求；确认本场为 R3 玄幻档；确认风格画质档（3D 国漫 / 泼墨仙侠 / 二次元 / 赛博修真）。

**第2步 颗粒度切分**（`core-combat-laws.md` ★）：坚持 2~3 秒整秒细切（最多 4 秒）；每个区间只允许"1 个机位景别 + 1 个核心攻防动作（瞬态）+ 1 个即时受力反馈"；瞬发瞬收动词，禁长时状态动词（双手横架/持续对撞定格）。

**第3步 双向攻防设计**（`core-combat-laws.md` ★）：若剧本允许，可用三轮攻守轮换。示例为第 1 轮对手强势压制主角挂彩 → 第 2 轮贴身搏杀模式 K 力量互换双方同时受创 → 第 3 轮对手大招逼入险境、主角绝境反杀。严禁假攻击，对手每一击必须产生真实受力回执。

**第4步 特效与尺度**（`xuanhuan-elements-vfx.md` + `grand-scale-domains.md` ★）：13 种三层复合元素定材质 → 三混合配比 → 尺度四件套（画框分数+宏观量级+参照物+人物占比）+ 画面几何九要素；万剑归宗走三维鱼群，多层法阵，巨兽与法天象地按比例尺铁律。

**第5步 收束与自检**：终结收束四协议 A/B/C/D 四选一（禁止模糊收尾、禁止两人贴脸架刀对推）→ **核对 `sd-combat-engine/references/combat-rhythm-and-load-guardrails.md` §五 六问（这一镜几种独立动作 ≤2 / 动作技术是否 ≤2 类 / 有没有起-爆-顿-收四拍 / 命中瞬间定住了吗 / 看得见身体重心吗 / 抽掉特效能连成武打吗）** → **核对激烈度护栏 §二 六条 + §五 四问（抽掉特效能连成武打吗 / 有没有区间站着发光 / 相邻区间构图变了吗 / 贴身时长够不够）**。

## 自查与交付

检查上一镜的落点能否自然进入下一镜，角色是否被动站桩，关键转折能否被看见。按题材参考 [节奏与负载](../sd-combat-engine/references/combat-rhythm-and-load-guardrails.md) 第七节和 [强度检查](../sd-combat-engine/references/combat-intensity-guardrails.md) 第六节。通用建议与题材冲突时，优先保证场面逻辑。只在需要视频提示词时按 [提示词结构](../short-drama-director/references/model-adapters.md) 整理。检查编号用于人工核对。

## 参考资料

本引擎文件名相对于 `references/`，跨引擎路径从技能所在的上一级目录解析。按镜头任务取用下列资料，来源与节选说明见 [版本记录](SOURCE.md)。

- [轻功与修仙意象](references/arsenal-moves-library.md)
- [仙侠特效、法阵尺度、冲击帧及双轨过渡](references/arsenal-parameter-library.md)
- [镜头规格五要素、空间感两大铁律、15 种实战运镜、模式 A~K 全解](references/camera-specs-15modes.md)
- [角色与场景预设](references/character-scene-presets.md)
- [近景机枪对招体系、招式序列化、防守三态、微表情微反馈、空气动力学](references/close-quarters-engine.md)
- [场面节奏、双向力量互换与四种收束](references/core-combat-laws.md)
- [史诗战场协议](references/epic-battlefield-protocols.md)
- [尺度四件套、画面几何九要素、万剑归宗三维鱼群、多层法阵、巨兽与法天象地](references/grand-scale-domains.md)
- [13 种三层复合元素标准库、三混合配比、能量四态、角色劲气性格、冷暖对抗](references/xuanhuan-elements-vfx.md)
- [手绘特效分层](../sd-combat-engine/references/vfx-rendering-mandate.md)
