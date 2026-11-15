# Edit8：补回正常支援候选窗的 group gate

## 可交 Root 实机验证

- op：`native_division_template_edit_v8`；schema：`iron.native-template-edit.v8`。
- DLL：`runs/full_api_20261112/priority5_20261113/template_selector_fix/build8b/iron_division_template_edit_v8.dll`。
- SDK：`tools/native_division_template_edit8.py`，只读文件并生成 payload，不自行 RPC。
- 当前仍为 `experimental=true, live_validated=false`，保持 normally-deletable unused 模板边界；不扩在用模板、征募或 shared 接线。
- 6与已加载7均冻结。7诊断样本0x45900000034已由Root正常删除并完整保存核过，不得重用。

## 根因：漏了 GUI pane gate，不是签名 ABI 错误

Root一次7诊断证据：`runs/full_api_20261112/priority5_20261113/template7_live/catalog7.json`。

真实country数组100项；飞机/舰船的5c1原值确实为1、bf5340的AL也为1。这个predicate处理解锁、slot兼容与互斥，**不能单独代表支援候选窗的全部资格**。

正常GUI在predicate成功后，还在 `1cbe7ec..1cbe7f9` 比较 `definition+5a4` 与所选pane group。不属于pane的候选被跳过。6漏了这个后置group gate，导致28项混入飞机/舰船/营。真实trace中engineer本来就在源support，AL=0是正常重复互斥；recon没有出现在本国100项数组，不能凭静态数据库要求它必定offered。

8调用游戏现有 `10a28b0` 支援组分类原语：`cmp [definition+5a4],0x2f9c; sete al; ret`。kind1要求该正常原语为真；kind0既有列同组流程仍排除它。不是静态兵种key白名单，也不把5c1误称为支援分类。正常营group chooser在 `1cbec49` 同样调用此原语。

签名、AL返回允许极性、country数组和flags偏移保持已核正确的约定。arg5保留7的完整short(x)/short(y)打包；kind0/1不读取它，这不是此次根因。

8保留原normal draft setter→Save gate→diff quote→同ID Update ctor→Can→正常队列。没有Create/effects/raw持久字段写。

## Root 最短实机流程

仅 Root 执行加载/RPC/查询/保存/清理。新样本必须来自正常 E3 Duplicate。

1. 正常Duplicate **另一全新 unused**样本，正常全保存并完整解析before。fresh `list ITA CURRENT_DATE`，存 `before8.json`，取确切新handle与实际support空位。加载本DLL一次，确认status身份8。
2. 生成catalog请求并执行一次，原始返回存`catalog8.json`：

```powershell
D:/conda/python.exe tools/native_division_template_edit8.py catalog --native before8.json --country ITA --date CURRENT_DATE --template NEW_HANDLE --kind 1 --x 0 --y NEXT_Y
```

同一7状态的离线完整trace回放，补gate后只剩 `anti_air`/`anti_tank`（两者group12188）；新状态仍以实际catalog为准。核不再混入飞机、舰船和营。空数组是已知无候选，ok=false是资格/读取失败。

3. 从该catalog选择完整 definition_id/key 行。生成非副作用build：

```powershell
D:/conda/python.exe tools/native_division_template_edit8.py payload --native before8.json --country ITA --date CURRENT_DATE --template NEW_HANDLE --kind 1 --x 0 --y NEXT_Y --action add --catalog catalog8.json --definition-id OFFERED_ID --key OFFERED_KEY
```

执行build，存`quote8.json`。必须核 `normal_constructor_verified`、`normal_save_gate`、`probe_snapshot_unchanged`、`can_execute`均true；费用用实际quote，不能假定免费/10XP或足够预算。

4. 同参数加 `--post --quote quote8.json` 生成精确费用guard，Post只发一次。超时先fresh list/readback，不重发。
5. 同小时fresh list存`after8.json`；正常全保存并完整解析after。纯SDK先核native，再核保存：

```python
import native_division_template_edit8 as e
assert e.native_effect(before8, after8, 'ITA', date_raw, new_handle, quote8, offered=catalog8)
result = e.saved_effect(before_cache, after_cache, 'ITA', (new_saved_id,52), quote8)
assert result['accepted'], result['checks']
```

CLI保存核验：

```powershell
D:/conda/python.exe tools/native_division_template_edit8.py verify --before-cache before_private.json --after-cache after_private.json --quote quote8.json --country ITA --saved-id NEW_SAVED_ID
```

原同ID、三grid真实draft、其他模板/单位引用/装备/MP/库存/征募/其他XP守恒，费用按精确Q15核验，不放宽1Q15漂移。

6. 最后仅正常E3 Delete这个新ID，正常全保存/解析确认清理。编辑XP不会随删除退款。Root交回实际catalog、编辑/费用/保存结论后，缺陷owner再登记实机结果。

## 已通过的离线检查

证据根：`runs/full_api_20261112/priority5_20261113/template_selector_fix/`。

- `build8b.log`：固定PE build `6ae9f874_35ea878`，26个冻结v3 pins + 41个8 literal pins全部匹配；DLL与included-source host均 `/W4 /WX` 编译成功，38项场景通过。
- 新pins覆盖正常support分类原语、GUI后置group比较、group chooser调用与既有predicate调用ABI/极性。
- Host让飞机/舰船的bf5340桩返回true，group gate仍拒绝，故不是通过修改predicate桩隐藏原反证。另将7完整100行真实 ID/key/group/AL/type值嵌入host重放，恢复实际support候选anti_air/anti_tank并保留engineer正常重复拒绝。合成country数组中engineer/recon合法且未重复时仍由正常数组/predicate/classifier提供。
- 保留Add/Replace/Remove、营同组/Remove、真实Update ctor/Can/费用、独立draft与正常队列等原host回归；未扩能力边界。
- `sdk8_tests.txt`：10个纯测试通过，包括完整旧费用/保存守恒fixture、Add/Replace/营compact、catalog强绑定、1Q15漂移拒绝与6/7身份拒绝。
- 构建入口 `native/iron_bridge/build-division-template-edit-v8.ps1`，D:/conda/python.exe；默认拒绝覆盖已有DLL。编译与纯测试均设置PYTHONDONTWRITEBYTECODE=1、PYTHONIOENCODING=utf-8。

## Root 后续实机结果（8）

`runs/full_api_20261112/priority5_20261113/template8_live/live_acceptance.json` 已accepted=true。PID14076、date_raw60793961，新Duplicate0x45a00000034（saved1114/52）的真实空support catalog仅anti_air/anti_tank；正常Add anti_air成功，native_effect=true。quote1000000，XP raw2953271→1953271；全保存Q15为967728→640048，精确扣327680（10XP），15项保存检查全通过。随后该新样本正常E3 Delete并独立全保存清理通过，pending_cleanup=null，未推进clock。此证据只覆盖unused新样本的一项Add；不转移成9在用模板实证。
