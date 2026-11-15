# H：正常正当化创建／取消同一新实例（实验 v1）

当前交付是 **正常创建一个州的战争目标正当化→独立读取新实例／PP→取消这个同小时新实例** 的独立native窄线，不把已有DeclareWar或已存在目标计作覆盖。旧GER/ITA任务和CWargoal目标不删除。Root已在独立clone正常创建并取消同一新实例，旧任务／CWargoal保持；共享玩家接线尚未开始。v1日期字段存在已确认的命名错误，见下文；新读取使用独立exp_v2，不覆盖已载v1。

## Root 可消费产物

- operation：`native_justification_exp_v1`
- DLL：`runs/full_api_20261112/justification/build-v1b/iron_justification_v1.dll`
- SDK：`tools/native_justification.py`
- 构建：`native/iron_bridge/build-justification-v1.ps1 -OutputDirectory <fresh-directory>`
- actual-sidecar host／pins日志：`runs/full_api_20261112/justification/build_v1b.log`
- 离线PE函数证据：`runs/full_api_20261112/justification/offline/`

旧build-v1是早期host失败候选，**只使用build-v1b**；没有覆盖已载diplomacy2/requests5/revoke2，v1已由Root加载并完成下面的实机闭环。冻结二进制的status ready=false/live_effect_verified=false仍为构建时元数据，不改写作运行验收；ABI与固定exe pins核验启用。

## 先做只读资格，再做正常创建

所有命令要求当前受控actor、暂停、精确DATE（native packed hour）。Root外层绑定同一PID/creation_time，进程变化后重新读，不沿用旧句柄。不要复用本文历史raw60793855；以当场fresh状态为准。

1. `status`
2. `list DATE ACTOR`：完整本国政治manager活动身份、所有CTimedWargoalActivity、完整本国owned/available CWargoal列表、PP。其他活动仅返回handle/vtable/type身份，未解码内部状态。
3. `types DATE ACTOR`：从当前CWarGoalDatabase取得真实cb index/key/handle（排除0 null和disabled）；不猜casus belli类型ID。
4. `states DATE ACTOR RECIPIENT`：从对应国家原生state列表核对CState身份与owner，返回recipient-owned实际州ID。当前只支持明确选一个州，不自动全选。
5. `quote_create DATE ACTOR RECIPIENT CBINDEX STATEID`：新构普通CGenerateWarGoalAction与CDiplomaticActionCommand，实际普通PP报价、UI eligibility及Can，只读不Post；所有候选按正常析构释放。
6. `probe_create DATE ACTOR RECIPIENT CBINDEX STATEID EXPECTED_PP_RAW EXPECTED_QUOTE_RAW`：完整绑定quote，正常构造／检查后销毁。比如SDK `probe_create(game, quote)`。
7. `post_create ...` 同样typed guards；SDK `post_create(game, quote, request_id=EXPLICIT_DURABLE_ID)`。Post之前重新核完整task/goal/PP/date/actor snapshot、UI、Can与同一动态报价，只Post正常command(flag0)。已有同recipient的CTimedWargoalActivity直接拒绝，不覆盖。
8. 独立 `list DATE ACTOR`。本DLL仅把本次正常Post前不存在、Post后唯一匹配actor/recipient/cb/单州的新实例绑定为local_created_handle；不是把actor所有已有任务都当本次创建。SDK `verify_create_effect(before_read, after_read, post_receipt, recipient_index=states_reply["recipient_index"])` 核精确新实例、旧活动身份与完整goals不变、实际PP扣除等于引擎quote。

成本scale=100000（1PP=100000 raw）；类型／费用动态来自当场游戏，不硬编码35PP或其他fixture数字。SDK PP/quote接受native int64，日期／州／索引接受int32。estimated_duration_days只是普通引擎当场估计，不是实测完成时间；长期进度／完成／冷却未知。

## 只取消这个同小时新任务

原生接口硬性限制：取消必须是**本DLL本生命周期正常Post创建且独立读回绑定的新实例**，同暂停小时、同actor、recipient、handle、原始start storage guard、cb index、单州全相同；同recipient正当化只有这一条。不能把既有GER/ITA任务作为取消样本。即使传入已有目标句柄，也拒绝。

- `probe_cancel DATE ACTOR RECIPIENT HANDLE START_RAW CBINDEX STATEID EXPECTED_PP_RAW`
- `post_cancel DATE ACTOR RECIPIENT HANDLE START_RAW CBINDEX STATEID EXPECTED_PP_RAW`
- SDK从完整read wrapper的local_created_handle与精确行构造payload：`probe_cancel(game, read, actor, recipient)` / `post_cancel(..., request_id=...)`。
- 取消仍是正常CGenerateWarGoalAction，正确输入+0x72=0，走普通eligibility／UI gate／Can／CDiplomaticActionCommand／queue。没有直调activity取消handler、setter、effects或玩法内存写。
- 独立再list并用 `verify_cancel_effect(before_cancel_read, after_cancel_read, receipt)` 核只删除精确新任务、其余活动身份／完整CWargoal不变。
- 取消未伪造“免费”报价：cost_raw=null，报告同暂停小时实测PP delta，退款比例／冷却仍未知。创建的报价／实际PP扣除单独验证。

