# H：放弃自有军事通行权（独立实验 v1）

动作 `renounce_own_military_access`：actor 放弃进入 recipient 的许可。它不撤回 actor 授予 recipient 的许可，不重做发送／接受，也不处理其他外交动作。

## Root 可立即消费

- operation：`native_military_access_revoke_exp_v1`
- DLL：`runs/full_api_20261112/military_access_revoke/build-v1/iron_military_access_revoke_v1.dll`
- SDK：`tools/native_military_access_revoke.py`
- `status`
- `read_access DATE ACTOR RECIPIENT`
- `probe_revoke DATE ACTOR RECIPIENT 0xRELATION_HANDLE RELATION_START_DATE_RAW`
- `post_revoke DATE ACTOR RECIPIENT 0xRELATION_HANDLE RELATION_START_DATE_RAW`

Root 先在当前独立 clone 读新库存。原生 read 返回 `{ok, kind, snapshot}`；保持该返回合同。纯 helper 明确传 `read_result["snapshot"]`，即 `exact_relation(read_result["snapshot"])`，`verify_effect(before_result["snapshot"], after_result["snapshot"], attempt_result)`。`exact_relation(snapshot)` 只选 **actor-owned、first=actor、second=recipient、vtable_rva=0x29dcd88** 的唯一一行。read 允许当前 pair 任一方；probe/Post 仅当前 actor，且必须暂停、日期完全一致。Post 前再次逐字段比较双方当前库存。handle 是进程内地址，Root 必须绑定同一 PID/creation_time；重启／重载后重新读取，不复用旧 handle。

SDK 的 `post_revoke(..., request_id=...)` 要求显式持久请求 ID。模块在调用 Post 前记住关系 handle，队列返回 false 或结果未知均禁止对该 handle 自动重发。不要通过重载 DLL 清除保护重试；先独立读回和调查。

v1 冻结metadata仍为 `status.ready=false`、`live_effect_verified=false`。Root后续已完成 FIN→ITA 实效验收，正式晋升见 `MILITARY_ACCESS_REVOKE_V2.md`，不回写已载v1。Post 只返回 queue acceptance，`effect_verified=false`。正常 Post 后用同日双方库存和 `verify_effect(before, after, attempt)` 验证：目标关系对象的全部双索引镜像均消失，不同 handle 的反向通行权和其他双边关系行完全不变。对象 identity 为 handle/vtable_rva/first_index/second_index/start_date_raw；owner_index 只是该对象在哪个国家索引中的成员身份。只消失一份镜像不算生效。费用／冷却为 null，未测得长度；不宣称免费。日期单位为 native packed hour；relation start 读取 base relation+0x20，不解读为等待时间。

## 固定 PE 的正常路线证据

源为本机 Windows `hoi4.exe` build `6ae9f874_35ea878`，只作离线 PE 读取，无进程访问。复用冻结 v5 的 context/TAG/正常 command ownership 路径，新增撤销输入和精确库存保护。

1. `CDiplomacyActionItem` RTTI 位于 0x33762e0，vtable 0x2ad1f08，构造函数 0x1d0afa0。其更新分支 0x1d13cf3 比较 type 0x2934；0x1d13dc7 查 0x2fc8 的 recipient 端，随后查 0x2934 的 actor 端（正常关系查询 0xd861e0）。任一已有许可分支到 0x1d13e39，将该 GUI 自有 action+0x72 写 0；没有则在 0x1d13d8d 写 1。
2. GUI 0x1d1406d..0x1d14083 调 action vf+0x138。军事通行权该槽为 0x11bd630，新的模块也调用它；公共 eligibility 0x11c22b0 最终转 vf+0x1e0=0x11c35c0。两者都必须通过。
3. 正常 `CMilitaryAccessAction` ctor 0x1181a30、size 0x78、type 0x2934、vtable 0x2a08060。ctor 初始化 action+0x72=1、status+0x68=0、direction+0x10=0。模块核对 vtable/type/双份端点/date/status/direction 后，只将**新构 action** 的正常输入 flag+0x72 设 0，保留 status0/direction0。
4. 正常 `CDiplomaticActionCommand` ctor 0x1180ee0、size0x30、vtable0x2a073c8；Can 0x11c2420；正常 queue Post 0x22c4250(flag0)。不直调 handler、effect 或 relation setter。
5. 引擎正常 effect 的 0x1189a9d..0x1189aaf 对 status0、vf+d0（读取+0x72）为0的对象启用即时 effect。0x1189f65 对+0x72为0跳0x118a2dc；direction0 经0x118a330、0xd7aac0精确查关系，0x118a37e 调0xd81b00删除。+0x72为1则走0xd80800创建路线。这里只用于离线验证语义，模块不调用这些 effect 地址。
6. `0x13808c0` 同样构造 type2934 并在0x1380e5d设+0x72=0，但其下游0x1380530是 AI 候选评分／克隆路线，不当作 GUI 证据。

## 离线验收

构建：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File native/iron_bridge/build-military-access-revoke-v1.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest discover -s tools -p test_native_military_access_revoke.py -v
```

真实固定 PE 的 16 项 literal pins 全通过；DLL 自身仍验证 executable identity 和 pins。脚本拒绝覆盖已有 DLL/host。`-OfflineBuild` 只跳过构建机本地 PE 文件验证，不关闭运行时 pins。

实际 included-sidecar fake host 验证 normal ctor/cancellation flag/command/Post、对象释放、精确 handle、reverse-only 不成立、stale、非 owner、GUI false、Can false、fresh relation start 变化阻止 Post、queue false 后不重发、Post 本身不改关系。新增 fresh guard host 在 `runs/full_api_20261112/military_access_revoke/build-v1-freshguard/`，构建日志 `build_v1_freshguard.log`。其 sidecar 与首份 DLL 源码相同，未覆盖旧文件。

SDK 五项纯测试覆盖 typed payload、显式请求 ID、精确删除、未生效／反向／其他协议变化／stale／不完整库存／非 owner／同向新关系替换不算删除。`verify_effect` 不单凭 queue receipt 记 effect；独立读回与 PID绑定由 Root 完成。

当前后续依赖：Root 已完成独立clone底层实效验收；正式v2纯adapter已交付，仍待Root分配共享正式玩家接线。禁止用取消后新起始日的重新许可冒充旧约恢复。

## 2026-11-13 双索引读回修正

Root 的 `runs/full_api_20261112/resume_20261113_night/access_revoke_native/FIN_ITA_initial.json` 实际 read 显示 FIN→ITA 同一对象同时列在 FIN、ITA 自有集合：handle/vtable/first28/second16/start60793813 完全相同，只有 owner_index 分别为28、16。这是一个协议的两份索引成员，不是两份协议。SDK effect 比较据此消除该对象完整 identity 的所有镜像；仅删除一行会拒绝，其他不同对象必须原样保留。测试保留这份真实 before 的字面 fixture，构造两份索引同消失／只消一份／identity不同／不同handle反向及其他协议的对照。该修正不改变已载 DLL、原始 read wrapper 或 native ABI；实效仍由 Root fresh actor Post 后核验。
