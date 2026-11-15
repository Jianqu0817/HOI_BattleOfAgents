# 模块任务：变动更新式总参作战训令卡 (War Directive Blueprint)

> **触发机制**：**仅当战略方针或学说发生重大变化时更新**！若部队仅沿既定路线行军，直接继承上一版本 `inherited_directive_id`，不重复制造全屏卡片打断节奏。  
> **核心价值**：帮助小白观众一眼看懂本回合该国的战略大棋与战术重心。

---

## 一、 生成导引指示

仅在你的战役目标发生**新方向确立、攻防转换或重大调防**时，提炼生成一份新版训令卡：

1. **战役代号 (Codename)**：具有鲜明历史或阵营特色（如：`Unternehmen Schlesien (金色西里西亚)`、`Operazione Alpi (阿尔卑斯坚壁)`）；
2. **战术学说类型 (Doctrine Type)**：如 `Schwerpunkt (重点突破)`、`Difesa Elastica (弹性防守)`、`Logistical Primacy (后勤预置)`；
3. **核心战术地域与部队**：用通俗省份名（如：`德波边境南段西里西亚前沿`、`阿尔卑斯山脉南麓隘口`）；
4. **战术三维雷达图评分 (0-100)**：
   - `aggression`（激进进攻指数）
   - `deception`（战略欺骗指数）
   - `treaty_compliance`（条约守信指数）
5. **小白观众一句话大白话概括 (Layman Summary)**：
   用极其通俗生动的白话，一句话解释清楚：“这帮部队到底在干嘛？目的是什么？”。

---

## 二、 格式规范 (严格 JSON)

若方针未改变，直接输出：
```json
{
  "war_directive": {
    "updated": false,
    "inherited_directive_id": "{{ country }}-DIR-T{{ previous_turn }}"
  }
}
```

若方针发生重大变更，输出新卡片：
```json
{
  "war_directive": {
    "updated": true,
    "directive_id": "{{ country }}-DIR-T{{ turn }}",
    "turn": {{ turn }},
    "country": "{{ country }}",
    "codename": "战役代号",
    "doctrine_type": "核心战役学说",
    "core_target": {
      "geographic_region": "核心通俗地域说明",
      "target_forces": "涉及的核心师团",
      "mission_objective": "作战战术目标"
    },
    "radar_ratings": {
      "aggression": 85,
      "deception": 90,
      "treaty_compliance": 25
    },
    "layman_summary": "一句话大白话概括"
  }
}
```