一旦实际调用Post，模块记住typed请求键；无论queue返回false、外部回执丢失或unknown，都不自动重发。构造／Can/fresh-state明确拒绝且没调用Post时，不伪记入队。对已Post的同创建tuple或取消instance，读取结果、保留原request/journal再判断，不重放。取消后不重建任务刷验收，也不称“旧任务恢复”。

## 正常引擎路线与关键PE证据

固定Windows exe build `6ae9f874_35ea878`，沿用既有exe身份pin，19个literal RVA/bytes对实际PE全部通过。

- CGenerateWarGoalAction RTTI type descriptor 0x32f9380，vtable0x2a079b8；普通ctor0x1181120、size0x98、action type0x341b。+0x78是4-byte state ID向量；+0x90是CWarGoalType*。CTOR复制州向量，不借用外部栈做持久对象。
- 普通GUI CDiplomacyCountryGenerateWarGoalActionController vtable0x2ad4710；0x1d2a34d检查normal flag，0x1d2a357..0x1d2a36f设置cbtype与州向量；0x1d2a548调用公共eligibility0x11c22b0，随后vf+0x138=0x11bad40。该gate内部0x11baedd调用动态quote0x1186810并比较当前PP，不采用通用vf150的0占位作实际报价。
- CWarGoalDatabase getter0x2474c0、全局0x33dd368、vtable0x29b9ba0，+0x40是类型指针数组，count+0x4c；正常lookup0xa88200。CWarGoalType vtable0x29b9b20、+0x18是script key、+0x10 enabled。州对象沿已有world reader的vtable0x29b4d58/+0x58 ID/+0xc8 owner。
- 正常command ctor0x1180ee0、size0x30、Can0x11c2420、queue Post0x22c4250(flag0)。正常generate action析构0x1183aa0、command析构0x1183a40。
- 引擎正常effect0x118cfd0在normal1分支调用quote0x1186810并通过政治manager正常扣PP；调用0xb2a080创建CTimedWargoalActivity（size0x90/type0x3407/vtable0x29c1d40），再由0xbfa910插入本国CCountry+0xf90 manager的+8活动向量。模块只通过正常queue进入这条路线，不直接调用这些effect。
- CTI实例+0x10 actor/+0x14 recipient/+0x68州向量/+0x80 cbtype。**v1字段名修正：** +0x18实际是total_cost、+0x20是daily_cost、+0x28是points，scale100000；+0x38与+0x50是可空日期存储，919791264表示unset，不是日期。冻结v1的start_date_raw/end_date_raw及remaining/rate旧字段不得按名字作业务解释；取消传实际原始guard。政治manager +0xc8 owner指针、+0xe0 PP沿用已维护advisors/politics reader。
- 引擎normal0分支0x118d836调用0xc018f0，正常按recipient/type0x3407注销实例。该普通取消会按recipient/type匹配，因此新接口额外要求这一pair只有唯一的本次新实例，防止触及其他旧任务。

## 当前验证与下一步

actual included-sidecar fake host通过正常ctor/向量/quote／UI／Can／queue、对象释放、stale、非owner、无效州、动态quote变化、已有任务保护、旧任务禁止取消、新实例独立绑定、cancel probe／Post、queuefalse后不重发。SDK 3项纯测试通过typed创建、int64PP guards、精确新实例与费用、取消同实例、旧任务／goals保持、日期及unknown反例。

## 实机闭环与字段反证

证据目录：`runs/full_api_20261112/resume_20261113_night/justification1_native/`。

- `quote.json/create_probe.json/before.json/create_post.json/created.json/create_effect.json`：ITA→SWI、cb1、state3；普通动态报价400000（4PP），估计20天，PP9239752→8839752；独立读回唯一新任务`0x248258ba220`，旧任务和目标保持。
- `new_task_layout.json/saved_timed_activities.json`：精确新任务单0x90读取与保存共同证实total_cost=20、daily_cost=1、pay_upfront=true、threat=3.99096；保存无start/end字段。内存两个919791264是ctor写入的unset sentinel；序列化明确跳过该值，不可将其当作日期。
- `cancel_effect.json/after_cancel.json`：原v1用真实存储guard919791264正常取消唯一新实例，独立读取核只删该实例，PP实测差0；旧timed_stage_coup和两个CWargoal保持。费用报价／冷却未提供，长期完成未知。

已载v1保留，不修补源码或DLL。纠正模式、普通UI getter与新独立产物见[Justification v2](JUSTIFICATION_V2.md)。正式／shared接线待Root后续授权；exp_v2纠正reader已经由Root对独立FIN任务正常创建／读取／取消真验，证据见v2文档；未重复旧SWI任务。
