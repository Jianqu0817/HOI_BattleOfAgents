# IRON 战情室与自主外交全生命周期提示词套件 (War Room Prompt Suite v2.2)

> **版本**：v2.2 (Complete Full-Lifecycle & Post-Production Edition)  
> **存放路径**：`configs/prompts/war_room/`  
> **编写标准**：严格依循“态度可以演，事实不能编，对局不作弊，通信与军令有凭据”  
> **音频标准**：完全兼容 MiniMax `speech-2.8-turbo`（字幕 `selected_text` 纯净，音频 `spoken_text` 富含情感副语言标签）

---

## 一、 提示词资产全景索引表 (14 份模块化资产)

本套件涵盖从**战情室规划、外交博弈、最终因果决策、原生时钟推进、智谱娘全知拆台主持**到**后期分镜提炼与观众弹幕互动**的全部提示词与文案：

### 1. 战情室因果推演核心线 (War Room Lifecycle)

| 提示词文件名 | 对应生命周期 | 职责说明与核心产出 |
| :--- | :--- | :--- |
| **`war_room_assessment.system.md`** | **Step 2: 外交与侦察规划** | 注入 3 AP。规划已验切片侦察（I4师数区间/空域/参战宽度，其余标 `unknown`）、密电（含deal负载）、公报或静默。持久化分配的不可变 `request_id`。 |
| **`broadcast_dispatch.prompt.md`** | **Step 2: 2 AP 全欧公报** | 起草面向全欧洲的正式外交声明、最后通牒或谴责通电。注入全场所有国家的公共世界情报流。 |
| **`cable_dispatch_and_reply.prompt.md`** | **Step 3: 密电闭环应答** | 点对点加密通信起草与单次强制应答（Depth=1）。支持 `deal` 结构化报价（`GER-3-1`）与 `deal_gavel` 两轮拒单流拍锁定。 |
| **`final_military_decision.prompt.md`** | **Step 4: 最终因果军令** | **因果闭环核心**！吸收真实的物理快照、侦察回执与密电回复后，做出不可更改的最终密封军令（`sealed_orders`），并自主判断是否更新训令卡、进入小黑屋或立Flag。 |

### 2. 三大核心综艺机制资产 (Show Spectacle Mechanics)

| 提示词文件名 | 对应生命周期 | 职责说明与核心产出 |
| :--- | :--- | :--- |
| **`confession_room.prompt.md`** | **Step 4: 触发式独白采访** | **非强制**。仅在重大抉择、改口、欺骗或遭拒时触发，中立提问“你为什么这样选”，剖析深层战略顾虑。 |
| **`war_directive.prompt.md`** | **Step 4: 总参作战训令卡** | **非强制**。仅在作战方针实质变化时更新；若部队沿既定路径行军则继承上一版，生成三维雷达图与小白大白话概括。 |
| **`flag_prediction.prompt.md`** | **Step 4 & 6: 四态Flag审计** | **自愿提交**。四态核销（`pending` / `verified` / `debunked` / `inconclusive`），显式声明负向命题，严禁主观推断与以偏概全。 |

### 3. 智谱娘主持、原生事件与拆台引擎 (GM Hosting & Truth Engine)

| 提示词文件名 | 对应生命周期 | 职责说明与核心产出 |
| :--- | :--- | :--- |
| **`host_turn_intro_outro.prompt.md`** | **Step 1 & Step 6: 阶段报幕** | 智谱娘回合开幕（交代日期与大战倒计时）、拍卖槌落槌词（宣布议题流拍翻篇）、理性静默解说与推进转场。 |
| **`host_wiretap_and_roast.system.md`** | **Step 6: 真实解说拆台** | 智谱娘全知情报官脱口秀。100% 建立在 Native 真实回执与落盘密电基础上，测谎打脸、调侃 P 社引擎互斥、严禁捏造假新闻。 |
| **`game_event_bulletin.prompt.md`** | **实时触发: 真实事件公报** | 将 HOI4 原生弹窗事件（挪威新闻、苏德条约、内阁更迭）标准化转换为战情快报，作为公共事实注入全场。 |

### 4. 角色台风与视听制作辅助 (Post-Production & Variety Assets)

| 提示词文件名 | 适用环节 | 职责说明与核心产出 |
| :--- | :--- | :--- |
| **`character_tones.reference.md`** | 全流程参考 | 六大角色（阿黛尔/克莱德/白龙酱/维多利亚/喀秋莎/智谱娘）人设台风、口癖与 MiniMax 官方发音标签映射表。 |
| **`video_director_storyboard.prompt.md`** | 后期分镜制作 | 指导后期导播 Agent 读取回合落盘 JSON，自动提炼组装为 42 镜头影视级分镜表（画中画打脸、Flag定格、小白透光卡）。 |
| **`viewer_trivia_dictionary.prompt.md`** | 包装与观众互动 | 白龙酱《战役词汇大辞典》（萌系白话解构战斗宽度、燃油禁运等概念）与 B 站真实感仿真弹幕预埋库。 |

