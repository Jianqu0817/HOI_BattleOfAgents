# H2 最小共享接线方案（只读调查，等待 Root 写权）

首选：将 H2 作为独立 domain adapter 接入现有 v6 proposal→revision→seal→NativeTurn→audit 链；复用现有 fixture 的正常选国 helper 和capture/save流程，不合并或改写冻结的send/reply后端。以下为本次读取当前代码后的方案，尚未编辑任何共享文件。

## 已消费的新实证

- `runs/full_api_20261112/resume_20261113_night/modules_smoke/native_military_access_revoke_v2.json`：Root已载新DLL且status ready/abi/live/normal queue全部true。
- `access_revoke_native/saved_effect.json`：独立同日save证明FIN→ITA军事通行权消失，SWI→ITA start1939.12.6.21仍在。
- 最新同日matching save/cache取 `access_revoke_native/save.json`，不硬编码旧日期或旧句柄。该证据是H底层效果与保留样本，不替代下面的正式玩家链。

## 新增一个 domain，不改变旧契约

固定名：block=`military_access_revoke_native`，flag=`native_military_access_revoke`，collection=`native_military_access_revoke`，kind=`diplomacy.access.renounce`，op=`native_military_access_revoke_v2`。target只有recipient。成本／冷却null/unknown。

### 采集、查询、提议与精确密封

1. `native_capture.py::capture`：加false默认flag、bool校验和单独v2 status读取；在已切本国的采集循环调用H `collect(..., process_identity={pid,creation_time})`。仅tag集合的双边关系库存，保留原始read wrapper；不借读private inbox。
2. `native_information.py`：collections分支并入H `collections`，查询目录/描述展示“放弃本国进入对方的许可”，不描述成“撤回授予对方”；runtime摘要加独立flag/kind。`native_capabilities.py`对应本block的单独ready/action元数据。`model_trial.py`暴露该collection与 `{recipient}` proposal形状，不塞主机维护纪律。
3. `native_observation.py`：本block深拷贝与state检查、菜单仅在block+flag存在时开放；资源用H.resources；精确密封从冻结block重做bind并要求args逐字段相同；转plan仅开启本flag。merge/rebuild的非Post回执分支用H.build_ready。
4. `native_proposals.py`：PROPOSALS加入H、冻结snapshot block等值检查；proposal分支check_process→bind→resources→正常probe；`_invoke_build`走H.payload。接受build结果用H.build_ready，**跳过仅对此H action不适用的通用constructed_verified/posted字段检查**；不修改原始receipt。
5. `native_proposal_audit.py`现有Replay已有PID/creation绑定与精确(op,payload,request_id)原journal重建，优先不改；上述proposal路径接通后，用新H链证明重建通过。配置级 `verify_native_campaign.py`增加该block==原snapshot与flag开启必存在检查。

### NativeTurn：实际回执一路进入effect和clock

6. `native_turn.py`：FIELDS/flag白名单、payload分发、process preflight/status、date guard、observe/check_baseline都加H分支。observe返回 `{process_identity,actor,recipient,snapshot}`，其中snapshot来自fresh read_result["snapshot"]，process identity来自当前game而非从action照抄。read前check_process。
7. H回执没有 `posted` 或 `constructed_verified`，只有 `post_attempted`。当前以下通用检查都会错误拒绝H，必须加H-specific分支：proposal接受、revision merge、NativeTurn preflight、execute queue确认、`verify_native_campaign.audit_native_posts`，以及若启用回放恢复的queue确认路径。用H.receipt_ready，不给receipt伪补字段，也不变更v2DLL。
8. 即时effect调用：`H.effect(kind, frozen_args, observed, before=before, attempt=receipt)`。`NativeTurn.effect(..., receipt=...)`的H分支将receipt映射到attempt；execute_actions的调用点将H纳入receipt参数传递。
9. action_effect事实新增 `access_revoke_before`、`access_revoke_after`、`access_revoke_post_receipt`，verified_field=`target_relation_object_all_index_memberships_removed`，cost/cooldown=null。已有generic effect/status适配即可输出applied/full；不使用send专属submitted/unknown。
10. final_observations：由唯一对应(action_id,country)的原action_effect取真实post receipt，明确传给H.effect(after_clock=True)。不能使用无receipt的通用首算结果充当验收；没有唯一原事件则false并留缺口，不合成Post证据。
11. `verify_native_campaign.py`：generic即时和clock effect重算分支传H真实receipt。再按journal重建精确post、前后fresh read：baseline before等于冻结before；post ack等于effect事件保留的receipt；after读与observed逐字段一致；重算双索引删除与其他库存保持；clock后用同一ack与新的read重算。`audit_native_posts`使用H.receipt_ready。原send/reply审计保持原语义。

### pair锁要真正跨国家一致

H.resources已与send/reply返回同样的 `('diplomacy.access.pair','/'.join(sorted((actor,recipient))))`。

