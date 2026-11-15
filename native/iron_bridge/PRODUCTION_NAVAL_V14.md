# Naval production v14：正常 no-MIO 换型

操作 `native_production_lifecycle_exp_v14`；DLL `continuous_20261113/production_v14_offline/build2/iron_production_lifecycle_v14.dll`，均位于 runs/full_api_20261112 下。v8/v9的旧合同与加载文件保留。

新增 `line_model_build/post TAG DATE <type57 line> PRIORITY REQUESTED <old type70 variant> <target type70 variant>`。source必须是严格type57/vtable29f86a0/owner/resolver身份，source line+90必须明确none；target必须仍在正常own基础池且native factory category为naval。跨军工/舰艇、unknown、MIO未证保留/重选的source均在分配前拒绝。normal ctor11d1550→Can11f2c30→normal queue，build不Post。

普通菜单依据：equipment-grid 1d2e610使用11ad0b0正常own基础池；后续cf2e70/mask与库存筛选是显示选择，cf5570选择naval行样式。选中项走17d73f0→17d1ec0→17d2047调用Set ctor11d1550，而不是仅凭Can推断允许换型。17d73f0会读取line+90，MIO仍为空时可走17d7608的正常null分支；v14不冒充MIO保持/清空能力。

Naval效率来源修正：current_knownfalse时current_source_rva=null，不再挂军工getter名字。真正军工cap已另由只读v13给出，v14生命周期receipt不将自身旧capnull提升为已读。

独立wrapper/adapter：tools/native_production_naval_v14.py / native_production_naval_actions_v14.py，尚未接共享pipeline。adapter的MODEL还要求同冻结country/date/pause的独立MIO逐行read，确认指定line的manufacturer_knowntrue/handleNone。

离线：production_v14_offline/test_host.py与host_results.json，8例actual sidecarhost通过，包含Add→Set build不变→Set Post独立variant变化→Remove完整inventory恢复、非none MIO、跨类别、stale、Canfalse、Post拒绝。35条当前PE literal pins匹配，DLL/host /W4 /WX构建成功。Root实际验收独占；建议未分配实际船坞（active=0）的naval测试线换型并Remove，不对旧海军线的投入/进度承诺回滚。
