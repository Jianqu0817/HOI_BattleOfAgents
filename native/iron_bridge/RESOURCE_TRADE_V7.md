# 常规资源贸易正式 v7

v7 在不替换 v4/v5 入口的前提下，提供完整的已初始化资源目录、逐资源正常出口方发现、跨资源调整/新建/取消，以及正常本国合同取消路线。详细 wire、门禁、PE 来源、展示恢复及失败处理见 [v6 机制说明](RESOURCE_TRADE_V6.md)。

## 接入

- DLL：`runs/full_api_20261112/continuous_20261113/trade_lifecycle/build_v7b/iron_resource_trade_v7.dll`
- operation：`native_resource_trade_v7`
- SDK：`NativeResourceTrade(game,operation=OPERATION_V7)`
- 玩家纯适配器：`tools/native_trade_actions_v7.py`，复用 v6 规则并绑定正式 v7 operation。
- 默认旧开关不得隐式切到 v7。共享入口以独立 opt-in 选择正式适配器；旧 v4 调整与 v5 生命周期合同继续有效。

```python
catalog = api.resources(own, request_id='trade.resources')
pools = api.all_candidates(own, request_id='trade.pools')
# all_candidates 原生返回 resource_indices；适配器验证它与 resource_pools 精确一致。
api.set_import_quantity(own, date_raw, resource_index, exporter_index,
                        quantity, previous_e0_raw, request_id='trade.build')
```

取消回执 `quote_source=normal_zero_quantity_cancel` 的0费用来自正常零数量取消语义，不是正数量 quote getter 实测；该路由未读民工预算，`available_factories_native=null`。正数量的 `quote_source=native_normal_trade_quote`。

build 永不 Post；post 必须显式 `post=True`。所有动作保留真实日期、当前本国 native index、精确 e0 和完整经济目录的效果核对，正常恢复原资源展示。候选 IDs 为 `RESOURCE:EXPORTER`。失效出口方取消不需要卖方仍出现在 UI 池中，但必须精确匹配完整本国合同池，走正常零数量指令。

## 验收依据

正式状态基于私有游戏 v6a 的同一贸易指令路径，新增的是独立 v7 注册名和 all_candidates 的显式资源目录。v7 没有修改门禁、构造、Can、入队或效果规则。

`runs/full_api_20261112/continuous_20261113/trade_v6/live_acceptance.json`：同日 raw60793823，本国 ITA16；资源6 chromium、exporter48 JAP 请求量24→16→24（native CIC3→2→3），非选中资源2 GER 新建8→取消。四阶段均有 build 全目录不变、正常 Post、独立全合同仅目标变化、资源展示恢复7；最终完整经济目录恢复。正常目录为1..7，每资源439个候选。

匹配保存中 ITA chromium imported22.11336→14.74224→22.11336（date1939.12.7.24），与请求量及约0.92139运输效率相符；不将请求24写成已交付24。JAP 身份有 `trade_v6/exporter48_identity.json` 的 native 字面注册与 control roundtrip 证据；未额外解析其镜像出口保存记录。

当前自然 fixture 没有失效卖方合同，状态明确 `unavailable_exporter_natural_live_case_validated=false`。该分支的证据是固定 PE 中的普通取消入口和实际 sidecar host 中“UI 行缺失仍精确取消本国合同”的验证。运输船费用 unknown。

v7 29 个 literal PE pins 全匹配：`trade_lifecycle/resource_v7_pins.json`。actual-sidecar host 通过；4项专用正式适配器测试检查 operation 隔离、完整资源目录、独立合同效果、SDK 与正式状态，v6及旧wrapper/adapter测试保留。

## 玩家入口与接续

场次使用独立 `native_resource_trade_all_resources=true`，不与旧4/5 flags混用。`trade_native.backend` 冻结为正式7；提议/修订/重构按该block选adapter，密封计划显式带新flag，执行及审计按plan选backend。旧flag默认与fields均不改变。

离线整链：`python -m unittest discover -s tools -p test_trade_all_resources_execution.py -v`，覆盖跨资源quantity/create、UI卖方缺失的cancel、完整合同效果/clock、提议与执行双审计、伪造ABI回执拒绝。

真实私有clone参数化入口：

```powershell
python tools/native_trade_acceptance.py --pid PID --creation-time FILETIME --fixture configs/trade.all-resources.acceptance.example.json --output <新目录> --save-dir <clone保存目录>
```

fixture明示国家及每阶段目标，由实机owner核对当前合同后运行；没有provider调用。旧完成phase仅重新审计，缺完整回执的phase停止，不重复Post。Root独占实机RPC与最终玩家验收。
