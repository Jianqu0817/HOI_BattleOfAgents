# 正式3：师模板 Duplicate / unused Delete

## 能力和已消费证据

- Root 已实际完成 E2 正常 Duplicate（真实 quote=0）和新进程恢复后的正常 Delete，同日保存完整守恒通过。证据：`runs/full_api_20261112/resume_20261113_night/template_recovery/{live_acceptance,save_acceptance}.json`、原复制 `continuous_20261113/division_template_v2_live/duplicate_saved_effect.json`。
- 正式3保留同一已实证 ABI，只更新正式 metadata、独立 operation/schema，list 加 `operation/paused`，命令回执加 `operation`。底层 ctor/Can/正常队列与精确 XP 路径不改。E2 DLL、op、旧 SDK 默认与旧 schema 条件全部保留。
- 正式 DLL：`runs/full_api_20261112/resume_20261113_night/division_template_v3_offline/build1/iron_division_template_v3.dll`。Root 已在新进程只加载一次并 status/list smoke，通过15模板；证据 `resume_20261113_night/modules_smoke/{native_division_template_v3,template3_list}.json`。该 DLL 已冻结，不覆盖。
- `native_division_template_v3`；schema `iron.native-division-template.v3`。固定 PE identity、26 literal witnesses 与 included-sidecar host 22 检查通过。
- 自然正费用样本未验。metadata `positive_cost_quote_live_validated=false` 如实保留；没有“仅零费用”资格门。任意正常 quote 均精确绑定并按实际转换检查；Delete 不退款。

底层对象身份、独立 designer model、中文默认名称、价格与 XP ABI 详见 `DIVISION_TEMPLATE_V2.md`。正式3不新增 Edit、Rename、征募、部署或模板库存改值。

## 纯 adapter 接口

`tools/native_division_template_actions.py`：

```python
MODULE = 'division_templates'
FLAG = 'native_division_templates'   # 独立默认关闭
BLOCK = 'division_templates_native'
DUPLICATE = 'division_template.duplicate'
DELETE = 'division_template.delete'
PROPOSALS = {kind: {'template_handle'} for kind in (DUPLICATE, DELETE)}
```

冻结 block 包含：`enabled`、`capabilities`、`state`（v3 native list）、`saved`（`saved_ledger(parsed,tag)`）、`saved_date_raw`。保存来源必须走已有同日期匹配解析入口；原 native raw4727332 与 saved47.27331 都保留，分别精确恢复Q15，不能改写为同一个小数表示。

- `collect(call,tag,date_raw,parsed)`：调用一次 list，复制已经存在的匹配 parsed 的本国 ledger；不再次解析文件、不读其他国家、不调用模型。
- `state(block,tag,date_raw)`：核完整 native pool、保存模板/全部单位数量和精确 XP。同一固定版本的 CReferencedDivisionTemplate 引用高/低32为保存 `(id,type)`；逐一与完整保存身份、名称见证及每个模板全部单位链接计数交叉核对。目标始终按 handle 和该已核 identity 映射，不按名字猜；重名模板仍可使用。
- `collections(...)`：返回 `native_division_templates`。每行 `id=template_handle`，提供正常 Delete gate、两种单位引用数和 native source。没有 quote 的 `duplicate_xp_cost_raw=None`，不是0；保存的组成/优先级仍复用 `country_systems.division_templates`，不另造缓存层。
- `quote_payload(tag,kind,target,block,date_raw)`：正常 build-only 请求，无任何 Post。
- `bind(kind,target,block,tag,date_raw,quote)`：绑定上述真实 quote；候选参数含完整 frozen `before`、真实 `quote`、日期和唯一目标 handle。
- `payload(tag,kind,args,build=True/False)`：生成正式3 build/Post；只有 Duplicate Post 才添加真实 exact XP quote。没有用“应当免费”替代报价。
- `build_ready(receipt,kind,args)`：第二次正常 build 必须仍匹配 quote 的目标、费用、XP和默认名称。
- `baseline(...)`：同日期完整 native/save baseline，不仅比较模板 count。
- `resources(...)`：同一模板子系统与 army XP 互斥，避免同一轮独立修改互相破坏 baseline。
- `impact/effect(...)`：独立 native delta + 完整同日保存原模板、全部单位模板链接/装备/人力、库存、MP状态、征募和精确 Q15 费用。Duplicate 的 native 与保存新增 identity 必须互相吻合。Delete 必须只消失同一目标；没有退 XP。
- `created_template(args,current)`：从实际独立 inventory 差找新增 handle；不预测ID。
- 时钟后 `effect(...,after_clock=True,created_handle=<本phase已证新ID>)`：追踪同一实例，原模板名称/owner不变；不把日增 XP、正常战争伤亡或单位数量变化当作模板操作。精确军需/XP守恒在 clock 前同日保存验收，不能用 clock 后较宽检查替代。

### 玩家链的 quote / build 顺序

沿现有 advisor 的按需报价做法，不给每次 capture 增加15次构造：

1. 模型只提出 `{template_handle}`。
2. builder 对该目标调用一次 `quote_payload` 返回的正常 build；保存 quote receipt。
3. `bind(...,quote)` 后生成候选；沿既有 builder 再做正常 build，以 `build_ready(...,args)` 核冻结费用与源条件。
4. 已确认 revision/seal 后 NativeTurn 正常 Post，取得独立 native list 与同日匹配 save ledger，`impact` 完整验收。
5. 每phase按已有入口推进/保存及两审计。Duplicate phase记录实际新ID，下一phase fresh capture 再选择该新unused模板正常 Delete，不使用历史1104。

