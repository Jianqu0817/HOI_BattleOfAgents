# Production efficiency v13：current 与真正 cap 分开读

只读操作 `native_production_efficiency_exp_v13`，payload `efficiency TAG`；DLL `runs/full_api_20261112/continuous_20261113/production_efficiency_v13/build1/iron_production_efficiency_exp_v13.dll`。另保留v12独立models/mios读，不接受写入。

- current：`0x19bef10(line,&out)`，raw/32768是百分点，raw/3276800是normalized fraction。
- cap：`0x19c0bf0(line,&out)`，raw/100000是百分点。固定Windows PE `0x9cc420` 将全局`0x33e0e68`绑定字符串`BASE_FACTORY_MAX_EFFICIENCY_FACTOR`（string0x28d13b8）；getter加country modifier0xa9与MIO modifier2，再钳制非负。正常增长函数19bf350先调用该cap，然后通过原生2572c20转换到32768格式后用于每厂效率clamp。
- cap_converted_raw：原生`0x2572c20(&cap,&out)`转换结果，除32768同样得到百分点。

每槽保留handle/native_type。只对严格type56/vtable/owner/resolver与variant身份通过的军工线调用两个getter。Naval源和数值均null，不把舰艇生产进度叫作军事效率。未知kind/身份不完整明确`complete_for_military_lines=false`并保留槽，不屏蔽整个独立读。

离线4例实际sidecarhost通过：军工cap及转换、naval不挂source、未知kind明确不完整、naval variant不作军工前提、拒绝写入；10自身PE pins匹配。Root实机`native_reads/production13_efficiency_ITA.json`：8行，6军工cap8500000/100000=85pp，native转换2785280/32768=85pp；2naval不读getter。

活跃线换型实证由Root持有：`active_production_model/native_acceptance.json`与`save_acceptance.json`。ITA a1/priority4/request3/active3从infantry68e换artillery692，平均current2785280(85pp)→557005(约16.99844pp)；PP、其它native行、同日save全部XP/stock/politics/其它军工及全部海军行不变。未反向Set；旧a1 model guard已失效，当前baseline为parsed_active_model_after_private.json。该样本证明active换型真实效率损失，不能承诺换回型号恢复效率。
