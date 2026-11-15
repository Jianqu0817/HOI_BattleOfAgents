# H：fresh本国正当化实例 — native v3候选

## 交付与边界

只使用最新候选：

- DLL：`runs/full_api_20261112/justification/build-v3c/iron_justification_v3.dll`
- operation：`native_justification_exp_v3`
- build：`native/iron_bridge/build-justification-v3.ps1 -OutputDirectory <fresh>`
- pins／actual-sidecar host：`runs/full_api_20261112/justification/build_v3c.log`，24个实际PE literal pins通过。
- SDK：`tools/native_justification_v3.py`
- 实验纯adapter快照：`tools/native_justification_v3_actions.py`（未登记shared；正式actions现指向v4）
- 测试：`python -m unittest discover -s tools -p "test_native_justification*.py" -v`，14项通过（原6＋新8）。

早期build-v3、v3b只保留历史候选，不加载。v3c新增正常原生recipient_index回执并绑定纯adapter的方向；使用与该包配套SDK。exp1/2源码、DLL和原SDK入口均保留，不改其测试专用取消前提。所有构建输出选fresh目录，禁止覆盖已载产物。

v3元数据仍为experimental/ready=false/live_effect_verified=false；已记录base_create_cancel与corrected_date_readback的先前live验证，但`cross_hour_cancel_live_validated=false`、`frozen_existing_own_instance_cancel_live_validated=false`。普通创建／取消ABI沿已验v2；Root随后完成v3c fresh/full-before及跨小时实机闭环。上述false是已载冻结构建元数据，不再修改，实际证据见文末。

## 取消不要求本DLL创建或同小时

产品取消范围是fresh冻结的**本国、同recipient唯一、单州CTimedWargoalActivity**。必须明确handle、actor/recipient、cb type、单州、storage guard与完整before；本国旧CWargoal和其他活动不属于可取消对象。模块不再依赖local_created_handle、本模块创建、points=0或创建小时。local_created_handle仍可作诊断，不能当权限或效果成立条件。

正常取消仍构造普通CGenerateWarGoalAction(normal flag0)，经过普通GUI eligibility、Can及CDiplomaticActionCommand queue。取消不附加创建专用的“目标州仍归recipient”或CB enabled门槛，普通引擎资格最终决定。多州／同pair多实例明确拒绝；正常底层handler按recipient/type删除，因此不能把ambiguous pair伪装成精确单实例动作。

Post前检查paused精确fresh DATE、current actor、recipient真实country identity、当前PP、typed任务scope、正常GUI/Can，并再次完整采集before确保没有变化。实际Post attempt按原typed键记住；queuefalse／回执unknown不自动重发，不通过时间推进解除unknown重试保护。

所有probe/Post新增最后一个`FULL_BEFORE_TOKEN`：原生完整snapshot JSON的可逆小写hex，不是hash、effect数据或写入值。`list`返回`baseline_token`；quote／attempt返回`before_token`。SDK检验token解码与snapshot完全一致，native比较自己的完整当前token。变更PP、points、goals、库存、日期等任一字段就必须重新读取／明确revision，不能偷偷修改冻结snapshot。

```
probe_create DATE ACTOR RECIPIENT CB STATE PP QUOTE FULL_BEFORE_TOKEN
post_create  DATE ACTOR RECIPIENT CB STATE PP QUOTE FULL_BEFORE_TOKEN
probe_cancel DATE ACTOR RECIPIENT HANDLE START_STORAGE_GUARD CB STATE PP FULL_BEFORE_TOKEN
post_cancel  DATE ACTOR RECIPIENT HANDLE START_STORAGE_GUARD CB STATE PP FULL_BEFORE_TOKEN
```

`quote_create/list/types/states/status`语法与v2相同。op不依赖v5补读；只读取own政治活动和公共CB/目标州，不读其他国家inbox。

## Root最小consumer：Create → normal 1h → fresh Cancel

Root外层绑定当前独立clone PID/creation、paused actor与fresh hour，记录所有原请求／回执；下面仅展示接口，不自动切国、AI、clock、save或调用其他RPC。cb/state必须先经types/states和正常quote选定，不沿用示例历史州作当前决定。

