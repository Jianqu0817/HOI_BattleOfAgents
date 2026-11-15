# H：正式放弃自有军事通行权 v2

正式动作 `diplomacy.access.renounce`，独立 flag `native_military_access_revoke` 默认应为 false。作用是当前 actor 放弃进入 recipient 的许可，不是撤回授予对方的许可。Root 的 FIN→ITA 正常引擎删除与独立双索引读回已成立；正式玩家链尚待接线和实测，保留 SWI→ITA 自然许可作为下一样本。

## 新 DLL 与 status smoke

- operation：`native_military_access_revoke_v2`
- 新 DLL：`runs/full_api_20261112/military_access_revoke/build-v2/iron_military_access_revoke_v2.dll`
- 构建脚本：`native/iron_bridge/build-military-access-revoke-v2.ps1`
- 构建日志：`runs/full_api_20261112/military_access_revoke/build_v2.log`
- 只读 smoke：Root 载入新 DLL 后，`game.call("native_military_access_revoke_v2", "status", request_id=FRESH_ID)`，或 `sdk.status(game, operation=sdk.OPERATION_V2)`。
- status 应有 operation v2、ready/abi_ready/live_validated/live_effect_verified/normal_command_queue=true、experimental=false、action=`renounce_own_military_access`。这表示底层路径已实测，不代表新正式玩家链已完成。

v2 仅改 operation/status metadata，普通 ctor、GUI资格、Can、Post、read 与 guard 均与实测 v1 一致。离线源码比较确认除 identity/status 外 native core 完全相同；16 literal pins 全通过，v2 actual-sidecar host 通过。旧 exp1 operation、SDK默认值、已载 DLL均保留，不覆盖。

SDK 既有调用仍默认 `OPERATION`（exp1）；正式调用须显式 `operation=OPERATION_V2`。原始 read 返回 `{ok, kind, snapshot}`，pure helper仍接收 `read_result["snapshot"]`，不改 raw wrapper。

## 实效依据

Root 新独立 clone 的正常 FIN actor Post 及读回位于 `runs/full_api_20261112/resume_20261113_night/access_revoke_native/`：`before_post.json`、`post.json`、`after.json`、`effect.json`、`FIN_control_after.json`。原协议是 first28→second16、start60793813的同一对象，在 FIN/ITA两索引均有镜像；正常Post后两份同时消失，其余双边库存不变。离线用当前SDK重算得到 effect_verified=true、other_bilateral_rows_unchanged=true。Root已恢复ITA，FIN AI不改。

成本／冷却仍 null/unknown；不以队列返回true或即时消失推断零费用、零冷却。取消后的新许可是新起始日，不能称旧约恢复。

## Adapter接口与冻结合同

文件 `tools/native_military_access_revoke_actions.py`，不打开RPC、不注入、不推进时间，只接受Root提供的call callback或纯数据。

- `KIND = "diplomacy.access.renounce"`，用户 proposal只有 `{recipient}`。
- `collect(call, country, date_raw, own_index, tags, capabilities, flags, *, process_identity)`：使用调用方 callback `call("call", OPERATION, payload)` 读取有限tags的pair；传入可选own_target_index时另读本国历史目标。需单独opt-in与v2 ready能力。存原始read wrappers于block.pairs，另显式绑定 `{pid,creation_time}`。
- `state(block, country, date_raw=None, own_index=None)`：验证正式能力、显式开关、当前actor/date、双向完整库存，返回深拷贝。
- `collections(block, country, date_raw)`：返回 `native_military_access_revoke` 集合；既有用法列有唯一actor-owned精确许可的recipient。显式历史索引模式另列已查询但许可已消失的历史目标，known_empty不等于可Post。每行id=recipient，含handle/start/first/second/owner、direction=`actor_enters_recipient`、unknown费用冷却。
- `bind(kind, target, block, *, country, date_raw, own_index)`：绑定 recipient、process_identity、own_native_index、expected_date、actor/recipient TAG和index、relation_handle、start_date_raw及完整before。
- `payload(country, kind, args, *, build=False)`：严格冻结字段集，返回 `(OPERATION, probe_revoke...|post_revoke...)`。native payload只有typed tags、日期、handle/start guards，不传效果。
- `read_state(block, kind, args)`：生成 `{process_identity, actor, recipient, snapshot}`；这也是 baseline/effect 的current结构。
- `baseline(kind, args, current)`：要求current与完整冻结before完全相同，包含两份索引镜像与其他协议。
- `build_ready(raw, args, *, country)`：正常GUI/Can、probe未Post、完整before匹配。
- `receipt_ready(raw, args, *, posted)`：验证实际probe/Post回执，不以缺失费用字段当已知值。
- `effect(kind, args, current, *, before=None, after_clock=False, attempt=None)`：**必须显式传实际Post回执 `attempt=native_result`**。缺失/不匹配/queue未知都false；同PID/creation、同参与者、目标对象全部镜像消失、其他协议不变才true。after_clock只放宽date到>=原日期，库存仍精确匹配，不假造回执。
- `read_wires(country, kind, args, date)`：返回 `[("relation", "read_access ...")]`；Root将返回wrapper的snapshot与当前process identity组成current。
- `resources(kind,args)`：双边 `diplomacy.access.pair` 锁，与send/reply使用同一排序国家pair。
- `check_process(game, identity)`：Root在任何build/Post/read前复核PID和creation_time；重启即新观察，不重放旧handle。

