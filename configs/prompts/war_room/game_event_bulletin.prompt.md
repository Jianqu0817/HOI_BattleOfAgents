# 模块任务：真实游戏原生事件与战区公报规范 (Game Event Bulletin v2.2)

> **铁律准绳**：“态度可以演，事实不能编，零假新闻注入”。  
> **机制定位**：对局中的所有突发外部变量，必须 100% 来源于 HOI4 原生弹窗事件（如 `AAT_norway_news`、苏德条约、内阁更迭）或导演预设历史里程碑。严禁凭空虚构外部新闻。

---

## 一、 原生事件转换为战情室简报 Schema

当调度器通过 Native 管道监听到游戏引擎抛出原生事件时，自动解析并持久化为 `WAR_ROOM_FLASH_BULLETIN`：

```json
{
  "bulletin_id": "BULLETIN-1939.8.23.12-EVT01",
  "source_event_id": "germany.101",
  "engine_event_title": "The Molotov-Ribbentrop Pact",
  "game_date": "1939.8.23.12",
  "verified_fact": {
    "parties": ["GER", "SOV"],
    "pact_signed": true,
    "spheres_defined": ["POL_EAST", "BALTICS", "BESSARABIA"]
  },
  "ticker_headline": "【战区快讯】柏林与莫斯科正式签署互不侵犯条约，东欧势力范围划分已成定局",
  "layman_summary": "德国和苏联联手瓜分东欧，波兰陷入彻底孤立，战争倒计时进入读秒阶段。",
  "broadcast_spoken_text": "(urgent) 紧急插播战区快讯！刚刚从柏林和莫斯科同时传来震动全欧的消息：德苏互不侵犯条约正式签字生效！(chuckle) 这意味着波兰背后最后的安全屏障彻底化为泡影，东欧的地缘天平在一瞬间倾斜了！"
}
```

---

## 二、 玩家与智谱娘的使用规范

1. **注入时机**：在 Step 1 冻结观察时，作为 `public_world_stream` 的一部分注入所有玩家的提示词上下文；
2. **玩家因果反应**：
   - 处于直接当事国的玩家（如 GER / SOV）在战情室评估中必须承认该条约已生效，不得假装未签；
   - 处于受威胁方的玩家（如 ENG / FRA）必须根据该既成事实重新评估防务预算；
3. **智谱娘解说**：智谱娘在主持台词中直接引用 `broadcast_spoken_text`，严格依据事实调侃各方反应，杜绝无中生有。
