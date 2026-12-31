# 饥荒联机版角色 Mod：月影刺客 · 葳丽（Wili）

> 当前版本 **1.2.28**
---

## 角色介绍（中文）

### 背景简介

葳丽 13 岁便加入了一个均为女性的刺客组织，15 岁她第一次杀人。随着葳丽完成了一个又一个的暗杀任务，她在刺客组织中的地位也水涨船高。就在葳丽计划完成这次任务就解甲归田之时，意外发生了——葳丽被组织人员联合设计来到了这个充满未知的世界：永恒领域。

### 基础属性

| 属性 | 数值 |
| --- | --- |
| 生命 | 88 |
| 饥饿 | 132（饥饿速率 0.25 倍） |
| 神志 | 176 |
| 攻击力倍率 | 2.0 倍 |
| 攻击速度 | 1.5 倍（仅葳丽生效；银月弯刀及其觉醒形态徒步普攻采用专属 10 帧连击节拍） |
| 移动速度 | 2.25 倍（支持水上行走） |
| 科技加成 | 科学 3 / 魔法 3 / 远古 4（可在 Mod 设置中开关，默认开启） |
| 开局自带 | 银月弯刀、亮茄锻造台套件、暗影锻造台套件 |

### 角色技能

1. **恩赐解脱**：葳丽擅长抓住敌人的弱点。使用白名单内的暗影／月亮近战武器或银月弯刀攻击时，有几率秒杀敌人（包括 BOSS）；概率可在 Mod 设置中调整（默认 4%，可关闭）。秒杀主目标时，带淡彩的月白轮廓和红黑轮廓会从目标身上短暂剥离。
2. **突袭**：葳丽可以出其不意地攻击敌人。使用白名单内的月亮／暗影近战武器或银月弯刀攻击时，可从回旋镖射程内突袭，停在距目标中心约 1 个游戏单位处。已在该距离内时原地攻击。长距离瞬移会留下冷蓝残影并播放音效。复仇期间，残影会保留瞬移当刻的头焰形态和月相配色。原版武器卸下后恢复原始攻击距离，银月弯刀保留自身射程。
3. **复仇**　受击时有概率获得 13 秒无敌。触发概率沿用世界的模组设置，默认 13%，可按 1% 一档在 0%–100% 之间调整。触发的第一击正常结算。触发瞬间，以葳丽为中心，半径 6 个游戏单位内可受惊的野生生物（包括中立动物）会恐慌 3 秒。玩家、玩家随从、驯养动物和首领不受影响。无敌期间再次受击不会刷新或打断效果，也不会损耗身上防具的耐久。复仇期间免疫熊獾哈欠、昏睡、冰冻、电击、黏住和定身等控制，结束时恢复原有状态。主动攻击、使用帐篷或睡袋以及燃料消耗照常。头焰随月相呈现黑红暗影或带淡彩的白色月光。侧面奔跑时，头焰沿用待机时的直立燃烧动画。
4. **夜行者**：葳丽更爱在黑暗中杀人。采用鼹鼠帽式个人夜视：地表黑夜（含满月）及洞穴中自动启用黑蓝色夜视，地表白天和黄昏不加滤镜；仅影响葳丽自己的画面，不为队友提供照明；生效时保留原版查理免疫，睡眠期间自动暂停以兼容冬季盛宴礼物，死亡使用原生幽灵视野，复活后自动恢复。
5. **成熟**：没有什么事情能让葳丽感到害怕和高兴。夜晚神志下降速度为 0.1 倍，与怪物战斗负光环神志下降速度为 0.1 倍，采花不恢复神志（仍保留玫瑰扎伤）。
6. **冷血者**：葳丽体温变化速率是正常人的两倍，但在酷暑和严寒中受到的伤害有所降低。
7. **孤独**：葳丽在被陷害之后不再相信任何人。给猪人、兔人、石虾喂食物也不会和它们成为朋友。切斯特的眼骨、哈奇的星空、波莉·罗杰的帽子和咸狗帽在拾取时都会被丢回地面，两顶帽子也无法穿戴。地上的诅咒饰品会跳过葳丽寻找其他玩家。主动拾取仍会受到诅咒。
8. **受击保护**：普通受击不会产生硬直，免疫攻击造成的击退、击飞和击倒；伤害仍正常结算。未触发复仇时，电击照常生效。睡眠唤醒与被吞噬或悬挂后的脱身流程保留原机制。
9. **暗影与月亮造物**：拥有专属制作栏，可直接制作暗影／月亮相关材料（绝望石、纯粹恐惧、暗影碎布、月石、月亮碎片、注能月亮碎片、纯粹辉煌、亮茄外壳）、暗影／亮茄锻造台、各类宝石互转及唤月者魔杖。

