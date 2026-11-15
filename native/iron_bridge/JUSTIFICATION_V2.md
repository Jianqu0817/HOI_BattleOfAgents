# H：正当化创建／同实例取消 — corrected experiment v2

## 可消费产物与当前验收

- op：`native_justification_exp_v2`
- DLL：`runs/full_api_20261112/justification/build-v2b/iron_justification_v2.dll`
- SDK：`tools/native_justification_v2.py`（显式导入；旧SDK默认仍为exp_v1）
- 构建：`native/iron_bridge/build-justification-v2.ps1 -OutputDirectory <fresh-directory>`
- actual-sidecar host／24个实际PE literal pins：`runs/full_api_20261112/justification/build_v2b.log`
- SDK测试：`python -m unittest discover -s tools -p "test_native_justification*.py" -v`，v1三项＋v2三项通过。

只用build-v2b。早期未发布build-v2的op/metadata过早采用正式命名，已弃用但不覆盖。v2b为新独立basename，不修改已载v1或其他外交模块。

v2 status明确`ready=false`、`abi_ready=true`、`experimental=true`、`live_effect_verified=false`、`base_create_cancel_live_validated=true`、`corrected_date_readback_live_validated=false`。普通创建／取消路线由v1真验；Root随后独立完成v2正常创建／nullable日期及普通UI getter正分支／取消实机闭环。冻结DLL元数据仍保持构建时false；实际验收记录见下文，不改已载二进制。

## 用费用／点数描述进度，不猜日期

v1新任务读出两个919791264的反证已通过ctor、serializer和Root精确0x90读取／保存闭合：它是全局`0x30feb38`存储的unset sentinel（`0x36d2e6a0`），不是日期。没有必要继续保留或重复读取唯一live样本。

| v2字段 | 意义／来源 |
|---|---|
| `total_cost_raw` | +0x18，serializer token0x3405，活动总成本 |
| `daily_cost_raw` | +0x20，token0x3406，每日活动成本 |
| `points_raw` | +0x28，token0x31de，活动已积累点数 |
| `pay_upfront` | +0x60，token0x364b，是否预付 |
| `threat_raw` | +0x88，固定点；实机399096对应保存3.99096 |
| `start_storage_guard_raw` | +0x38原值，仅精确实例取消guard；不能解释成必有日期 |
| `end_storage_raw` | +0x50原值 |
| `start_date_raw` | +0x38不是sentinel时为存储日期，否则null |
| `end_date_override_raw` | +0x50不是sentinel时为存储覆盖日期，否则null |
| `progress_fraction_raw` | 普通getter0xb2cbc0，固定点比例 |
| `ui_remaining_days` | 普通getter0xb2adb0，当场剩余天数估计 |
| `ui_estimated_end_date_raw` | 普通getter0xb2a930：显式end override，或当前日期＋剩余天数估计 |

活动cost/points/threat与比例scale均为100000；20活动成本不是20PP，实际PP报价独立由普通外交quote得到。getter在total_cost/daily_cost为正时调用，否则估计字段null，不填0。`date_semantics`明确这些是可空存储及当场引擎估计，不是长期完成实测。

正常base serializer0xb2f950遇sentinel跳过start/end（token0x28e0/0x28e1）；Root保存同样没有日期字段。新任务实际total20/daily1/points0与普通20天报价一致，但不能据此捏造start日期或宣称已验证20天完成。

## Root最小新模块读取路径

只需fresh load一次本DLL并核身份后`status`和`list DATE ACTOR`；Root保持paused、精确current actor、PID/creation绑定。当前已经取消的新任务不应再出现，可核旧活动／goals与PP。Root已对独立FIN目标完成新reader正分支，不重复同输入验证。

```python
import native_justification_v2 as j
s = j.status(game)
r = j.list_tasks(game, fresh_date_raw, actor)
# 原始SDK返回wrapper；任务行在 r['snapshot']['tasks']。
```

其余types/states/quote/probe/post接口与实验v1相同。创建报价、正常GUI eligibility、Can、queue全部沿用已证明的正常路线，不直调effect或setter。新模块只能取消自己在同一生命周期成功Post创建并独立读回的新任务；不继承v1 local binding，不可拿v1已取消句柄再试。

v2取消SDK使用`start_storage_guard_raw`，即使`start_date_raw=null`也保留实际guard；wire位置名称为START_STORAGE_GUARD，其余精确date/actor/recipient/handle/cb/state/PP guard保持。未知queue／已Post不重发；费用／冷却不填伪0。纯effect验证仍核精确新增／删除实例、旧活动身份、完整CWargoal与实际PP。

## 已有实机证据与剩余工作

v1真实创建／取消证据：`runs/full_api_20261112/resume_20261113_night/justification1_native/`（详见`JUSTIFICATION_EXP_V1.md`）。ITA→SWI cb1/state3；报价4PP，实际扣4PP；正常取消仅删新任务，PP差0，旧任务和CWargoal保持。该证据证明原正常action闭环。v2独立实机证据为`runs/full_api_20261112/resume_20261113_night/justification2_native/live_acceptance.json`：ITA→FIN cb1/state111，正常报价4PP／20天；新任务0x248258b9aa0的start/end为null、storage919791264、total2000000/daily100000/points0/progress0，普通UI剩余20天、估计结束60794335（60793855＋480小时）。正常取消同实例、PP实测差0，旧活动和goals保持，无pending cleanup。

v2 host覆盖普通action／quote／UI／Can／queue、guard与unknown不重发，加入sentinel→null日期和普通getter输出；纯SDK新增nullable日期仍使用存储guard、精确raw布局／owner反例、v1默认入口不变。

v2未提供正式adapter／frozen collection；这些纯合同已在v3候选准备，shared接线尚未授权。长期进度、完成、取消冷却未知。v2同小时闭环已经完成；新合同见`JUSTIFICATION_V3.md`，跨小时实局验证由Root执行后再推进，不能将build-only、估计或既有declareWar当正当化验收。
