# 常规资源贸易 v6：跨资源选择与本国合同取消

## 接口与接线

操作名 `native_resource_trade_v6`。旧 SDK 默认、v4 正数量调整和 v5 生命周期入口不变。v6 必须由场次独立开关显式启用，不能因旧贸易开关已开而升级。

```text
resources OWN
all_candidates OWN
inspect OWN
trade_build OWN DATE RESOURCE EXPORTER QUANTITY EXPECTED_E0
trade_post  OWN DATE RESOURCE EXPORTER QUANTITY EXPECTED_E0
```

- `resources` 读取当前正常贸易页已初始化的可交易资源目录，不硬编码资源数量或编号。
- `all_candidates` 依次调用既有资源 tab 的正常回调，取得每个资源的出口方池，最后恢复原资源选择。候选缓存只作发现；正数量 build/post 仍重新 refresh → fresh gate → 原生最大值/报价/民工预算。
- v6 build/post 自动正常选择目标资源，完成或拒绝后均正常恢复原选择。恢复无法确认时返回需要核对的错误，并保留 `original_result`；不要自动重发可能已 Post 的请求。
- build 构造、校验并销毁指令，绝不入队。Post 使用正常指令队列，不直接修改资源、合同或预算。
- 期望 e0 为 `-1` 表示缺失合同，仅用于新建。零数量只取消已存在且精确匹配的本国合同。

Python SDK `NativeResourceTrade(game, operation=OPERATION_V6)` 提供 `resources`、`all_candidates` 和原有 `set_import_quantity(...,post=False)`。纯适配器为 `tools/native_trade_actions_v6.py`，共享流水线维护者须显式选择它；旧 `native_trade_actions.py` 不变。

### 适配器输入

```python
state = native_trade_actions_v6.snapshot({
    'snapshot': inspect_result,
    'candidates': all_candidates_result,
    'country': country_tag, 'paused': paused, 'played': played,
})
```

`all_candidates_result.resource_pools` 每项保持旧 candidates 形状。`resource_indices` 必须与 pool 的资源集合精确相同；有重复、缺池、跨日期/国家、未恢复展示选择或不明自动进口状态时拒绝。候选 ID 为 `RESOURCE:EXPORTER`，不会把同一出口方不同资源合并。

已加载的 build_v6a 没有新增 `resource_indices` 字段。接线可独立读取同国家同日期的 `resources`，核对每个 pool 资源与其目录完全一致后，将真实目录加入候选快照；不能根据现有 pools 反推“完整目录”。build_v6b 已原生输出该字段，贸易执行路径与 a 相同。

## 失效出口方的取消为什么不走出口候选 gate

已固定可执行文件的正常资源 tab 取消回调是 `0x1d49580`：

1. 获取当前本国贸易 manager，拒绝 automatic import。
2. 枚举 manager `+0x740/+0x74c` 的本国进口合同，按 tab `+0x20` 的资源筛选。
3. `0xd14220(contract)` 返回合同 route `+0x20` 的卖方 tag。
4. 构造 `0x16d9eb0(...,quantity=0)`，经 `0x22c4250` 入正常队列。

这条正常取消入口不检查出口方 UI 候选、不调用正数量最大值或报价。v6 不调用会批量取消的 tab 回调；它沿用既有构造/Can/队列路径，将这条正常入口限定到明确请求的**单一本国合同**。先对完整本国合同池及原生 lookup 精确匹配资源、卖方、对象和 e0，再接受零数量。取消回执为 `normal_cancel_contract_gate=true`、`fresh_normal_ui_gate=false`；正数量相反，二者均须 `normal_trade_eligibility_verified=true`。不把结构性 Can 单独当作资格。

`native_trade_actions_v6.bind` 对取消要求本国合同存在，不要求卖方仍在可用候选中。build/effect 同时检查上述路由字段、展示恢复、准确身份及 e0。效果由独立完整合同目录判定：目标取消后缺失，其他所有合同的三项经济 raw 值保持；队列接受本身不等于生效。

## 已有证据与剩余条件

2026-11-13 私有游戏，date raw `60793823`：

- 正常资源目录 `[1,2,3,4,5,6,7]`，7 个 pool 各 439 个出口方行；查询后原选择 7 恢复。
- 非原选择资源 6（chromium）、exporter 48（JAP）：请求24→16→24；build native maximum=28，native CIC3→2→3，完整其他合同保持通过。出口方身份来自 native literal registry 与 control roundtrip，不按编号猜国家。
- 非原选择资源 2、GER：新建 8→取消；四个阶段 build 无 Post、Post 后独立完整目录效果及展示恢复通过，最终完整经济目录恢复。
- 非原选择资源 4 的初次数量 16 被 fresh native maximum 正常拒绝，未 Post，展示仍恢复。缓存行数值不能替代原生最大值计算。

原始及汇总：`runs/full_api_20261112/continuous_20261113/trade_v6/`，包括 `live_acceptance.json`、各阶段 build/post/after/presentation/save，以及 `requests/`。匹配保存 date1939.12.7.24 中 ITA chromium imported22.11336→14.74224→22.11336，符合请求24→16→24与约0.92139运输效率；请求量不能写成已交付量。未额外解析 JAP 镜像出口记录，CIC3→2→3 的此处证据是 native 全字段。当前 fixture 没有真实失效出口方合同；失效卖方路径有正常 PE 路由证据与 actual-sidecar host 的“UI 行缺失、fresh gate 拒绝、own contract 存在”验证，还没有该状态的真实游戏效果证据。运输船费用仍为 unknown。

离线源证据：`trade_lifecycle/resource_v6_cancel_route.txt`、`resource_v6_constructor_callers.txt`、`resource_v6_pins.json`（29 个 literal pin 均与当前 PE 匹配）。无需访问游戏进程。

## 构建与验证

```powershell
./native/iron_bridge/build-resource-trade-exp.ps1 -InterfaceVersion 6 -OutputDirectory <全新目录>
python -m unittest discover -s tools -p test_native_trade_actions_v6.py -v
```

构建拒绝覆盖已有 DLL。v6 actual-sidecar host 覆盖跨资源正常选择/恢复、完整 pool、build 不入队、UI 行缺失的取消、陈旧 e0/自动进口拒绝、正常取消后新建及展示恢复失败。新增纯适配器/SDK 6 项测试、旧 wrapper 7 项、旧 adapter 5 项通过；更新后的源分别构建 v4、v5，旧 actual-sidecar host 通过。

独立禁用 v6 时应保持旧采集和旧玩家合同；v6 实局两阶段玩家流水线接线由共享入口维护者完成并单独记录验收。
