# 指挥官16读取／17正常Can预检接续

## 真实字段和读范围

Windows CCountry+ff0→CCountryCharacters（vt2a06b48）+10 status数组，stride16，包含本国CCharacter（vt29fb0d0/handle+8/owner+68）。角色智能指针是 **CCharacter+a8**，由正常角色生成10298f6→1029905和getter1023b20确认，不是旧HLT/mac的+c0。CArmyLeader vt29d2648，+f48反绑character完整handle，+120本国tag，+1048当前assigned group handle；group普通/ArmyGroup+88指向commander，正常getter34c290。

首次15误选manager+28数组，Root实际唯一对象owner0且无army role，严格owner门禁正确拒绝，未进入quote。失败与VM对照保留于continuous_20261113/native_reads/{requests/commanders15_ITA-01.json,commander15_identity_diag.json}；旧15冻结，不通过放宽owner或按中文名字补救。

新16仅修正status source+10：`build_commanders_read_exp_v16/iron_army_commanders_read_exp_v16.dll`，op `native_army_commanders_read_exp_v16`，status/list TAG。Root ITA实际46leaders/3groups，raw60793820，CP14200000；证据native_reads/commanders16_ITA.json。GER在当前playedITA时正确拒绝，没有切国。角色status_visible字段仅为原status的flag，**不决定commander可分配性**；列表availability_known=false。

## 正常quote与Can分开

Execute18db330经c4b460绑定，再调用c6ad70读国家modifier分支249/24a的费用；2574ba0明确取负，7179b0将signed delta加到country+1f0并正常clamp。本国CP费用字段有真实getter依据，16的quote仍是preassignment观测，未据quote0推断可任命／执行免费。

17：`build_commanders_probe_exp_v17_final/iron_army_commanders_probe_exp_v17.dll`，op `native_army_commanders_probe_exp_v17`。只读list沿用16；仅增加正常ctor/Can/析构probe，没有Post入口：

```text
probe_assignment DATE TAG GROUP_HANDLE EXPECTED_OLD_LEADER NEW_LEADER EXPECTED_CP
```

null为0x0。完整本国registered group、own role绑定、原commander、CP和日期均核对；真实GUI1ae8c52分配0x40、ctor18cb980(this,newleader*,group*,flag0)，Can18e0540，析构e22190；检查命令+28/+30/+38，再核前后整个list精确相同。候选必须own army role（显式vt门禁），不能把海军/其他角色指针送给army quote。返回constructed_verified/can_execute/probe_snapshot_unchanged/preassignment_quote_raw及execution_fee_verified=false。

实际PE26pins与included host覆盖own绑定、quote、正常Remove构造/Can、Canfalse、不Post和foreign/backlink拒绝，build_commanders_probe_v17_final.log。Root先以fresh date/cp、一个真实own group和新leader做预检；该Can结果决定可实测样本。后续正常任免Post需新op/DLL及完整CP费用守卫和独立所有leader/group效果，不对17改行为。

静态证据：commander_role_binding_20261113.txt、commander_getters_20261113.txt、commander_binding_exec_20261113.txt。HLT仅参考对象概念，Windows字段单独复核；leaf未访问真实process/VM/RPC。
