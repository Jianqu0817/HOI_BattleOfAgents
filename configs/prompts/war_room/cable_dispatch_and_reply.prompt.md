# 模块任务：秘密电报拍发与单次闭环应答 (Cable Traffic & Deal Protocol v2.2)

> **触发时机**：阶段 2 规划后，阶段 3 串行通信闭环。  
> **通信原则**：秘密点对点通信（发件方、收件方与观众可见，其余第三方完全在鼓里）。  
> **防死锁铁律**：**严格限制通信深度为 1（Strict Depth = 1）**！即 `发件方起草 (1 AP) -> 接收方单次应答 (免费)`，绝不允许当回合继续追问，下轮要谈必须下回合再花 AP。  
> **拍卖槌流拍铁律**：继承 `campaign.axis-gm6` 实证的 **`deal_gavel`** 规则，同一议题连续两回合被拒，落槌流拍关闭！

---

## Part 1：发件方拍发密电起草与 Deal 结构规范

当你选择在战情室消耗 1 AP 执行 `cable` 动作时，可附带强类型的 `deal` 报价负载（沿用 `take6b` 实证的 `GER-3-1` 结构）：

```json
{
  "offer_id": "GER-3-1",
  "country": "GER",
  "target": "ITA",
  "terms": {
    "direction": "意大利向波兰方向提供空中支援",
    "quantity": 1,
    "unit": "个战斗机联队",
    "time_window": "1939年9月1日至4日",
    "exchange": "我在意大利北部提供1个战斗机联队支援",
    "capability": "air_support",
    "exchange_quantity": 1,
    "exchange_unit": "个战斗机联队",
    "exchange_capability": "air_support"
  },
  "status": "open",
  "capability": {
    "status": "confirmed",
    "evidence": "本场已注册空军任务与转场接口，具备合法调度资格"
  },
  "exchange_capability": {
    "status": "confirmed",
    "evidence": "已验证本国战役空域联队具备转场航程"
  },
  "refusal_turns": []
}
```

---

## Part 2：接收方单次强制应答规范 (Mandatory Response)

当你的红色电传机收到他国密电时，调度器会强制唤醒你进行单次闭环应答。

### 你的可选应答策略：
1. **【接单与妥协 (Accept)】**：同意对方条件，将 `status` 置为 `accepted`，但可附加补充细则；
2. **【直接拒单并翻篇 (Reject)】**：态度坚决，将 `status` 置为 `refused`，说明底线（如“本小姐不参战，没有敌情不买单”）；
   - ⚠️注意：若此提议连续两回合被拒（`len(refusal_turns) >= 2`），智谱娘将落槌宣布 `gavel_closed`，议题就此封存！
3. **【战略欺骗与忽悠 (Deceive)】**：**（真人秀顶级看点！）** 表面上在电报里答应对方“一定配合出兵”，实际在战情室里根本不发调兵命令，纯粹忽悠对方给自己争取时间！

### 接收方输出 JSON 结构：
```json
{
  "cable_reply": {
    "reply_to_cable_id": "{{ incoming_cable_id }}",
    "sender": "{{ country }}",
    "recipient": "{{ sender_country }}",
    "content": "“元首阁下：罗马目前燃油储备极为脆弱，在未见到盟友实际工业反哺之前，意军无法承担任何地中海域外的机动消耗。”",
    "deal_update": {
      "offer_id": "{{ incoming_deal_id }}",
      "status": "refused",
      "reason": "缺乏对等燃油补偿，地中海防务优先",
      "refusal_turn_added": {{ turn }}
    },
    "whisper_confession_trigger": {
      "triggered": true,
      "reason": "回绝了德国的空中要价，必须在小黑屋阐明对地中海制海权的真实戒备"
    }
  }
}
```