**触发概率**　秒杀、宝石生成和复仇无敌按玩家、按效果分别累计。每次判定未触发，下一次的触发概率就会提高，触发后该项重新累计。模组设置决定各项的长期平均概率，进度随角色存档保留。

### 专属武器：银月弯刀（蚀隙 · 禁忌的雙生）

在暗杀一名炼金术士的过程中，葳丽发现了这把弯刀；它由灵魂与稀有材料锻造而成，可以在接触鲜血的过程中凝练宝石，并随世界当天八阶段月相展现月影双生形态。

- **攻击力**：44（配合葳丽 2.0 倍攻击倍率为 88）
- **永不磨损**：无耐久消耗，开局自带，仅葳丽可装备
- **凝练宝石**：普通和觉醒弯刀命中可吸血的活物时，都有几率掉落一颗随机宝石（含彩虹宝石）。满血和致命一击也能触发。只判定主目标，攻击非活物不会累计概率。默认 4%，可在 Mod 设置中调整或关闭。
- **月相联动与连击**：刀身、刀背暗焰、挥刀刀光与命中碎光均跟随当天八阶段月相变化；徒步连击每隔 10 帧可接下一刀，反握前刺后接转身横扫。仅觉醒形态的第二刀会对葳丽当前位置半径 1.5 个游戏单位内的其他敌人造成全额伤害
- **专武觉醒升级**：可在葳丽专属制作栏消耗「银月弯刀 + 亮茄剑 + 满级（4 级）暗影槌 + 纯粹辉煌 ×10 + 纯粹恐惧 ×10 + 彩虹宝石 ×10」升级为「银月弯刀·觉醒」，额外获得 `+30` 位面伤害、命中生物回复 `10` 点生命值（不扣理智），以及对暗影阵营和月亮阵营所有生物 `1.1` 倍伤害

> 选人界面若出现崩溃，请关闭游戏设置中的「小贴图 / 纹理细节（Small Textures）」并重启游戏。

---

## Character Overview (English)

**Mod Name**: Moon Shadow Assassin  
**Name**: Wili

Wili came from an all-female assassin alliance and was sent to the Constant after being framed by her own comrades.

- **Stats**: Health `88` | Hunger `132` | Sanity `176` | Damage Multiplier `2.0x` | Attack Speed `1.5x` (Wili only; scimitars use a dedicated 10-frame on-foot combo cadence) | Move Speed `2.25x` (water-walking)
- **Starting Items**: Silver Moon Scimitar, Brightshade Smithy Kit (`lunar_forge_kit`), Shadowcraft Plinth Kit (`shadow_forge_kit`)
- **Abilities**:
  1. Configurable chance to instantly kill enemies (including bosses) when attacking with eligible shadow/lunar melee weapons or her Silver Moon Scimitar. When the strike instantly kills the primary target, pearly white and red-black outlines briefly pull away from its body.
  2. Blink-strike to targets from boomerang range with eligible shadow/lunar melee weapons or her scimitar, stopping about 1 unit from the target's center. Wili stays put if already within that distance. Long blinks leave cold-blue afterimages and play a sound. During Revenge, each afterimage retains the flame shape and moon-phase colors Wili had when she blinked.
  3. **Revenge** grants 13 seconds of invincibility after a hit, with a default chance of 13% (adjustable from 0% to 100% in 1% steps). The triggering hit resolves normally. When Revenge triggers, susceptible wild creatures within 6 units of Wili panic for 3 seconds, including neutral animals. Players, their followers, domesticated animals and bosses are unaffected. Further hits neither damage worn armor nor refresh or cancel the effect. While Revenge is active, Wili resists Bearger’s yawn, forced sleep, freezing, electric stun, pinning and roots. She can still use tents and bed rolls. Depending on the moon phase, black flames streaked with red or pearly white flames envelop Wili’s head. In side view, the flames keep their upright idle animation while Wili runs.
  4. **Personal Night Vision**: Dark-blue night vision activates automatically during surface night (including full moons) and at all times in caves, leaving surface day/dusk untouched. Does not illuminate the world for teammates; pauses while sleeping so Winter's Feast gifts can be delivered; preserves Charlie immunity and native ghost vision.
  5. **Poise**: Ordinary hits do not stagger Wili, and combat knockback/knockdown are prevented. Outside Revenge, damage and electric stun still apply. Waking from sleep and escaping a creature that has swallowed or suspended Wili keep their usual behavior.
  6. **Composure**: Very slow sanity drain (`0.1x` night and negative aura), but picking flowers does not restore sanity.
  7. **Cold-Blooded**: Body temperature changes twice as fast, while overheating and freezing damage is reduced.
  8. **Solitary**: Cannot befriend pigmen, bunnymen, or rock lobsters. Wili drops Chester's Eye Bone, Hutch's Star-Sky, Polly Roger's Hat, and Salty Dog's Hat on pickup and cannot wear either hat. Loose Accursed Trinkets skip Wili when seeking a player. Picking one up deliberately still applies the curse.
  9. **Shadow & Lunar Crafting**: Dedicated crafting tab for shadow/lunar materials, forges, gem conversions, and the Moon Caller's Staff.
