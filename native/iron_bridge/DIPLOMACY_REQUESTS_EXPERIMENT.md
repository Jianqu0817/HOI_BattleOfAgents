# 异步军事通行权请求（v5 单类型接口）

当前入口为 `native_diplomacy_requests_v5`，DLL 为 `runs/full_api_20261112/diplomacy_requests/build-v5/iron_diplomacy_requests_v5.dll`。Python 调用显式传 `operation=OPERATION_V5`。v5 对已通过实机的 v3 正常动作路径仅晋升 metadata（ready=true），另增加发送侧结果只读入口及 inbox 国家 TAG。旧 v1/v2/v3/v4 DLL、operation 和历史回执保留；Python 既有入口默认仍为旧 v1，不自动改变既有调用。

## v3 修正了回件代码与关系方向

**正常接受为 status 2，拒绝为 status 1。** v1/v2 的软件标签恰好反向：其 `decision=accept` 实际发送 status 1。因此旧 SWI→GER 回件虽进入队列、收件箱消失，却没有产生通行权关系；旧回执不能视为接受生效。

固定版本 `hoi4.exe` 的离线反汇编证据：

- `0x15afc45` 写 action+0x68=2，`0x15afc94` 写 1；两个分支都会构造 `CDiplomaticActionCommand` (`0x1180ee0`)、检查 `CanExecute` (`0x11c2420`)，通过后进入 `0x118b230`。旧 handoff 中“code 2 无后续命令”的结论撤回。
- `0x1189420` 内，`0x1189a78..0x1189b0e` 对 status 2 置 effect 分支标志 r14b=1；status 1 保持 0，跳到 `0x118a395`，绕过关系创建。status 2 经 `0x1189f6e` 调用 action vf+0x188，并以工厂 `0xd80800` 创建 `CMilitaryAccessRelation`。
- relation setter `0xd86660` 将 action vf+0x190/+0x198 返回的 actor/recipient 写入 relation+0x10/+0x14。`0xd81b80` 从第一个端点国家插入。因此 v3 只以 **actor 自有集合中 actor→recipient 的精确行** 确认请求方向；recipient 自有集合中的 recipient→actor 单列为反方向，不能代替请求方向。旧 v1/v2 的无序双边各一条合同错误。
- 新 GUI 回调 `0x17e95a0` 传 2、`0x17e9a30` 传 1；此处采用 effect 路径确定的语义，不凭按钮名称猜代码。

Root 已在私有副本验证新 SWI→ITA 的正常发送、收件、status2 接受与 actor-owned 关系生效（`live_v3/accept_live.json`）：请求前 activefalse；probe 后精确 pending handle/action 列表不变；正常回件后 inbox 1→0、requested_direction_matches=1、reverse=0，暂停日期始终 60793796。拒绝对照 `live_v3/reject_live.json` 中 SWE4→GER1 走 status1，pending1→0，双向 access0。独立同日存档 `IRON_access_v3_accepted_rejected.hoi4` 的解析在 `live_v3/independent_saved_relations.json`：仅 SWI 自有 ITA relation 存 military_access(first SWI, second ITA, start_date1939.12.6.21)；ITA 反向和 SWE/GER 双向均无。两路结果及独立存档证据闭合，不必为 metadata 晋升重跑相同副作用。静态证据转储见 `runs/full_api_20261112/diplomacy_requests/offline_v3/`。

## 一次请求分五个独立阶段

1. `probe_access DATE ACTOR RECIPIENT` 新构原生 `CMilitaryAccessAction`（0x1181a30/type 0x2934）与正常 command，检查 availability 和 `CanExecute` 后销毁，不 Post。
2. `post_access ...` 核对暂停日期、当前受控发送者、战争及既有关系；复核同一 pair 后调用正常队列 `Post`（0x22c4250）。`queue_accepted=true` 只代表入队。
3. `inbox DATE RECIPIENT` 只读当前暂停且受控收件国 `CCountry+0xff8` 的 manager。每条受支持请求返回 incoming wrapper 和 action 两个进程内 handle、发送者/收件者索引、原始 action date。其他类型仅计入 `unqualified_count`，不泄露身份；不完整 inbox 不清除 unresolved send guard。v5 每条增加 `from_tag` / `to_tag` 和对应 `*_tag_known`。真正字面 TAG 来自 CTag accessor `0xc084f0→0x763f30`：全局 `0x33df288` 指向 database，database+0 为原生字符串表、+0xc 为 count，每项0x20。读取后正常 tag lookup roundtrip 验证 index。辅助 TAG 无法验证时返回 null/known=false，保留可靠 index/handles，不阻断 inbox 核心行。

   **v4 的真实失败已撤回正式化**：它误将 `CCountry+0x10` 的本地化显示名当作字面 TAG，SWE/ITA 中文名导致 inbox 失败。`live_v4/pending_and_country_tag_vm.json` 记录真实反例。v5 的 host 使用中文显示名与独立字面 TAG 表复现并修复该问题，不再读取该显示名字段。