当前 `native_turn.validate_plan`对外交资源再加tag前缀，因此SWI和ITA的同pair动作不会碰撞。这是本次跨owner动作会暴露的真实缺口。最小修复是：仅对外交send/reply/H的pair资源使用全局key（不加tag），其他domain保留原tag前缀；proposal本国资源和sealed资源也保持同一pair名称。加反例：SWI renounce→ITA 与ITA针对SWI的send/reply在同plan应冲突；不同pair允许。不要把所有资源统一全局化。

## SWI不在原GER/ITA参赛集合：fixture怎样接续

新独立fixture文件建议 `tools/native_military_access_revoke_acceptance.py`，复制已成熟的air/army fixture生命周期而不复制其domain资格。参数仍proposal/output/matching-save/parsed-cache/save-dir/participants/pid/step-hours/execute，默认dry fixture-only，只有Root执行live。

proposal：`{"country":"SWI","type":"diplomacy.access.renounce","args":{"recipient":"ITA"}}`，participants显式 `SWI,ITA`。这只是本次独立验收集合，不改节目参赛国，不把GER硬塞进capture。当前ITA包含在participants，满足capture必须包含当前受控国；新save/cache已有SWI，满足matching military state来源。

### AI prepare必须在capture之前

`native_capture.capture`在初始controls读取处就要求每个参与国ai_enabled=false。NativeTurn.preflight后面的自动disable来不及解决首次capture。因此Root需要：

1. fresh country_status分别读ITA、SWI，记录原AI与暂停日期和当前controller；只在SWI确为AIon时正常 `game.set_ai('SWI', True, False, request_id=...)`，再读回。ITA保持原off，GER不入participants也不变AI，global AI不动。
2. 完成上述prepare后才capture(tags=['SWI','ITA'])。capture原有finally恢复初始ITA；proposal build复用 `native_acceptance_control.build_player_target`，正常选SWI构造后恢复ITA，不为选国顺带切AI。
3. 走query→人工fixture proposal（provider_calls=0）→build→revision→exact seal→NativeTurn。执行只出现SWI→ITA正常Post一次。双方完整库存读回、1小时clock、保存、after capture和proposal/execution audit都按同一显式participants集合。
4. AIoff保持到after capture及审计完成，因为这些路径也要求AIoff。随后Root正常恢复**原来被临时改变的SWI AI**，再读回；ITA维持原off，controller恢复ITA。将prepare/restore receipts单独写进报告。恢复后若需交接当前唯一matching save/cache，正常另存最终状态，不能把先前AIoff的save称为恢复后存档。
5. 失败也保留prepare和原Post/journals；先fresh读取controller/AI再决定恢复。NativeTurn在unknown时明确不自动切国／恢复／推进，不允许fixture finally盲切国或盲重发set_ai。Root负责有证据的正常恢复；未知Post绝不重做动作/clock。

原生请求unknown后的重试策略不变。fixture后处理失败只续capture/适配/审计，复用已持久native_result，不重跑成功Post或clock。只有取得共享接口写权并接通后才实现此fixture，不提前建一个不能执行的壳。

## 接线验收最小集合

- H专域9项既有纯测试继续有效。
- 新完整fake玩家链：query→proposal/build→revision→seal→execute→双镜像effect→clock/save→adapt_result→proposal原journal重建和execution audit。
- 必测反例：flagfalse没有probe/Post、exact反向不成立、PID/creation变化、stale/handle/start/baseline变化、GUI/Can拒绝、unknown Post不重放、只消一镜像/误删其他协议、缺少或替换原receipt、同pair跨国冲突。
- fixture fake控制用SWI初始AIon、ITAoff、GERoff，证明prepare先于capture且只恢复SWI，原controllerITA；dry-run不连接游戏。
- 真实Root样本保留SWI→ITA，完整链成功后补独立save方向核验。无需再造新许可来刷原生已通过的effect。

当前owner：E仍为共享唯一writer；H仅交此方案和本域文件，等待Root明确共享写权后再实施。

## 实施接续

Root后续已授予H共享唯一写权，以上链路已完成并通过15项H测试、132项受影响回归；正式入口与恢复命令见 `MILITARY_ACCESS_REVOKE_V2.md`。H交付后共享写权交回Root，下一步为Root真实SWI→ITA一phase；不再以本文前述E唯一writer的历史状态安排写入。

## 非participants目标实际补齐

原方案第3/后续capture范围的缺口现已接通：`supplement_wires`(v5公开identity+H2 pair)→`renounce_target_baseline`→新block build→明确修订→seal原capture+补读重构；原journal replay及fixture ID收集已接通。capture可按本国Post来源own_target_index继续读历史非参与目标，其他国不见；default flagfalse不读新backend。新的非参与者fullfake正例/拒例通过，实机正例尚未验证。具体当前范围、v5仅新usage依赖和Root无许可proposal-only拒例CLI见V2文档末节。
