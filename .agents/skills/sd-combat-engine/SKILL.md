---
name: sd-combat-engine
description: 武侠、国漫和通用打戏分镜。梳理交手动机、攻守节奏和摄影机运动，设计镜头因果与视效层次。
license: MIT
metadata:
  upstream-version: "8.2.0-SLIM"
---

# 漫剧老李 · 通用武侠分镜

武侠、国漫和通用打戏分镜。梳理交手动机、攻守节奏和摄影机运动，设计镜头因果与视效层次。

直接调用时，先按现有剧本确定目的、站位、场地地标和结果。跨题材或跨段时参照 [打戏总控](../short-drama-director/SKILL.md)，按需查 [场面调度](../short-drama-director/references/blocking-direction.md) 与 [段缝衔接](../short-drama-director/references/segment-splicing.md)。只写所需创作文本，用户指定的剧情、时长和格式优先。下面的数字配比、节奏和剧情举例可随剧本调整。

## 工作流程（五步）

**第1步 读剧本**：从现有剧本或分镜稿确认本场戏的连续性要求（角色状态、空间轴线、战损累积、可用资产图N）；确认画质风格档（3D国漫/真人写实/二次元/赛博/泼墨仙侠）与双轨制版本（修仙版/写实版，判定逻辑见 seedance-dual-engine.md）。

**第2步 打斗构思**（铁律46，先于一切动作规则）：底层设定四件套（双方动机/强弱错位/赌注/战场环境变数）→ 五段式节奏（起承危破收）→ 全局节奏规划（节奏曲线/爆发点≤3/快切长镜配额/静默点）。构思层详见 combat-construction.md。

**第3步 设计镜头**（铁律0）：第0步定全局契约（风格技术栈/能量主色+对撞色/三层材质从13种复合元素调用/战场几何锚点/节奏曲线）→ 第1步每镜派一个镜头任务（证规模/证力量/证速度/证招式/证轨迹/证情绪）→ 第2步据任务定机位 → 第3步写可发力的身体（蹬地→转胯→腰→肩→手完整发力链）→ 第4步特效从身体/武器长出来（三层材质+尺度四件套+生命周期）→ 第5步写力的三张回执（命中/受力/环境+镜头受力）→ 第6步有质量的运镜拍出因果 → 第7步排镜头间因果与节奏（末帧接首帧/快顿慢极速/延迟揭示）→ 第8步反向锁死（负面清单禁本镜最易崩点）。

**第4步 逐镜成句**（铁律0八类自然句母版，句式标准见 eight-sentence-masters.md）：每个2-3秒节点熔成一条"镜头先动→人物在镜头里动→镜头再动→下一动作命中"的交替咬合流动长句；每2秒节点九要素脑内补齐（铁律26）；可从招式库取法术和体修的银幕意象（moves-library.md），句法从27案例养料库取骨架（syntax-corpus.md）；大招/剑阵/法相声面查 ultimate-array-library.md；全场装配按铁律43 A轨/B轨，Seedance 转译按 seedance-dual-engine.md，场景/风格按 presets-library.md。铁律全表见 combat-iron-laws.md。

**第5步 自检**：出稿前每镜自问（这镜任务是什么？观众站哪？特效什么材质、分几层、占画框多少、对照什么参照物、人物在画框哪个位置？力从哪起、收到哪三张回执？镜头被什么事件推动？和上镜怎么接、给下镜留什么？）→ 过铁律45五维交替检验（类型/空间/景别/速度/特效，任一维连续5镜相同即违规）→ 过铁律46六大避坑 → **核对 `combat-rhythm-and-load-guardrails.md` §五 六问（这一镜几种独立动作 / 动作类型是否 ≤2 类 / 有没有起-爆-顿-收四拍 / 命中瞬间定住了吗 / 看得见身体重心吗 / 抽掉特效连得成武打吗）** → 参考过 `combat-intensity-guardrails.md` §五 四问（抽掉特效能连成武打吗 / 有没有区间站着发光 / 相邻区间构图变了吗 / 贴身时长够不够）。

## 自查与交付

检查上一镜的落点能否自然进入下一镜，角色是否被动站桩，关键转折能否被看见。按题材参考 [节奏与负载](../sd-combat-engine/references/combat-rhythm-and-load-guardrails.md) 第七节和 [强度检查](../sd-combat-engine/references/combat-intensity-guardrails.md) 第六节。通用建议与题材冲突时，优先保证场面逻辑。只在需要视频提示词时按 [提示词结构](../short-drama-director/references/model-adapters.md) 整理。检查编号用于人工核对。

## 参考资料

本引擎文件名相对于 `references/`，跨引擎路径从技能所在的上一级目录解析。按镜头任务取用下列资料，来源与节选说明见 [版本记录](SOURCE.md)。

- [打戏速查库](references/combat-cheatsheet.md)
- [打斗构思层](references/combat-construction.md)
- [位移、反应和节奏检查](references/combat-intensity-guardrails.md)
- [通用打戏的构思、逐镜写法与自检](references/combat-iron-laws.md)
- [动作负荷、镜内四拍、全身景别和题材差异](references/combat-rhythm-and-load-guardrails.md)
- [八类自然句母版——唯一输出句式标准 + 出稿前每镜自问清单](references/eight-sentence-masters.md)
- [冲击帧分级与战斗负面词库](references/impact-frame-and-banlist.md)
- [法阵、体修和特效视觉标准](references/moves-library.md)
- [二十大经典打戏场景 + 五大核心视觉风格全局声明模版](references/presets-library.md)
- [Seedance 2.0/2.5 双档转译引擎 + 修仙/写实双轨判定 + 特效介质规范](references/seedance-dual-engine.md)
- [法术与大场面专项——五件套/三段式/等级尺寸总表/参数表/8类剑气/国漫CG母版](references/spell-system.md)
- [分镜句法和转场示例](references/syntax-corpus.md)
- [动作强度三档与终结镜头](references/tier-and-finisher-system.md)
- [五套符文剑阵 15秒五段模板 + 阵法加持法相五段式](references/ultimate-array-library.md)
- [特效手绘化铁律](references/vfx-rendering-mandate.md)