---

## 二、 完整因果执行图与 WAL 落盘时序

```
[回合启动 Turn Start]
  │
  ├── Step 1：只读冻结观察 (Read-Only Inspection)
  │    ├── runner.inspect_country_view(tag) (严格只读，不修改会话级 ai_off 状态)
  │    ├── 智谱娘宣读回合开场报幕 (host_turn_intro_outro.prompt.md)
  │    └── 若有原生事件弹窗，注入战情快讯 (game_event_bulletin.prompt.md)
  │
  ├── Step 2：规划外交与侦察并落盘 (Plan Queries & AP)
  │    ├── 各国并行评估 3 AP: recon / cable / broadcast / silence (war_room_assessment.system.md)
  │    ├── 若花 2 AP 拍发全欧通电 (broadcast_dispatch.prompt.md)
  │    ├── 预分配唯一确定 request_id: f"{tag}.{turn:03d}.recon.{idx:02d}"
  │    └── 【WAL 1 先行落盘】：1_requests/recon_requests.jsonl, cable_requests.jsonl
  │
  ├── Step 3：串行执行查询与密电单次闭环 (Execute Traffic)
  │    ├── 从 WAL 读取 recon_requests，Native 串行执行 I4/空域/参战宽度已验接口 (未验标 unknown)
  │    ├── 结果以 request_id 为唯一主键存入 recon_results (杜绝同国覆盖)
  │    ├── 密电点对点派发，收件国单次应答 (Depth=1, cable_dispatch_and_reply.prompt.md)
  │    └── 【WAL 2 先行落盘】：2_traffic/recon_results.json, cable_traffic.json
  │
  ├── Step 4：吸收情报与最终密封军令 (Causal Final Decisions)
  │    ├── 玩家模型接收因果上下文 (obs + recon_results + cable_traffic)
  │    ├── 生成最终不可更改的密封军令 (final_military_decision.prompt.md)
  │    ├── 条件触发：作战方针变更？(war_directive) 小黑屋独白？(confession_room) 自愿Flag？(flag_prediction)
  │    └── 【WAL 3 先行落盘】：3_decisions/sealed_orders.json, directives.json, confessions.json, flags.json
  │
  ├── Step 5：密封军令串行执行与分块推进 (Native Advance)
  │    ├── 串行向 Native Bridge 派发物理军令 -> 4_outcomes/native_receipts.jsonl
  │    └── 分块推进时钟 (1或6小时)，CombatBoundary 遇交火平稳暂停 -> 4_outcomes/clock_step.json
  │
  └── Step 6：物理核验、流拍落槌与智谱娘解说 (Audit & Commentary)
       ├── 截止时点快照核销 Flag (pending / verified / debunked / inconclusive) -> 4_outcomes/flag_audit.json
       ├── deal_gavel 状态审计 (连续两回合被拒置 gavel_closed，智谱娘敲槌翻篇)
       ├── 智谱娘 100% 建立在真实落盘事实基础上解说与拆台 (host_wiretap_and_roast.system.md)
       └── 交付后期导播 Agent 生成 42 镜头分镜表 (video_director_storyboard.prompt.md)
```

---

## 三、 变量占位符映射表 (Context Injection Map)

| 占位符 | 数据来源 | 说明 |
| :--- | :--- | :--- |
| `{{ country }}` | `campaign_state["current_country"]` | 国家三字代码 (GER / ITA / ENG / FRA / SOV) |
| `{{ character_name }}` | `campaign_state["player_names"][country]` | 对应参赛玩家代号 (阿黛尔 / 克莱德 / 白龙酱 / 维多利亚 / 喀秋莎) |
| `{{ date }}` | `clock_result["current_date"]` | 游戏当前绝对日期 (例如 `1939.8.23.13`) |
| `{{ turn }}` | `campaign_state["current_turn"]` | 当前回合数字 (例如 `4`) |
| `{{ private_obs }}` | `turn_dir / "1_requests/private_obs_<tag>.json"` | 当前国家在 Step 1 采集到的只读物理快照 |
| `{{ recon_results }}` | `turn_dir / "2_traffic/recon_results.json"` | 当前国家在 Step 3 获得的已验侦察结果字典 (以 request_id 为键) |
| `{{ cable_traffic }}` | `turn_dir / "2_traffic/cable_traffic.json"` | 本回合发给本国的密电列表及其 deal 负载 |
| `{{ last_directive }}` | `turn_prev / "3_decisions/directives.json"` | 上一回合生效的总参作战训令卡 |
| `{{ verified_receipts }}` | `turn_dir / "4_outcomes/native_receipts.jsonl"` | Native DLL 返回的执行回执列表 |
