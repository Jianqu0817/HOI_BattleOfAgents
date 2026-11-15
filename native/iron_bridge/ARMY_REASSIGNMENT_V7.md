# 已有 army 成员分配：正式 v7

正式入口 `native_army_reassignment_v7`；DLL：`runs/full_api_20261112/army_organization/build_reassignment_v7/iron_army_reassignment_v7.dll`。此版本只将已实机验收的exp6成员分配路径晋升metadata，不组合create、Delete或层级发现。exp6/v5已加载产物保持冻结，正式create v4不变。

## 完成依据与范围

`live_v6/reassign.json` 记录Root在私有副本日期60793797的正常命令验收：3943从army1664→1663，target2→3/source2→1；其余单位、army成员及theatre均不变。随后通过正常命令恢复3943→1664。已直接核对恢复后整份snapshot与before相等：73unit/3个division-derived非空army完全还原。保存ack为 `IRON_army_reassign_v6_restored.hoi4`，存档的独立结构比较由Root负责。

状态为ready/abi_confirmed/live_validated/reassign_existing_army_members=true，experimental=false；动作仍是COrderAssign ctor18c7860、Can18de970、正常Post22c4250、同一order_id0/flagfalse及完整guard/readback。build/队列accepted不替代每条请求effect_verified。

**inventory仍仅division-derived非空army**，不能发现空组、子组或确认整个theatre结构未变。旧v5接受的错误语义Post是否留下隐藏对象，待Root比较完整theatre/save结构；本次73unit/3army恢复不能冒充全世界回滚。

Delete、撤出编组、完整theatre/空组发现、armygroup层级和指挥官操作均未在v7开放。v7对Delete wire在构造前明确拒绝。

## 调用与构建

Python显式 `operation=OPERATION_V7`；原reassign默认exp6、原list/create默认和v4合同不改。原wire与fresh target/oldparent/fullmember guards保持，见 `ARMY_ORGANIZATION_EXP_V6.md`。仍默认build-only，construct_only=False才Post。

```powershell
./native/iron_bridge/build-army-reassignment-v7.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest discover -s tools -p test_native_army_organization.py -v
```

默认先真实PE15literalpins，另运行actual included-sidecar host；Python11tests通过。`-OfflineBuild`仅跳构建前PE文件校验，用于CI编译+fakehost；DLL运行时hash和pins始终强制，无test-marker旁路。脚本拒绝覆盖已有DLL/host。

Root接手新flag/动作共享玩家接线；不重复exp6接受/恢复的相同写验收。后续撤出、Delete或完整inventory采用独立新版本，不改已加载v7。