## Root 正式接线清单

1. 在共享能力/flags/采集处登记独立v2 backend与false默认flag。保留send/reply与exp1入口；有限目标读pair，不采集对方private inbox。
2. 将collection加到本国冻结观察；query只显示自己的进入许可，提议仅recipient。build走纯bind→probe；把probe结果用于build_ready。
3. 修订观察、精确密封与原journal重建必须保留FIELDS的全部guard/before/process identity；未知目标先显式补同日pair读，再修订观察，不悄悄补在Post阶段。
4. NativeTurn执行前check_process、fresh完整pair baseline→正常Post。保存原生实际native_result，未知结果先读回，不重发。
5. 独立after read重组current，effect显式传attempt=native_result；clock后同样传原回执并设after_clock=True。不用queueaccepted替代effect。
6. 适配结果、proposal审计、execution审计、独立保存读回按既有fixture入口完成。下一样本SWI→ITA；样本成功后不可为了再验而重复撤销或把新约当恢复。

## 已跑检查

`D:/conda/python.exe -m unittest discover -s tools -p "test_native_military_access_revoke*.py" -v`：9项通过。覆盖显式v2/旧默认、有限collect、冻结bind与payload、recipient/handle/start/owner篡改、PID变化、关闭flag、probe资格、实际Post回执依赖、双镜像删除、单镜像残留、clock日期、未知队列、其他协议变化和替换对象。

Root已完成新DLL status smoke，见 `modules_smoke/native_military_access_revoke_v2.json`；独立同日保存方向核验见 `access_revoke_native/saved_effect.json`（FIN消失、SWI仍在），最新matching save/cache由 `access_revoke_native/save.json`定位。H2参与者范围的共享正式链已实施且Root实测通过；非参与者扩展的软件与验证范围见末节，不把原参与者实证外推成非参与者实证。

## 共享正式玩家链已接通，Root执行入口

`native_capture/query/proposals/revision/seal/NativeTurn/适配/两审计`已接H2。配置 `native_military_access_revoke=false` 默认关闭；显式开启才采集本国pair与开放 `diplomacy.access.renounce {recipient}`。旧send/reply、E3合同保留。只有外交pair锁跨国家统一，其他domain资源仍按本国分开。

Root完整CLI（先取当前新matching save/cache，不复用本文旧日期）：

```powershell
D:/conda/python.exe tools/native_military_access_revoke_acceptance.py --proposal-file configs/military_access_renounce.acceptance.example.json --output runs/full_api_20261112/resume_20261113_night/H2_player/phase --matching-save CURRENT_VERIFIED_SAVE --parsed-cache CURRENT_SWI_ITA_PARSED_CACHE --save-dir PRIVATE_SAVE_DIRECTORY --participants SWI,ITA --pid CURRENT_VERIFIED_PID --step-hours 1 --prepare-ai SWI --execute
```

`--prepare-ai SWI`由这次Root调用在首次capture前读取并保存原SWI AI，只在原true时正常off，成功完成capture/审计后正常恢复true；不动ITA/GER/global，不做前台操作。**Root若已自行prepare SWI off，则省略此参数，并由Root依据原true记录另行恢复**，不能让fixture把当前false误认成原true。无execute只显示fixture信息，不连接游戏。