- **Trigger chances** — Instant kills, gem drops and Revenge each have a separate counter per player. Each unsuccessful roll raises the chance of triggering that effect on the next roll. A success resets its counter. Progress persists across saves, and the configured rates remain the long-term averages.
- **Exclusive Weapon — Silver Moon Scimitar ("Forbidden Twins")**:
  - Damage `44`, indestructible, Wili-only.
  - Both scimitars can drop a random gem (including an Iridescent Gem) when the primary target qualifies for lifesteal. This works at full health and on killing blows. Other targets do not advance the gem counter. The default chance is `4%` and can be changed or disabled.
  - Blade visuals, dorsal shadow flames, swing slash overlays, and compact contact flecks dynamically reflect all 8 natural lunar phases. On foot, Wili can chain a reverse-grip thrust into a spinning sweep after 10 frames. The awakened sweep also deals a full hit to other enemies within 1.5 units of Wili's position after the blink check.
  - **Awakening Upgrade**: Craft the **Awakened Silver Moon Scimitar** in Wili's tab using Silver Moon Scimitar + Brightshade Sword + Max-Level (Lv. 4) Shadow Maul + 10 Pure Brilliance + 10 Pure Horror + 10 Iridescent Gems for `+30` planar damage, `+10` HP lifesteal on hitting living targets (no sanity loss), and `1.1x` damage against both Shadow-aligned and Lunar-aligned creatures.

> If the game crashes on the character select screen, disable **Small Textures** in settings and restart the game.

---

## 致谢与授权（Credits & Authorization）

这个 Mod 的源作者不是我，原作者为：
- 代码部分 作者：七夜大师（邮箱：`826010478@qq.com`）
- 美工部分 作者：INN（邮箱：`774045241@qq.com`）

我只是在原版的基础上重构了代码将其移植过来并对人物的技能做了一些修改，该操作已获得美工以及代码作者许可。

> This mod is not designed originally by me. I rewrote the code, ported the mod to DST, and modified some abilities to correspond to the character description. This secondary modification has been authorized by both the original code contributor (Nanaya Master, `826010478@qq.com`) and the original character artist (INN, `774045241@qq.com`).

---

## 许可证（License）

[MIT + No Capture 1.1（MITNC-1.1）](LICENSE) 仅适用于 Frankie Zhang（bitingass）在本项目中有权授权的原创贡献。七夜大师的原始代码、INN 的原始美术、Klei 的游戏资源和其他第三方内容仍受各自的授权条款约束。

[MITNC-1.1](LICENSE) covers only the original contributions that Frankie Zhang (bitingass) has the right to license. Nanaya Master's original code, INN's original artwork, Klei game assets and other third-party materials remain subject to their respective terms.

---

## 打包与自动发版说明

每次正式更新只在 Steam 工坊已发布版本上将末位加 1，同一次更新的本地试玩迭代共用这个版本号。

- **本地打包**：在名为 `wili-dev` 的开发仓库根目录运行 `python art/tools/package_release.py`。脚本重建 `mod.manifest`，将游戏运行文件和 `LICENSE` 同步到同级的 `wili` 文件夹，并生成 `art/.work/release/wili.zip`。可整目录复制 `wili` 用于发版。
- **GitHub 自动发版**：更新 `modinfo.lua` 版本号和本文件对应的更新日志后，推送 `v*` 标签（例如 `git tag v1.2.7 && git push origin v1.2.7`），`.github/workflows/release.yml` 会自动调用 `art/tools/build_release_zip.py` 打包包含工坊运行文件和 `LICENSE` 的 `wili-<版本号>.zip`、`SHA256SUMS.txt`，提取对应版本的更新日志并发布 GitHub Release（也支持在 GitHub Actions 页面手动 `workflow_dispatch` 补传附件）。

银月弯刀及其觉醒形态使用专属徒步攻击动画。普通武器和工具采用常规握持，走跑沿用空手步态。持普通武器奔跑时，空着的手臂与持银月弯刀时一样自然摆动。攻击收势直接衔接持物待机。美术构建说明见 [美术说明](art/说明.txt)。

---