所有 live 调用、切国、时钟、保存由 Root 或共享既有执行器完成。adapter 是纯函数，不拿 PID、不注入、不启动游戏。

## 检查与尚待完成

- `python -m unittest discover -s tools -p "test_native_division_template*.py" -v`：19项通过（旧SDK9、正式adapter10）。
- 正式 adapter fixture：`tools/fixtures/native_division_template_v3.json`，来自 Root 实际 E2 native/同日保存与跨进程恢复删除；仅 metadata 按正式3等价契约投影，不冒充E3 Post证据。
- fixture覆盖完整实际73单位与15→16→15模板 delta、真实0 quote、完整保存守恒；另有1Q15损失、错误源/费用/XP/名称、unknown MP/库存/征募、同名不同ID、原模板修改、不同 created handle 与 default-off 负例。宿主另覆盖7XP的非零模拟扣费，但不记为自然正费用实局样本。
- 共享 capture/query/propose/build/revision/seal/NativeTurn/clock/双审计、capability/config/CI 已贯通。NativeTurn 在 clock 前正常保存两次：必要的 preflight baseline 与 Post 后完整效果；只有没有中间玩法变更且完整 native inventory 相同时才复用 preflight 给 execute-before。Post/其他玩法 mutation 改变 epoch，必须新保存，不按“日期相同”复用旧 cache。
- 每份保存只解析一次（`country_systems=True, logistics=True`），留下 `template_inventory_private` ledger、实际 source save 与正常保存 journal。clock 后只读 native 实例留存，不增加库存/XP守恒保存，也不伪拒日增或战争损失；最终存档由既有 NativeTurn 正常完成。
- 共享回归：`test_native*.py` 460项，458通过／2按既有环境条件跳过，5.236秒。该运行显式采用 CI 的 politics-v2 host；未设置时旧默认politics-v1 host出现2个既有契约错误，未修改政治代码。新玩家链4项（2.887秒）覆盖 capture 默认关闭/缓存解析复用、quote→build→revision→seal→正常Post→两次新save→完整效果→clock→原post一次、原始quote/build journal审计重建及篡改拒绝、同日期中间mutation使缓存失效。旧plan-lifecycle3项也过。远端CI未运行。
- 正式3完整玩家两phase已由 Root 实际执行通过：`runs/full_api_20261112/resume_20261113_night/template3_player_duplicate/live_acceptance.json` 与 `template3_player_delete/live_acceptance.json` 均 `accepted=true`，各76项审计全部通过。Duplicate 真实新实例 `0x45100000034` / 保存 `(1105,52)`；下一phase只正常 Delete 同一实例，原15模板恢复，没有待清理模板。
- 两phase均实际完成按需真实quote/build、冻结分页查询、提议修订/密封、NativeTurn独立即时完整同日保存守恒、1小时clock、最终保存和两审计。Duplicate 后 raw60793851，Delete 后 raw60793852；clock后的正常世界/XP变化不与clock前守恒混比。
- Duplicate 的首次后处理唯一失败是 proposal审计缺少 `.p01.quote` 原journal：成熟E/F runner原先只收 final build 与 NativeTurn intents。新增 `proposal_request_ids(record)`，按原builder已记录prefix/index收齐原quote+build；没有更改审计契约、原record或journal。实际原quote `army.fixture.b7b47e0b.p01.quote` 离线重建已通过，见 Duplicate目录 `proposal_audit_recovery_offline.json`。Root随后只运行resume-postprocessing，复用已有最终保存cache，未重Post或重clock；正常再做Delete phase。
- 新增真实 record-shape 回归后玩家链测试为5项全过（2.860秒），覆盖上述journal集合缺失原因。自然正费用实局样本仍未验，未扩大到Edit/Recruit。

## Root 执行入口和恢复

入口复用成熟 `native_army_ef_acceptance.run_fixture` / `finish_fixture_postprocessing`，只增加显式 `domain_module` / label 参数；旧入口和默认行为不变。

```powershell
python tools/native_division_template_acceptance.py `
  --pid <当前核实的独立clonePID> --execute `
  --proposal-file configs/division-template.duplicate.acceptance.example.json `
  --output <全新Duplicate目录> --participants GER,ITA --step-hours 1 `
  --matching-save <当前fresh同日保存路径> --parsed-cache <该文件完整parsed wrapper> `
  --save-dir "runs/full_api_20261112/sandbox/userdata/save games"
```

依赖仅为基础 bridge/control/clock/move、base air/navy2、base diplomacy2 和正式 template3；不因模板 flag 加载 management3 或 army1。基础 capture 读取同日世界并临时切回参与国，保持其余军队/计划不改。

Duplicate 成功后读取该目录 `live_acceptance.json` 的 `effects[0].created_template_handle`，用该真实新ID创建 Delete 提案 `{country:'ITA',type:'division_template.delete',args:{template_handle:<实际新ID>}}`；下一phase使用上一步 `save.path` / `parsed_cache` 和全新输出目录，再运行同入口。不要复用E2的1104，也不删除原有unused模板。

若已有完成的 `native_result.json` 但后处理失败：

```powershell
python tools/native_division_template_acceptance.py --pid <同一已核实process-lifetime的PID> `
  --execute --resume-postprocessing --output <原目录> --after-directory after_recovered
```

恢复入口只接续 capture/两审计，绝不重发 action 或推进 clock；未知Post/尚未完成的 NativeTurn 应保留其原 journals，按现有执行恢复入口处理。