复用 `native_army_ef_acceptance.run_fixture(domain_module=H)`，没有复制其执行器。AI控制ledger位于 OUTPUT旁的 `phase.ai_control.json`，所有RPC journals位于 `phase.rpc_requests/`，主产物仍 `OUTPUT/live_acceptance.json`。引用E已修的 `proposal_request_ids(record)`，收齐所有原probe/verify/quote等提议日志；执行read/post/clock按execution intent IDs收齐。

正常链完成将初始controller恢复ITA。AI恢复在after capture/审计之后，因此链内save/cache的AI仍是验收时off；Root若要交接AI已恢复的持久终态，需要另存并更新matching cache，不把旧save称为恢复后的存档。

### 仅续后处理，不重做Post或clock

当 `OUTPUT/native_result.json` 已是completed且save verified，但后续projection/审计失败：保持/准备参与国AIoff，使用原输出：

```powershell
D:/conda/python.exe tools/native_military_access_revoke_acceptance.py --output ORIGINAL_OUTPUT --pid SAME_LIFETIME_PID --resume-postprocessing --after-directory after_recovered --matching-save COMPLETED_NATIVE_SAVE --parsed-cache MATCHING_COMPLETED_CACHE --execute
```

入口复用已存proposal/native_result/journals，只续after capture与两审计；不再传proposal/prepare-ai，不重发动作、不推进clock。恢复后显式恢复原ledger的临时AI：

```powershell
D:/conda/python.exe tools/native_military_access_revoke_acceptance.py --output ORIGINAL_OUTPUT --pid SAME_LIFETIME_PID --restore-ai-only ORIGINAL_OUTPUT.ai_control.json --execute
```

未知order/prepare/restore结果保持原请求和ledger。AI恢复前fresh读取当前paused/controller/AI，同PID/creation且原controller已恢复才继续；pending旧restore未生效不重发。它不代Root盲切国。没有completed native_result的失败先由Root核原journal，不能用后处理入口绕过未知执行。

### 本次离线验收

- H域15项测试通过：包含完整fake玩家链与两审计、拒绝/unknown不重Post、跨国同pair冲突、有限采集/纯effect、SWI原true正常prepare先于runner后恢复、已有false不误开、失败只留ledger待显式恢复。
- 受影响回归132项通过：NativeTurn、观察/提议、send/reply正式链、E3模板、campaign、query/capture/capabilities、E/F fixture控制。
- CI已登记H2 OfflineBuild host和H测试；本轮没有连接游戏、调用provider或覆盖已载DLL。

真实H2 SWI→ITA完整链已由Root完成，见下节；底层FIN效果、v2 status smoke和独立save证据同时保留。

## Root H2 正式玩家链验收完成

实际原件：`runs/full_api_20261112/resume_20261113_night/H2_player/live_acceptance.json`，accepted=true。SWI→ITA `diplomacy.access.renounce` 完整经过冻结query、人工proposal/build、修订、精确密封、NativeTurn、即时双索引删除、推进1小时、保存、实际adapt_result和两审计；共 **70项实际审计全部passed**。该计数来自live_acceptance.audit_checks，与前述离线15/132项分开。

本次H2验收进程生命周期证据PID40220 / creation134389944758295273。末态raw60793853，SWI→ITA双方库存为空、effect_observed_after_clock=true。临时AI ledger原SWI true→正常prepare false→验收后正常恢复true，ai_override恢复false、global_ai仍true；controller恢复ITA，暂停。该许可已正常放弃，不重新Post或重建许可来重做验收。

链内verified save为 `iron_turn_f394693e995b4761.hoi4`，其保存早于SWI AI恢复；它不冒充AI恢复后的持久终态。AI恢复后持久态与独立方向save证明由Root另行正常保存并登记，不用此链内早期save替代。本次仅索引已完成的正式链，不执行副作用或修改shared；共享当前由F持有。

## 非参与者目标扩展：软件闭环已通过fake，新的实机范围待Root验证

前述真实H2是参与者SWI→ITA；原实现collect只覆盖participants，不支持未采集的任意recipient。此次已修正该软件缺口，**没有新的非参与者positive Post实机证据**，也不重建SWI/FIN许可刷样本。

### 依赖与数据范围

只有首次提议一个未采集的非参与者目标，才新增 `native_diplomacy_requests_v5` 的 `country_identity` 公开TAG核验依赖。Root可将已验证 `runs/full_api_20261112/diplomacy_requests/build-v5/iron_diplomacy_requests_v5.dll` 向当前进程fresh加载一次。**原participants H2读/probe/Post仍只需H2，不新增v5前提**；历史目标后续capture也只用H2 fresh pair read。