4. `probe_reply` / `post_reply` 绑定精确 wrapper、action、sender、recipient 和 action family，正常 UI eligibility、ActingCommand Can 与 fresh inbox 都必须通过。v3 接受映射 2、拒绝映射 1，仍只 Post 正常 `CIncomingDiplomaticActionActingCommand`（0x11cf240，size0x40）；不直调 effect/handler、不 Post clone。
5. `read_access DATE ACTOR RECIPIENT` 返回 `requested_direction_matches`、`reverse_direction_matches` 与 `active`。请求方向的 actor-owned 集合恰有一条精确军事通行权关系时 `active=true`；不要求两国各存一条。反方向许可独立。

### 接受预检不触碰真实请求

v3 从精确 inbox 行的新构独立 action，保留 actor、recipient、action date；验证 vtable/type/双份端点/date/初始 status0/normal1 后，仅将 **新对象** status 置为 2，构造正常 `CDiplomaticActionCommand` 并只读 `CanExecute`。正常 command 析构仅释放本次新构的 candidate；真实 inbox action 从未附入 owned probe。

回执区分 `incoming_status`、`incoming_normal`、`response_status_code`、`followup_candidate_status`、`followup_action_eligible` 和 `followup_can_execute`。false 预检会阻止接受 Post，保留真实 pending 请求。clone 的结果是发送前资格证据，不是引擎稍后对真实 action 的效果证明。

## 日期、费用和冷却

`date_raw` 是当前暂停场景时间；inbox 的 `action_date_raw` 是原生 action+0x30，语义仍未定，不等同预计交付时间。现有 SWI→GER 的 `proposed_diplo_action`（1940.5.6.21）和 `last_send_diplomat`（1939.12.7.21）在 pending/answered 两份存档中相同，不能据此认定回件等待五个月或 24 小时才生效。

本接口不提供已验证的费用报价或冷却长度：`cost_raw/cooldown_raw=null`、语义 `unknown`；不假设免费或跳过原生资格。不能从 UI 消失推断费用、冷却或关系已改变。

## 发件方只读结果：不借读对方收件箱

`read_outgoing DATE ACTOR RECIPIENT`（Python `read_outgoing(...)` 默认选择 v5）只允许当前暂停且受控发送者。它走独立 native callback，只读发送者自有军事通行权关系及本 DLL 生命周期中的 successful Post 记录；不会读取收件者外交集合、incoming manager 或 wrapper。

返回值：

- `result=queue_accepted_delivery_unknown`：本 DLL 曾看到该 pair 的正常 Post 返回 true；不是发送完成或对方收到的证明。
- `result=send_evidence_unavailable`：本 DLL 没有 successful Post 记录，包括模块加载前和重启后的请求；不代表没有发过。
- `result=effect_active`：当前 actor-owned 请求方向关系存在。`effect_attributed_to_local_request=false`，不会归因到某次请求。
- `delivery_status=unknown`、`recipient_decision=unknown` 恒保留。缺少关系不能区分未投递、仍待处理、拒绝或撤销。
- `local_queue_accepted` / `local_post_date_raw` 是进程内、本模块生命周期证据，不是持久 outbox，也未绑定某个重新加载的存档。收件侧 inbox 更新/清空不会改变这份本地 Post 记录。

权限分别为：pending 身份和条款仅当前 recipient；`read_outgoing` 仅当前 actor；直接 `read_access` 允许当前 pair 的任一参与者。unknown 费用、冷却或结果不自动变成成功。

