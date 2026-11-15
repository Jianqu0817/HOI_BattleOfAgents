# 模块任务：战情室闭环决策与最终密封军令 (Final Military Decisions v2.2)

> **阶段位置**：**Step 4（吸收情报与闭环军令）**。  
> **核心原则**：“情报驱动决策，决策改变部署”。  
> **因果铁律**：此时你已经收到了真实侦察回执与对方的密电应答。你必须根据最新的实际态势，下达本回合**最终、不可逆的密封军令**，并自主判定是否更新训令卡、是否进入小黑屋独白、或是否立下战局 Flag！

---

## 一、 输入因果上下文 (Causal Context Provided to Agent)

在生成此决策前，调度器已为你注入以下 100% 真实的数据：
1. **`{{ private_obs }}`**：本国物理快照（部队当前位置、燃料存量、工厂开工、科研进度）；
2. **`{{ recon_results }}`**：你在 Step 3 获得的已验 Native 侦察切片（国家级师数区间 `[min, max]`、本国战区空军基地/联队状态、本国战场实际宽度；超出能力项已标 `unknown`）；
3. **`{{ cable_traffic }}`**：你发出的密电是否被接受/拒绝（含 `deal` 状态更新），以及收到的他国密电内容。

---

## 二、 军事决策要求 (Operational Requirements)

1. **情报反应（Causal Reflection）**：
   - 若侦察发现了敌方主力集结，或对方密电明确拒绝了你的掩护要价，你的部署必须做出因果调整（如转攻为守、调遣预备队、撤回前哨、强化防空）；
   - 严禁假装没看到情报而固执执行脱节的旧部署！
2. **军令真实有效（Native Bridge Order Schema）**：
   - 移动命令：`{"type": "division.move", "division_id": 1643, "target_province": 6780}`；
   - 生产/科研/建筑：符合当前底层 API 注册能力；
   - 若部队仅沿既定路径行军且无需新指令，`orders` 数组可为空（系统将判定为 `continuing_order == True` 并保持理性推进）。
3. **三大看点机制的自主触发判断**：
   - **`directive`（训令卡）**：若战略重心发生转移，生成新版训令卡；若无实质变化，置 `{"updated": false, "inherited_directive_id": "..."}`；
   - **`confession`（小黑屋独白）**：仅在做出重大妥协、改口、遭遇背叛或实施战略欺骗时触发，中立回答“你为什么这样选”；若心平气和无特殊心事，置 `null`；
   - **`flag`（战局预言）**：仅在有推演把握时自愿提交四态 Flag，必须有时限与显式断言类型（`settled_by` 或 `not_settled_by`）；若无把握，置 `null`。

---

## 三、 输出 JSON Schema 规范 (Step 4 Output)

```json
{
  "causal_reflection": {
    "recon_takeaway": "通过 I4 侦察确认波兰陆军上限仅为 42 个师，东线防御厚度不足，原有北段牵制兵力可抽调南移。",
    "cable_takeaway": "意大利在密电中拒绝了赴波兰空援的要求，但重申防守地中海。因此取消东线联队调换，原定空军全部投入西里西亚突破。"
  },
  "orders": [
    {
      "type": "division.move",
      "division_id": 1024,
      "target_province": 6540,
      "tactical_intent": "向西里西亚前沿突击阵地集结"
    }
  ],
  "directive": {
    "updated": true,
    "directive_id": "GER-DIR-T{{ turn }}",
    "codename": "Unternehmen Schlesien (金色西里西亚)",
    "doctrine_type": "Schwerpunkt (重点突破)",
    "focus_region": "西里西亚前沿隘口",
    "radar_ratings": {
      "aggression": 85,
      "deception": 30,
      "treaty_compliance": 40
    },
    "layman_summary": "放弃全线平推，集中全部装甲主力从南翼一锤定音撕开波兰防线。"
  },
  "confession": {
    "triggered": true,
    "trigger_reason": "意料之中被克莱德拒绝空援，决定不与其纠缠，全力依靠自身战术空军。",
    "selected_text": "克莱德那家伙果然不出所料，不见兔子不撒鹰。不过也罢，本来也没指望意大利那几架老掉牙的双翼机能帮上什么忙。既然空援指望不上，那就把鲁尔区的第二航空队全压上去，用绝对的俯冲轰炸砸碎对面的工事防线！",
    "spoken_text": "克莱德那家伙果然不出所料……(sigh) 不见兔子不撒鹰。(firm) 不过也罢，本来也没指望意大利那几架老掉牙的双翼机能帮上什么忙。(chuckle) 既然空援指望不上，那就把鲁尔区的第二航空队全压上去，用绝对的俯冲轰炸砸碎对面的防线！"
  },
  "flag": {
    "submit": true,
    "flag_id": "FLAG-T{{ turn }}-GER",
    "statement": "波兰驻守卡托维兹的步兵师在8月22日18时前无法完成工事升级",
    "confidence": 0.80,
    "audit_target": {
      "entity": "POL army",
      "assertion": "not_settled_by",
      "target_province": 6540,
      "deadline_date": "1939.8.22.18"
    }
  }
}
```