普通目标已在frozen pairs时沿用原bind；不在时，proposal按 `supplement_wires` 只补两次非Post读：v5 public country_identity与H2 read_access。两份原receipt及确定request IDs存为result.renounce_target_baseline/renounce_target_request_ids，核同日、当前actor、公开TAG↔recipient index、完整库存及精确许可。原始snapshot和base observation不被改写。

合格目标通过 `extend_target` 的新block用于build。merge在候选修订中显式加入该pair，随后seal按原capture+记录的补读重构bind；proposal audit通过原(op,payload,request_id,PID/creation) journals重放两份补读与probe。费用仍unknown，payload没有effect写入，不查对方inbox、不控制目标AI、不把目标塞入participants。缺许可时在bind拒绝，**probe/Post均不会发生**；拒绝结果保留两份读及理由，不成为可Post候选。

### 后续本国历史目标可查询，不提供重发许可

capture只在flag=true时从本机原journals派生本国 `own_target_index`，按actor TAG过滤；来源仅H2正常Post intent，保留queue_accepted或unknown的历史状态、原request ID与原process identity。它只是发现目标，不是当前许可、持久outbox或重试授权。对同handle/start的历史Post，bind要求先核结果，不能重发；真正新许可的不同对象需fresh冻结后另行判断。

后续capture读participants与本国历史targets并集；其他玩家只得到各自actor来源，不看此人的索引。`validate_target_index`重算原journal来源；fixture收齐补读与历史源IDs。关闭flag不新增RPC。

query明确区分：

- pair未请求：不存在于frozen pairs，不能当作无许可；提议时走明确补读。
- `current_access_status=active`：唯一actor-owned精确许可，仍须正常build/Can。
- `known_empty`：该历史目标已fresh完整查询、请求方向matches=0；无handle/不能Post。
- `ambiguous`：读到了多条请求方向匹配，active为null，不能Post。

仅被补读后拒绝、且没有Post来源的目标，不被伪造成Post历史，也不会因known_empty变成行动候选。

### Root 无许可真实拒例入口（不Post、不clock）

Root确认最新save/cache和H2/v5已在当前进程后，使用proposal `{"country":"ITA","type":"diplomacy.access.renounce","args":{"recipient":"FIN"}}`；participants仅 `ITA,GER`，FIN不参加。

```powershell
D:/conda/python.exe tools/native_military_access_revoke_acceptance.py --proposal-file ITA_FIN_REFUSAL.json --output FRESH_REFUSAL_PHASE --matching-save CURRENT_CLEANUP_SAVE --parsed-cache MATCHING_GER_ITA_FIN_SWI_CACHE --participants ITA,GER --pid CURRENT_PRIVATE_PID --proposal-only --execute
```

proposal-only复用capture/正常build选国/补读/修订/原journal审计，完全没有NativeTurn或clock路径；无许可预期proposal_status=rejected、refusal_verified=true、post_attempted=false、clock_advanced=false，结果 `proposal_only_acceptance.json`。这个真实拒例验证新软件补读/拒绝，不代替新的非参与者正例Post实证；旧SWI→ITA真实正常Post路径证据继续有效。

### 本轮离线检查

21项H测试通过（包括新domain external补读、history scope、完整非participant fake正例及两审计、缺许可拒绝和原journal重构、proposal-only入口、非参与国AI不动、unknown不重发）。受影响H/send/E/采集/观察/提议回归86项、F三组必要回归12项通过；未重复跑全集。新的非参与者逻辑尚无实机正例；Root已完成下述无许可真实拒例，不据此声称非参与者positive Post实测。已载H2 DLL与ABI没有改变。

### 新软件路径的真实拒例已通过

`resume_20261113_night/H2_external_refusal/verified_acceptance.json`：participants仅ITA/GER，非参与目标FIN，v5公开identity+H2 pair实际补读、缺许可拒绝、原journal重建均通过。实际27条原生请求库存独立检查post0、clock0、private inbox0；末暂停ITA/raw60793855。Root当前进程v5已fresh load一次，有modules_smoke证据。此证据验证新增补读/有依据拒绝路径；非参与者positive Post仍只有fullfake，既有SWI→ITA正常Post实证保持原范围。