## 构建、测试与接线

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File native/iron_bridge/build-diplomacy-requests-v5.ps1 -OutputDirectory runs/fresh-diplomacy-v5
D:/conda/python.exe -m unittest discover -s tools -p test_native_diplomacy_requests.py -v
```

脚本对真实固定 PE 的全部 literal pins 核验成功后再构建新 DLL 和 actual included-sidecar fake host（记录 `build_v5.log`）。构建不连接游戏、不加载 DLL、不 Post。脚本拒绝覆盖已有 DLL/host，必须提供 fresh output directory；已加载的正式v5产物不改。CI 用 `-OfflineBuild -OutputDirectory <fresh-directory>` 仅编译与运行fakehost，不要求F盘游戏文件，也不进行离线PE文件核验。**DLL自身运行时hash和pins始终启用**，OfflineBuild不会削弱加载条件。

Host 覆盖原有 send/reply/ownership/scope/stale/duplicate/UIgate/Can、followup false 不 Post/真实 action 不变、clone 释放、reverse-only 不成立/单 actor-owned row 成立；v5 新增正常 Post→发送侧本地证据、私有 inbox reconciliation 不影响发送侧记录、接收方 diplomacy/ff8 设为无效地址仍可读发送者结果、effect 不归因请求、非发送者拒绝、incoming 中文显示名不误作TAG，字面TAG roundtrip mismatch 返回unknown但保留核心inbox。Python 6 tests 覆盖显式 v5、新 getter、identity 及旧默认未改变。

Root 已完成 v5 纯读 smoke（`live_v5/read_acceptance.json`）：status readytrue；`country_identity DATE SWE` / `country_identity DATE ITA` 验证共享 TAG reader，实测 SWE index4/tagSWE knowntrue，ITA index16/tagITA knowntrue，ITA inbox0。当前 sender 下的 read_outgoing 可观察自有关系（本 v5 尚未 Post 时 local_queue_accepted=null），不需要为了标签验证再制造外交请求。`country_identity` 只返回公开国家 index/字面TAG及 known 状态，不读任何 private inbox。v3 的实际接受/拒绝及独立存档证据用于相同 action 路径，不重复原请求。v3/v4 已加载冻结，v5 加载后同样禁止覆盖，后续行为更改使用新 basename/op。

此正式状态只覆盖 `ask_military_access`：`all_diplomatic_action_types_complete=false` 与 inbox 完整性 false 保留。共享 native_game/capture/turn/proposals/CI 接线和实机操作由 root 负责。

## 玩家正式发送／回复接线

`native_diplomacy_requests=true` 仍只开启本国来件读取。独立的 `native_diplomacy_send=true`、`native_diplomacy_reply=true` 开启军事通行权发送／回复的 v6 query→propose/build→观察修订→精确密封→NativeTurn 链。入口与完整字段见 [PLAYER_PROPOSALS.md](PLAYER_PROPOSALS.md#explicit-player-send-and-reply-v5-backend)。

共享接线复用现有冻结 v5，不改 DLL。发送结果单列 `submission_verified`，普通 `effect_verified` 与 `effect_observed_after_clock` 恒为 false；只确认本 DLL 入队记录，不确认投递或对方决定。回复接受检查 actor-owned 请求方向关系；拒绝检查真实来件消失且双方向关系不变。每个动作还冻结当前 PID/creation_time，原生 pending 的 action_date 与当前暂停日期分别保存；重启不迁移旧 handle，不自动重发。费用和冷却仍为 null/unknown。

相关离线双链与反例测试：`D:/conda/python.exe -m unittest discover -s tools -p test_diplomacy_player_execution.py -v`。实机玩家链验收由 Root 在私有副本完成并单独记录，不以旧 v3 效果证据代替这一链的验收。

发送目标不限参赛国：对未采集的单个原生TAG，propose同日只补公开identity与sender的outgoing/定向关系，journal重构后加入修订观察，不添加参赛者或控制目标AI。sender getter随后变effect_active时仍仅核对原Post记录，投递／决定unknown、不归因请求。

## 本轮玩家链实机验收

Root在同一私有副本完成当前完整字段合同的两条四阶段链，原件见 [final_schema_chain/live_acceptance.json](../../runs/full_api_20261112/diplomacy_player_20261112/final_schema_chain/live_acceptance.json)：FIN→ITA正常接受、IRE→GER正常拒绝。每次send／reply均经过capture、query/build、观察修订、精确密封、NativeTurn、独立读回、推进1小时与保存，以及实际adapt_result和proposal/execution audit；进程身份与reply未知库存守卫均实际存在。send只记submitted／unknown，generic effect=false；reply以真实pending处理和方向关系验证applied／full。

非参赛目标 [outside_target_chain/live_acceptance.json](../../runs/full_api_20261112/diplomacy_player_20261112/outside_target_chain/live_acceptance.json) 证明BEL→ENG、participants仅BEL／GER的正式send链：ENG不在原outgoing，单目标补采纳入修订观察，74项审计通过，ENG AI仍开启。该请求仍只证实提交，不据此推断ENG收到或决定。

[后续只读capture](../../runs/full_api_20261112/diplomacy_player_20261112/outside_target_chain/followup_acceptance.json) 未再次propose或Post，send_count仍1；BEL冻结query仍可见ENG及v1历史索引，GER看不到该历史目标，ENG AI保持开启。它验证了本国结果目标的连续可读性，不把历史索引当作当前DLL投递证据。

这批选择使用明确标注的人工fixture，provider调用0。开发期old-schema原件保持原样，不回填新字段；当前合同验收以上述final_schema与outside_target原件为准。
