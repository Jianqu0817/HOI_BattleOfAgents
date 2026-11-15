# 普通进攻子图37：正常front资格修复

## 候选与证据

新op `native_army_offensive_exp_v37`，DLL：`runs/full_api_20261112/army_organization/build_offensive_exp_v37/iron_army_offensive_exp_v37.dll`。36源码、build2 DLL、SDK和消费入口冻结保留；37使用独立文件，不重注册36。

Root只读证据 `runs/full_api_20261112/resume_20261113_night/F_target_probe.json`：ITA source front b3 的+70 area与邻省984、3924、3974、11901的province+d0 area完全相同；四者均land、controller18，均不在ITA theatre+18原始area数组。正常10b8620→10b8a40→d57d90在同area直接接受；只有fallback分支才使用eeed50 theatre映射。36误把fallback门无条件加到real-front分支，造成零候选。

37仅删除该额外theatre映射门。保留own source/front注册、完整暂停/date/库存、unparented ordinary army、显式全members/own assignment/c56f50、无旧child、相邻land/controller、正常10b8620精确单段、Ctor/Can及正常queue。仍不读敌军单位或修改UI selection。正常splitter最终决定可用性，不依据诊断脚本重建玩法资格。

## 正常完整效果与协议

与36准确ABI相同：正常NewFront ctor18c9840/Can18df550/Exec18d9070产生auxiliary type2、endpoint type2和arrow type1三个实例。源front.child→arrow→endpoint；源front.secondary→aux，aux.target→endpoint，endpoint.sourceAux→aux。正常Delete ctor18c89d0使用同新aux ID，删除三节点并保留原front。Delete from/to是精确source guard，不增加fullrange资格。

```
status
list TAG
targets DATE TAG GROUP PARENT_ID
build_offensive DATE TAG UNITCOUNT GROUPCOUNT GROUP PARENT_ID FRONT SECTION FROM TO MEMBER_COUNT MEMBERS... 1 TARGET_PROVINCE
post_offensive 同上
build_delete_offensive DATE TAG UNITCOUNT GROUPCOUNT GROUP PARENT_ID FRONT SECTION FROM TO MEMBER_COUNT MEMBERS... 1 TARGET_PROVINCE AUX_ID ARROW_ID ENDPOINT_ID
post_delete_offensive 同上
```

所有ID从fresh图读取；三新ID依关系定位，不假定连续。冻结全own source图（不含派生显示cache）、7/8编制、native_move全部单位/path；Create仅允许三新节点和源front的两个对应link变化。Delete精确恢复完整原图/编制/units。原source/front/几何/成员仍须匹配；不删除GER既有250/252/253。

## Root可消费入口

纯SDK `tools/native_offensive_plans_v37.py`，消费入口 `tools/native_offensive_acceptance_v37.py`；旧无后缀36入口保持原op和语义。

```
D:/conda/python.exe tools/native_offensive_acceptance_v37.py --pid CURRENT_PID --creation-time CURRENT_CREATION_TIME --country ITA --group-handle 0x67e00000035 --parent-order-id FRESH_PARENT_ID --province-id 984 --output NEW_DIRECTORY --execute
```

当前Root保留35正常创建的parent57；执行前fresh37 status/list/targets确认，不硬编码日期。984只作为已有只读正常同area候选推荐，必须仍出现在fresh targets中。fixture不注入/切国/clock/save/provider，执行fresh collect→targets→正常build→独立完整无变→单次Create Post→独立定位三ID及完整效果→同aux Delete build→独立无变→单次Delete Post→完整原图恢复。parent仍保留，Root最后用35正常删除。异步effect=false不触发重复Post；未知原Post结果保留journal停止，不自动重发或盲删。旧输出目录拒重跑。

## 当前验证

- 固定实际PE pins通过；独立37 DLL及included host编译/运行成功，日志 `runs/full_api_20261112/army_organization/build_offensive37.log`。
- host覆盖foreign connected area不在own-theatre仍通过、正常splitter不连通拒（分配前）、sea拒、异常splitter拒、显式未UI选中全members可控资格、三节点新建/同aux删除恢复及显示cache排除。
- 36与37纯SDK/消费入口共8测试通过，日志 `runs/full_api_20261112/army_organization/offensive37_sdk_consumer_tests.txt`；包含完整effects、旧child/未合格target拒、三ID定位、输出目录拒重放、未知Post不重试/自动Delete。
- 37尚待Root实际load/status/list/targets及正常Create/read/Delete。没有共享player发布；当前实验范围不含特殊两栖/空降/spearhead、多目标编辑或实际部队推进。
