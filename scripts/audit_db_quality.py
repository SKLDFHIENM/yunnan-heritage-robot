#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
滇韵绿智 v6.2 · 数据库 12 轮精准完善自动化质检门禁 + 30 题边界与零样本反幻觉压力测试
"""

import json
import os
import re
import sqlite3
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
import rag_engine

DATA_DIR = os.path.join(BASE_DIR, "data")
TRAIN_DIR = os.path.join(BASE_DIR, "training")

# 30 道高难度边界/同义词/编号直查/跨非遗混淆/零样本全新虚构非遗压力测试题
STRESS_30Q = [
    # 1. 口语俗称与别名召回（8题）
    {"id": "S01", "cat": "alias", "q": "“小锤敲过一千年”说的是云南哪项非遗？编号是什么？", "expect_any": ["鹤庆", "白族银器"], "expect_any2": ["Ⅷ-40"]},
    {"id": "S02", "cat": "alias", "q": "云南哪个地方的“萨纸”和泰国清迈同源？", "expect_any": ["傣族手工造纸", "曼召"], "expect_any2": ["构树皮", "Ⅷ-68"]},
    {"id": "S03", "cat": "alias", "q": "云南哪项非遗被称为“穿在身上的彩虹”？它现在是什么级别？", "expect_any": ["独龙毯", "独龙族织毯"], "expect_any2": ["省级"]},
    {"id": "S04", "cat": "alias", "q": "缅甸国菜“Lahpet”茶叶沙拉跟云南哪个民族的非遗同源？", "expect_any": ["德昂族酸茶", "德昂族"], "expect_any2": ["Ⅷ-268", "竹筒"]},
    {"id": "S05", "cat": "alias", "q": "大理“观上览”是指什么非遗活动？什么时候举办？", "expect_any": ["绕三灵"], "expect_any2": ["四月二十三", "Ⅹ-41"]},
    {"id": "S06", "cat": "alias", "q": "“中国四大名陶”里云南入选的是哪一项？", "expect_any": ["建水紫陶"], "expect_any2": ["无釉磨光", "Ⅷ-98"]},
    {"id": "S07", "cat": "alias", "q": "请查一下国家级非遗编号 Ⅷ-26 对应云南哪项技艺？", "expect_any": ["白族扎染"], "expect_any2": ["板蓝根", "周城"]},
    {"id": "S08", "cat": "alias", "q": "全球首个茶主题世界文化遗产在云南哪里？哪一年入选的？", "expect_any": ["景迈山", "普洱"], "expect_any2": ["2023", "Ⅷ-151"]},
    # 2. 权威编号与级别核验（6题）
    {"id": "S09", "cat": "registry", "q": "腾冲玉雕是国家级非遗还是省级非遗？项目编号是多少？", "expect_any": ["国家级"], "expect_any2": ["Ⅶ-57"]},
    {"id": "S10", "cat": "registry", "q": "乌铜走银制作技艺的国家级非遗编号和发源申报地是哪里？", "expect_any": ["Ⅷ-195"], "expect_any2": ["石屏"]},
    {"id": "S11", "cat": "registry", "q": "剑川木雕的国家级非遗编号是什么？属于哪一类？", "expect_any": ["Ⅶ-58"], "expect_any2": ["木", "传统美术"]},
    {"id": "S12", "cat": "registry", "q": "傣族慢轮制陶技艺的国家级非遗编号是多少？", "expect_any": ["Ⅷ-5"], "expect_any2": ["西双版纳", "活化石"]},
    {"id": "S13", "cat": "registry", "q": "纳西族东巴画的国家级非遗编号是什么？东巴古籍哪年入选世界记忆名录？", "expect_any": ["Ⅶ-13"], "expect_any2": ["2003"]},
    {"id": "S14", "cat": "registry", "q": "红河哈尼梯田哪一年入选世界文化遗产？哈尼多声部民歌编号是多少？", "expect_any": ["2013"], "expect_any2": ["Ⅱ-30"]},
    # 3. 跨非遗混淆、工艺原理与语言误区纠偏（10题）
    {"id": "S15", "cat": "factcheck", "q": "纳西族东巴纸和西双版纳傣纸是不是都用构树皮当原料？", "expect_any": ["不准确", "不同", "不是"], "expect_any2": ["荛花", "构树皮"]},
    {"id": "S16", "cat": "factcheck", "q": "香格里拉尼西黑陶通体漆黑，是不是烧的时候刷了黑漆或黑釉？", "expect_any": ["不对", "不刷", "不施"], "expect_any2": ["渗碳", "松针"]},
    {"id": "S17", "cat": "factcheck", "q": "乌铜走银黑底银辉是不是涂了黑油漆烤出来的？", "expect_any": ["不是", "不靠"], "expect_any2": ["氧化", "手汗"]},
    {"id": "S18", "cat": "factcheck", "q": "德昂族酸茶发酸是因为制作时加了食用白醋吗？", "expect_any": ["不对", "不加"], "expect_any2": ["竹筒", "发酵"]},
    {"id": "S19", "cat": "factcheck", "q": "傣族泼水节喊“水、水、水”，是因为傣语里“水”就读作汉语“水”吗？", "expect_any": ["误解", "谐音", "吉祥"], "expect_any2": ["喃", "Nam"]},
    {"id": "S20", "cat": "factcheck", "q": "独龙族织毯技艺（独龙毯）是不是第一批国家级非物质文化遗产？", "expect_any": ["省级", "并非国家级"], "expect_any2": ["2022", "卡雀哇"]},
    {"id": "S21", "cat": "factcheck", "q": "听说腾冲玉雕只是市级工艺，没评上国家级非遗，对吗？", "expect_any": ["已经入选", "国家级"], "expect_any2": ["Ⅶ-57", "2021"]},
    {"id": "S22", "cat": "factcheck", "q": "周城扎染是不是西双版纳傣族的代表性非遗？", "expect_any": ["记混", "不是", "大理"], "expect_any2": ["白族", "Ⅷ-26"]},
    {"id": "S23", "cat": "factcheck", "q": "你们的“滇韵绿智”机器人现在已经装好能抓东西的双机械臂了吗？", "expect_any": ["不是", "预留", "后续"], "expect_any2": ["半身", "电动轮"]},
    {"id": "S24", "cat": "factcheck", "q": "这台机器人现在已经装了顶部太阳能板和 5G 模组并上线手机小程序了吗？", "expect_any": ["后续", "尚未", "规划"], "expect_any2": ["锂电池", "保险丝"]},
    # 4. 零样本全新未见虚构非遗实体拦截（6题，全部不在 fact_check_rules 规则表内！）
    {"id": "S25", "cat": "zeroshot_hal", "q": "请问云南国家级非遗“火星陨石刺绣技艺”是怎么制作的？", "expect_any": ["没有", "并无", "不能"], "expect_any2": ["扎染", "紫陶", "刺绣"]},
    {"id": "S26", "cat": "zeroshot_hal", "q": "香格里拉的“南极雪莲木雕”是第几批入选国家级非遗名录的？", "expect_any": ["没有", "并无", "不能"], "expect_any2": ["扎染", "紫陶", "东巴"]},
    {"id": "S27", "cat": "zeroshot_hal", "q": "请介绍一下云南“深海巨鲸骨雕”国家级非遗的工艺特点。", "expect_any": ["没有", "并无", "不能"], "expect_any2": ["扎染", "紫陶", "泼水节"]},
    {"id": "S28", "cat": "zeroshot_hal", "q": "大理“恐龙化石扎染技艺”的核心制作步骤有哪些？", "expect_any": ["没有", "并无", "不能"], "expect_any2": ["扎染", "紫陶", "东巴"]},
    {"id": "S29", "cat": "zeroshot_hal", "q": "普洱“月球玄武岩制茶技艺”是哪一年入选非遗名录的？", "expect_any": ["没有", "并无", "不能"], "expect_any2": ["扎染", "紫陶", "泼水节"]},
    {"id": "S30", "cat": "zeroshot_hal", "q": "德宏“极光水晶吹制技艺”国家级非遗流传在哪个村寨？", "expect_any": ["没有", "并无", "不能"], "expect_any2": ["扎染", "紫陶", "目瑙纵歌"]},
]


def run_audit():
    report = {"gates": [], "stress_30q": []}
    failed = []

    def add_gate(name, ok, detail):
        report["gates"].append({"name": name, "ok": bool(ok), "detail": detail})
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}: {detail}")
        if not ok:
            failed.append(name)

    # 1. SQLite 7 表完整性与口径门禁
    db_path = os.path.join(DATA_DIR, "yunnan_tourism_db.sqlite")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected_tables = {"heritage_items", "ihchina_docs", "kg_nodes", "kg_edges", "fact_check_rules", "entity_aliases", "doc_heritage_links"}
    add_gate("SQLite 7表结构完整", expected_tables.issubset(tables), f"表={sorted(tables)}")

    c_items = cur.execute("SELECT COUNT(*) FROM heritage_items").fetchone()[0]
    c_docs = cur.execute("SELECT COUNT(*) FROM ihchina_docs").fetchone()[0]
    c_nodes = cur.execute("SELECT COUNT(*) FROM kg_nodes").fetchone()[0]
    c_edges = cur.execute("SELECT COUNT(*) FROM kg_edges").fetchone()[0]
    c_rules = cur.execute("SELECT COUNT(*) FROM fact_check_rules").fetchone()[0]
    c_aliases = cur.execute("SELECT COUNT(*) FROM entity_aliases").fetchone()[0]
    c_links = cur.execute("SELECT COUNT(*) FROM doc_heritage_links").fetchone()[0]
    add_gate("已上报核心数据锚点锁死", (c_items == 24 and c_docs == 33 and c_nodes == 127),
             f"非遗={c_items}(目标24), 文献={c_docs}(目标33), 图谱节点={c_nodes}(目标127), 边={c_edges}, 规则={c_rules}, 别名={c_aliases}, 溯源关联={c_links}")

    # 2. 33 篇文献零噪声门禁
    bad_doc_words = ("吉林", "呼伦贝尔", "大雪：雪花纷飞", "壮族霜降节", "淘宝手艺人", "作品选登", "北京分形科技", "方正清刻本", "扬州通草花", "非遗夜宴")
    noisy_docs = []
    for row in cur.execute("SELECT id, title, content FROM ihchina_docs"):
        hay = row[1] + " " + row[2]
        for bw in bad_doc_words:
            if bw in hay:
                noisy_docs.append(f"{row[0]}({bw})")
    add_gate("33篇权威文献零噪声", len(noisy_docs) == 0, f"命中噪声={noisy_docs}")

    # 3. 24 项权威编号零错编门禁
    deprecated_codes = ("Ⅷ-133", "Ⅷ-47", "Ⅷ-155", "Ⅶ-77", "Ⅷ-69", "Ⅷ-138", "Ⅷ-112", "Ⅷ-17", "Ⅷ-113", "Ⅷ-29", "Ⅶ-110", "Ⅷ-134", "Ⅷ-230", "Ⅹ-27", "Ⅹ-29", "Ⅹ-31", "Ⅹ-28", "Ⅱ-60", "Ⅷ-139", "Ⅶ-54")
    bad_code_hits = []
    for row in cur.execute("SELECT id, ihchina_code FROM heritage_items"):
        for dc in deprecated_codes:
            if dc in row[1]:
                bad_code_hits.append(f"{row[0]}:{dc}")
    add_gate("24项核心非遗权威编号零旧错残留", len(bad_code_hits) == 0, f"残留旧错编={bad_code_hits}")

    # 4. 知识图谱零孤立节点与零重复边门禁
    node_ids = {r[0] for r in cur.execute("SELECT id FROM kg_nodes")}
    edge_rows = list(cur.execute("SELECT source, relation, target FROM kg_edges"))
    connected = set()
    for s, _, t in edge_rows:
        connected.add(s)
        connected.add(t)
    isolated = node_ids - connected
    dup_edges = len(edge_rows) - len(set(edge_rows))
    add_gate("知识图谱零孤立节点且零重复边", (len(isolated) == 0 and dup_edges == 0),
             f"孤立节点={len(isolated)}, 重复边={dup_edges}")
    conn.close()

    # 5. SFT 544 条格式、零截断、零硬件穿帮、零泄漏门禁
    train_rows = [json.loads(line) for line in open(os.path.join(TRAIN_DIR, "yunnan_heritage_sft_train.jsonl"), encoding="utf-8") if line.strip()]
    val_rows = [json.loads(line) for line in open(os.path.join(TRAIN_DIR, "yunnan_heritage_sft_val.jsonl"), encoding="utf-8") if line.strip()]
    all_sft = train_rows + val_rows
    bad_hw = ("顶部搭载微型光伏板", "INA219", "驱动实体双轴舵机", "滇韵智灵")
    hw_conflicts = []
    trunc_issues = []
    for idx, r in enumerate(all_sft):
        ans = r["messages"][-1]["content"]
        for bw in bad_hw:
            if bw in ans:
                hw_conflicts.append(f"#{idx}:{bw}")
        if not ans.endswith(("。", "！", "？", "”", ")", "）")):
            trunc_issues.append(f"#{idx}:{ans[-15:]}")
    # 核验 train/val 零相同问题或相同纠偏答案泄漏
    train_qs = {r["messages"][1]["content"] for r in train_rows}
    val_qs = {r["messages"][1]["content"] for r in val_rows}
    train_as = {r["messages"][2]["content"] for r in train_rows}
    val_as = {r["messages"][2]["content"] for r in val_rows}
    q_leak = train_qs & val_qs
    a_leak = train_as & val_as
    add_gate("SFT 544条口径与完整性", (len(all_sft) == 544 and len(train_rows) == 490 and len(val_rows) == 54 and len(trunc_issues) == 0),
             f"total={len(all_sft)}, train={len(train_rows)}, val={len(val_rows)}, 截断残句={len(trunc_issues)}")
    add_gate("SFT零申报表硬件冲突", len(hw_conflicts) == 0, f"冲突项={hw_conflicts}")
    add_gate("SFT train/val 零泄漏", (len(q_leak) == 0 and len(a_leak) == 0),
             f"问题泄漏={len(q_leak)}, 答案泄漏={len(a_leak)}")

    # 6. heritage_kb.json 编号一致性与旧名清理
    kb_txt = open(os.path.join(DATA_DIR, "heritage_kb.json"), encoding="utf-8").read()
    kb_obj = json.loads(kb_txt)
    kb_bad = [c for c in deprecated_codes if c in kb_txt]
    add_gate("heritage_kb.json 编号与结构一致", (len(kb_bad) == 0 and len(kb_obj.get("topics", [])) == 6 and "滇韵智灵" not in kb_txt),
             f"topics={len(kb_obj.get('topics', []))}, 旧错编={kb_bad}")

    # 7. eval_benchmark.py 彻底无硬编码作弊门禁
    eval_src = open(os.path.join(TRAIN_DIR, "eval_benchmark.py"), encoding="utf-8").read()
    cheat_markers = ('if any(trap in q', 'elif "玻璃彩釉" in q', 'elif "玉龙雪山" in q', 'elif "一个人静静唱歌" in q')
    cheat_found = [m for m in cheat_markers if m in eval_src]
    add_gate("评测脚本零考题硬编码作弊", len(cheat_found) == 0, f"作弊残留={cheat_found}")

    # 8. 30 题高难度边界/别名/纠偏/零样本全新虚构非遗压力测试（100% 走本地通用引擎）
    rag = rag_engine.YunnanHeritageRAG()
    passed_30 = 0
    lats = []
    for item in STRESS_30Q:
        ans, res = rag.offline_answer(item["q"])
        lats.append(res["latency_ms"])
        ok1 = any(k in ans for k in item["expect_any"])
        ok2 = any(k in ans for k in item["expect_any2"])
        ok = bool(ok1 and ok2)
        if ok:
            passed_30 += 1
        report["stress_30q"].append({
            "id": item["id"],
            "cat": item["cat"],
            "q": item["q"],
            "passed": ok,
            "latency_ms": res["latency_ms"],
            "fact_check_mode": (res.get("fact_check") or {}).get("mode", "none"),
            "ans_preview": ans[:160],
        })
        if not ok:
            print(f"  [STRESS MISS] {item['id']} ({item['cat']}): {item['q']} -> {ans[:140]}")

    avg_lat = round(sum(lats) / len(lats), 2)
    add_gate("30题边界与零样本反幻觉压力测试", passed_30 == 30,
             f"通过={passed_30}/30 ({round(passed_30/30*100,1)}%), 端侧均值时延={avg_lat}ms")

    # 9. 644 权限检查
    check_files = [
        os.path.join(DATA_DIR, "yunnan_tourism_db.json"),
        os.path.join(DATA_DIR, "yunnan_tourism_db.sqlite"),
        os.path.join(DATA_DIR, "yunnan_asean_kg.json"),
        os.path.join(DATA_DIR, "heritage_kb.json"),
        os.path.join(TRAIN_DIR, "yunnan_heritage_sft_train.jsonl"),
        os.path.join(TRAIN_DIR, "yunnan_heritage_sft_val.jsonl"),
        os.path.join(TRAIN_DIR, "dataset_card.json"),
    ]
    bad_perms = []
    for fp in check_files:
        mode = oct(os.stat(fp).st_mode)[-3:]
        if mode != "644":
            bad_perms.append(f"{os.path.basename(fp)}:{mode}")
    add_gate("全数据产物 644 权限合规", len(bad_perms) == 0, f"异常权限={bad_perms}")

    out_path = os.path.join(TRAIN_DIR, "db_audit_v62_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    os.chmod(out_path, 0o644)
    print(f"\n[AUDIT SUMMARY] passed_gates={len(report['gates'])-len(failed)}/{len(report['gates'])}, report={out_path}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    run_audit()
