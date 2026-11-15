# Edit7：候选选择器单次诊断包

## Root 现在使用

这是待解释 Edit6 实机反证的独立诊断实验，不是已修好的编辑模块。

- DLL：`runs/full_api_20261112/priority5_20261113/template_selector_fix/build4/iron_division_template_edit_v7.dll`
- op：`native_division_template_edit_v7`
- inventory schema：`iron.native-template-edit.v7`
- SDK：`tools/native_division_template_edit7.py`（仅文件消费、生成 catalog 请求、摘要）
- 原6的源码、入口和历史 DLL 均未改。7 原生入口明确拒绝所有 build/Post，SDK 无写 payload API。

## 已核清的正常 ABI 与实际未决

固定 PE build `6ae9f874_35ea878`。当前6源码、三个历史 DLL 的 callsite 与正常 GUI 一致：

`bf5340(draft, definition, &country_index, kind, &packed_position, old_definition)`。

Windows x64：RCX/RDX/R8/R9 为前四参；arg5/arg6 在调用点 rsp+20/rsp+28。函数入口保存40字节寄存器、分配40h栈，因此分别从内部 rsp+90/rsp+98 读取。

返回语义也明确：GUI `1cbe7bc` 调用后 `test al,al`，零经 `JE 1cbe920` 跳过本候选，非零继续模板 flag/group 检查并建行。predicate 成功尾部 `bf56df: mov al,1`，失败 `bf56e3: xor al,al`；kind1 且 definition+5c1 为零必走失败。没有证据支持反转返回值或改变 kind/old-definition 的 ABI。

6传 arg5 时只传 x。7改成完整 short(x)/short(y)打包；这是参数保真修正，但 kind1 的已核分支不读取 arg5，不能据此解释旧 support 反证。7用 unsigned char 保存原始 AL，而非先归一 bool；两者有效允许语义相同。

原反证：`resume_20261113_night/edit6_native/support_add/catalog.json` 的 kind1 空位返回飞机/舰船而缺 engineer/recon。当前离线 ABI 与该输出存在矛盾；尚不能认定根因。7不添加 support whitelist，不用额外 flags 过滤掩盖矛盾。

## 一次无副作用判别

仅 Root 执行加载、RPC、游戏状态查询与正常保存。

1. 用正常 E3 Duplicate 创建**全新 unused 专用样本**，正常新保存并完整解析 before；不要重用已删 1109/0x45500000034 或其他历史 handle。
2. 加载上述 build4 DLL 一次。请求 `status`，确认 diagnostic_only=true、build_enabled=false、post_enabled=false。
3. fresh `list ITA CURRENT_DATE`，原始结果存为 `before7.json`。核新样本的未引用、正常可删状态，按实际 support grid 选择空位。
4. 生成一次 catalog：

```powershell
D:/conda/python.exe tools/native_division_template_edit7.py catalog --native before7.json --country ITA --date CURRENT_DATE --template NEW_HANDLE --kind 1 --x 0 --y NEXT_Y
```

把输出的 operation/payload 交现有 RPC，**只调用这一次 catalog**。原始完整 JSON 保存到本域私有 runs 目录，交缺陷 owner。该调用仅独立 draft/select/predicate/destruct 与前后 inventory 守恒；不建 Update command、不 Post、不扣 XP。

屏幕只看摘要：

```powershell
D:/conda/python.exe tools/native_division_template_edit7.py summary --catalog catalog7.json
```

`selector_trace` 完整保留 technology-status 指针、数组指针/count/capacity、country index、draft、alternate、old-definition pointer/ID/active/key；candidates 按原数组 ordinal 保留 null/inactive/active 行。active 行包含 pointer/ID/key/group、5bf..5c4六字节原值、传入kind/packed-position、原始predicate AL。`offered` 仍按正常返回与既有模板资格生成，不依据候选名字筛选。

5. 正常 E3 Delete **该新样本**并按 Root 的常规全保存/清理流程完成。Root回传完整catalog后，缺陷 owner 继续定位矛盾。在此之前没有7 build/Post阶段。

## 离线证据

- `template_selector_fix/build4.log`：旧v3的26个literal pins与7的38个literal pins逐项匹配本地PE；`/W4 /WX` DLL与included-source host编译通过；11个诊断检查通过。
- 新6个pins固定 predicate enabled/support分支、成功/失败尾部、GUI实际参数传递与返回极性，不只固定函数头。
- Host用country真实候选数组形状与正常predicate桩：engineer/recon来自数组，fighter/cas/destroyer/submarine都保留trace但不offered；无静态key白名单。完整packed坐标、old sentinel、未知数组拒绝、unlock=false、禁止build/Post、无队列/XP变化均覆盖。该桩验证诊断调用契约，不证明实机predicate现状。
- `template_selector_fix/sdk7_tests.txt`：5个纯测试通过，含7身份、旧6拒绝、无写API、原始矛盾摘要与截断/乱序trace拒绝。
- 构建：`native/iron_bridge/build-division-template-edit-v7.ps1`；使用 D:/conda/python.exe，默认拒绝覆盖已有DLL。