```python
import native_justification_v3 as j

cap = j.status(game)
before = j.list_tasks(game, raw, actor)
cb_types = j.types(game, raw, actor)
target_states = j.states(game, raw, actor, recipient)
quote = j.quote_create(game, raw, actor, recipient, cb_index, state_id)
assert quote['before'] == before['snapshot']
probe = j.probe_create(game, quote)
# 原始probe正常UI/Can，quote和完整before仍fresh后，只Post一次：
post = j.post_create(game, quote, request_id=create_request_id)
created = j.list_tasks(game, raw, actor)
effect = j.verify_create_effect(before, created, post,
                                recipient_index=target_states['recipient_index'])
assert effect['effect_verified']
handle = effect['created_handle']

# Root在此执行现有正常、受审计的1h clock并fresh获取new_raw。
progressed = j.list_tasks(game, new_raw, actor)
assert j.verify_clock(created, progressed, handle=handle)
row = j.exact_instance(progressed, handle)  # 跨hour同handle/完整静态scope
cancel_probe = j.probe_cancel(game, progressed, actor, recipient, handle)
# 检查cancel_probe正常UI/Can且before==progressed snapshot，再只Post一次：
cancel = j.post_cancel(game, progressed, actor, recipient, handle,
                       request_id=cancel_request_id)
after = j.list_tasks(game, new_raw, actor)
cancel_effect = j.verify_cancel_effect(progressed, after, cancel, handle=handle)
assert cancel_effect['effect_verified']
```

quote/probe之后若fresh baseline变化，停止该候选并重读／修订，不复用旧payload。若queue结果unknown，保留原request_id与journal，独立读回判定，不再Post。Root当前测试只对自己新建的同实例Cancel，不取消原stage_coup或已有CWargoal。

## 纯adapter、collection和clock合同

`collect(call, country, date_raw, own_index, tags, capabilities, flags, process_identity=...)`通过Root注入callback读取own list/types和显式tags的公共states；不开RPC、不Post、不clock。`state/collections`保留完整活动／goals、公共类型／州及quotes，返回深拷贝。experimental capability只允许本候选离线／受控consumer准备，不代表已准入正式shared。

- create target：`{recipient, cb_type_index, state_id}`。先正常quote，再`with_quote(block, country, quote)`产生**显式新观察revision**；原block不变。不是nativecall后暗改旧capture。recipient不必是participants，但必须先有明确公共recipient baseline；缺失时拒绝，未来shared须正常补读→revision→seal→原journal重构。
- cancel target：`{recipient, handle}`。从fresh完整own snapshot查唯一实例，并用公共recipient_index核方向，句柄不通过local创建记录授权。
- `bind/payload/baseline/build_ready`严格冻结process identity、current own/date、目标方向、全before、动态quote，形成probe/Post typed命令。`receipt_ready/effect`必须消费对应**实际attempt**，Can或queueunknown不能生成效果。
- 即时create：精确新增一个目标实例、旧活动完整保持、全goals保持、实际PP扣除等于正常quote。即时cancel：只删除同instance、其他活动与全goals保持，报告实际PP delta；不要求PP退款为0、不伪造报价或冷却。
- clock：同一实际handle与完整静态task scope保持。points/progress/普通UI剩余天数和预计日期可正常变化；PP可正常变化。完整goals及其他活动身份保持，不把points0冻结成生命周期前提。取消后clock仍要求该精确handle不存在；clock效果必须附真实即时attempt及独立即时effect结果，不能靠后续不存在制造取消成功。

`resources`准备pair锁和actor PP锁；正式shared接线时应复用既有全局外交pair归一化（只对外交pair，不扩大所有资源锁），并和正常PP消费路径协调。`read_wires`只读当前own list。共享文件仍由E持有，本域没有编辑capture/query/propose/build/seal/NativeTurn/审计/CLI/CI入口。

## 证据与剩余验收

v2真实证据：`runs/full_api_20261112/resume_20261113_night/justification2_native/live_acceptance.json`，正常ITA→FIN cb1/state111报价4PP/20天；nullable日期、total/daily/points及普通UI getter正分支已验证，同小时正常取消、PP差0，无pending。

v3c host覆盖fresh既有own实例可probe取消（无local binding）、跨小时且points已变化、同日期points变化导致完整baseline失效、ambiguous pair拒绝、missing baseline拒绝、stale/非owner/正常Can/UI失败、quote变化、queueunknown不重发。纯测试覆盖显式quote revision、方向/owner隔离、process与完整baseline、create/cancel即时和clock真实receipt传递、collection深拷贝、保留exp1/2入口。

Root已完成跨小时实机Create→正常1h→fresh同实例Cancel：`runs/full_api_20261112/resume_20261113_night/justification3_cross_hour/live_acceptance.json`。ITA→SWI cb1/state3，raw60793856创建新0x248258b8c40、实际4PP；正常step1h至60793857，再fresh完整before token正常取消同handle，取消PP差0，旧stage_coup／完整goals保持，已保存完整parse、无pending。普通UI预计结束60794336→60794337而points仍0，因此预计结束不是固定截止。client读clock wrapper错误仅重读state续后处理，Create/step/cancel各一次；`clock_client_recovery.json`保留没有重Post/clock的恢复证据。

正式v4的新metadata／op／独立DLL与非participant合同见`JUSTIFICATION_V4.md`，不覆盖已载v3。长期完成、跨重启实际取消、其他CB/多州与取消冷却仍未实测；不把已有DeclareWar算覆盖。
