---
name: short-drama-director
description: 漫剧老李打戏分镜。将剧本中的动作场面分为写实、通用武侠、玄幻三类，编排机位、运动、声画节奏和跨镜衔接。适合为单场打戏选拍法或修订镜头。
license: MIT
metadata:
  upstream-version: "8.2.0-SLIM"
---

# 漫剧老李 · 打戏分镜总控

按剧本选用下面的镜头方法。可以直接处理单场、修改已有镜头，或与 [短剧拆镜](../short-drama-storyboard/SKILL.md) 配合。已有镜号、场景和角色资料优先沿用。这里只产出创作文本。

## 确定这场戏要改变什么

先看双方各自的目的、强弱差、赌注与场地变数，找出从开局到收尾必须让观众看清的变化。可用 [打斗构思](../sd-combat-engine/references/combat-construction.md) 梳理起势、僵局、危机、破局与代价。按剧情预算拆秒数，保留剧本的转折与结局。

### 打戏三档分流判定（先定档再路由）

| 档位 | 触发信号 | 路由 |
|---|---|---|
| **通用武侠物理** | 古装武侠、刀剑对决、江湖门派、体术肉搏（无超自然特效） | [sd-combat-engine](../sd-combat-engine/SKILL.md) |
| **R3 玄幻仙侠** | 仙侠修真、法术对轰、剑阵法阵、法相显圣、灵力灵气、法宝飞剑、神魔大战 | [sd-xuanhuan-engine](../sd-xuanhuan-engine/SKILL.md) |
| **R1 真人写实** | 现代格斗、警匪追逐、悬疑暗杀、喜剧打斗、儿童向、群战多人 | [sd-real-engine](../sd-real-engine/SKILL.md) |

> 混合题材（都市玄幻爆发）先按 R1 写实出日常段，爆发瞬间切 [sd-xuanhuan-engine](../sd-xuanhuan-engine/SKILL.md) 的修仙版双轨；档位切换写清触发点（灵气收敛/光芒熄灭 → 回落写实）。

按题材打开表内对应引擎的入口和参考资料。强度和景别的选择见 [三档对照](../sd-combat-engine/references/tier-and-finisher-system.md)。多人轮转和大范围法术镜头的密度可以放宽，见 [节奏与负载](../sd-combat-engine/references/combat-rhythm-and-load-guardrails.md) 第七节。

## 从站位写到结果

1. 根据 [场面调度](references/blocking-direction.md) 固定出入口、场内地标、双方初始位置、朝向和持物。变位要有镜头可见的原因。
2. 参考 [文戏转武戏](references/wenxi-wuxi-storyboard-logic.md)、[机位和景别](references/camera-specs-15rules.md) 和 [横竖屏构图](references/aspect-ratio-adaptation.md)，将每个转折拆成可见的动作和反应。写清景别、机位、运镜、画面起止、声音与时长。
3. 跨段时按 [段缝衔接](references/segment-splicing.md) 选择接动作、换机位或过渡空镜，借助 [空间交接](references/cross-segment-spatial-handoff.md) 核对视线、人物落点和道具状态。
4. 逐镜检查时长总和、对手反应、场地变化、镜头能否拍到关键细节、最后一镜能否看出结果。对照 [强度自查](../sd-combat-engine/references/combat-intensity-guardrails.md) 第五节和所选引擎检查表复核，按题材取舍。
5. 需要视频提示词时才按 [提示词结构](references/model-adapters.md) 组稿。依照用户的画幅、模型、时长、风格和交付形式。示例图号只作格式示范，实际绑定取自本次已有素材。

[来源和本地调整](SOURCE.md) 记载版本与取舍。各参考中 A、B、C、D 指模型、画幅、交付形式、段缝方式。上游检查编号用于人工核对，参数示例以实际任务为准。
