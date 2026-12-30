#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第 41 届云南省青少年机器人创意比赛 · 《“滇韵绿智”》
阶段 1：三层云南非遗—东盟数字文旅数据库、知识图谱与 SFT 微调数据集自动构建脚本

输出：
1. data/yunnan_tourism_db.json     （结构化 24 项“金木土石布”与云南—东盟权威非遗文旅主库 + 清洗后 ihchina 文献库）
2. data/yunnan_tourism_db.sqlite   （SQLite 轻量关系库，供端云协同 Hybrid-RAG 毫秒级检索）
3. data/yunnan_asean_kg.json       （云南非遗—东盟同源结构化知识图谱：节点 + 关系三元组）
4. training/yunnan_heritage_sft_train.jsonl & val.jsonl（540+ 条 Qwen/LLaMA-Factory 标准 SFT 微调集，含反幻觉拒答样本）
"""

import hashlib
import json
import os
import random
import re
import sqlite3

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
TRAIN_DIR = os.path.join(BASE_DIR, "training")
IHCHINA_RAW_PATH = os.path.join(DATA_DIR, "ihchina_yunnan_cat20.json")

# 24 项权威云南国家级非遗与“金木土石布”/云南—东盟同源核心条目（零杜撰，名录类别严谨对应）
HERITAGE_CORE = [
    # ===== 金：金属锻制技艺 =====
    {
        "id": "jin_heqing_silver",
        "name": "白族银器锻制技艺（鹤庆新华村）",
        "craft_type": "金",
        "ethnic": "白族",
        "ethnic_greeting": "诺塞！（白族语：你好）",
        "region": "大理州鹤庆县新华村",
        "scenic_spot": "鹤庆新华银都水乡",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-133）",
        "summary": "鹤庆新华村素有“小锤敲过一千年”美誉，白族银匠以手工熔银、锻打、拉丝、镂雕、錾刻、鎏金等数十道工序，将雪山、茶马古道与龙凤花鸟镌刻于银器之上。",
        "craft_steps": ["选料熔银铸锭", "千锤手工锻打延展", "细錾浮雕与镂空雕花", "酸洗抛光与烧蓝点翠"],
        "asean_link": "历史上经茶马古道与南方丝绸之路销往缅甸、泰国、老挝等东南亚地区，与缅甸掸邦银器及泰北清迈兰纳银饰工艺形成互鉴。",
        "asean_countries": ["缅甸", "泰国", "老挝"],
        "asean_lang": "泰语：เครื่องเงินไป๋（白族银器）",
        "green_tourism_tip": "大理鹤庆水电与光伏绿电充沛，推荐乘坐大理绿电旅游专线慢游新华村非遗工坊。",
        "keywords": ["白族", "鹤庆", "新华村", "银器", "小锤", "金属", "金木土石布", "茶马古道"],
    },
    {
        "id": "jin_husa_blade",
        "name": "阿昌族户撒刀锻制技艺",
        "craft_type": "金",
        "ethnic": "阿昌族",
        "ethnic_greeting": "阿昌族问候：你来啦（景颇/阿昌边疆礼敬）",
        "region": "德宏州陇川县户撒乡",
        "scenic_spot": "德宏陇川户撒阿昌族乡",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-47）",
        "summary": "户撒刀以“柔可绕指、削铁如泥”闻名滇西边疆，拥有六百余年历史，全凭手工选铁、反复折叠锻打、草木灰秘法淬火与精准控温打造。",
        "craft_steps": ["精选铁钢夹钢合打", "炭火反复折叠锻压", "独门草药水精准淬火", "精细磨光配制银木刀鞘"],
        "asean_link": "德宏地处中缅跨境口岸前沿，户撒刀长期深受缅甸北部及周边山地民族喜爱，是边疆民族互市与手工艺交流的活化石。",
        "asean_countries": ["缅甸"],
        "asean_lang": "缅语：ဟူဆားဓား（户撒刀）",
        "green_tourism_tip": "依托德宏绿色口岸微电网与数字非遗馆，以全息数字展陈替代高耗能实体重复冶炼演示。",
        "keywords": ["阿昌族", "户撒刀", "德宏", "陇川", "锻制", "淬火", "缅甸", "金"],
    },
    {
        "id": "jin_wutong_silver",
        "name": "乌铜走银制作技艺",
        "craft_type": "金",
        "ethnic": "汉族/云南多民族交融",
        "ethnic_greeting": "欢迎来到春城昆明与滇南非遗工坊！",
        "region": "昆明市/红河州石屏县",
        "scenic_spot": "昆明官渡古镇非遗街区",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-155）",
        "summary": "始于清代雍正年间的云南独有金属工艺，以紫铜熔炼贵金属配制乌铜胎体，在胎面阴刻纹样并嵌走纯银丝，经手汗盘玩氧化后呈现“黑如漆、明如镜”的黑底银辉。",
        "craft_steps": ["紫铜配金银熔炼乌铜胎", "胎体锻打成型与精修", "刻槽填嵌熔融纯银（走银）", "抛光盘玩自然氧化显黑"],
        "asean_link": "作为“云南金属工艺三绝”之一，曾随滇商与滇越铁路外销越南河内及东南亚华侨社区，展示中华冶金智慧。",
        "asean_countries": ["越南", "泰国"],
        "asean_lang": "越语：Kỹ nghệ đồng đen khảm bạc（乌铜走银）",
        "green_tourism_tip": "官渡古镇数字文旅导览终端采用低功耗端侧算力，减少展馆持续能耗。",
        "keywords": ["乌铜走银", "昆明", "官渡古镇", "石屏", "紫铜", "金属", "金"],
    },
    # ===== 木：木雕、竹编与古法造纸 =====
    {
        "id": "mu_jianchuan_wood",
        "name": "剑川木雕",
        "craft_type": "木",
        "ethnic": "白族",
        "ethnic_greeting": "诺塞！欢迎来到木雕之乡剑川！",
        "region": "大理州剑川县",
        "scenic_spot": "剑川沙溪古镇与木雕艺术小镇",
        "ihchina_code": "国家级非遗名录·传统美术（Ⅶ-77）",
        "summary": "白族木雕技艺以精选云南红椿、西南桦、楸木为材，擅长多层镂空雕、高浮雕与圆雕，广泛用于传统民居格子门、古建藻井与实用工艺家具，技艺传承逾千年。",
        "craft_steps": ["选材阴干防裂", "粉本画稿定构图", "粗坯打眼与多层镂空精雕", "打磨生漆环保罩面"],
        "asean_link": "沙溪古镇是茶马古道唯一幸存古集市，剑川木雕纹样融合中原礼制与东南亚热带莲花、孔雀及佛塔建筑装饰元素。",
        "asean_countries": ["泰国", "缅甸", "老挝"],
        "asean_lang": "泰语：งานแกะสลักไม้เจี้ยนชวน（剑川木雕）",
        "green_tourism_tip": "推荐使用数字化 3D 纹样建模预览雕刻效果，减少实木试错耗材，践行低碳非遗设计。",
        "keywords": ["剑川", "木雕", "白族", "沙溪古镇", "格子门", "镂空雕", "木", "金木土石布"],
    },
    {
        "id": "mu_naxi_dongba_paper",
        "name": "纳西族东巴手工造纸技艺",
        "craft_type": "木",
        "ethnic": "纳西族",
        "ethnic_greeting": "阿勒！胖金哥、胖金妹欢迎来到玉龙雪山下！",
        "region": "丽江市玉龙纳西族自治县/迪庆香格里拉",
        "scenic_spot": "丽江古城与白沙古镇",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-69）",
        "summary": "以海拔高寒山区特有的丽江荛花（瑞香科植物）树皮为原料，经采皮、浸泡、蒸煮、舂浆、浇纸、晾晒而成。因原料含微毒天然防虫成分，成纸厚实韧性强，享有“纸寿千年”美誉。",
        "craft_steps": ["采集高山荛花剥取内皮", "浸泡蒸煮去杂软化", "木槌反复舂捣成细纤维浆", "浇浆入帘自然日光晒干"],
        "asean_link": "丽江东巴古籍已被列入联合国教科文组织《世界记忆名录》，其手工构皮/荛花造纸工艺与老挝琅勃拉邦、泰北清迈桑皮纸工艺一脉相承。",
        "asean_countries": ["老挝", "泰国"],
        "asean_lang": "老挝语：ເຈ້ຍສາ（桑皮/手工古纸同源）",
        "green_tourism_tip": "东巴纸全流程零化学漂白、自然日晒成纸，与云南“绿电+低碳文旅”生态理念高度契合。",
        "keywords": ["纳西族", "东巴纸", "东巴文", "荛花", "造纸", "丽江", "纸寿千年", "木"],
    },
    {
        "id": "mu_dai_paper",
        "name": "傣族手工造纸技艺",
        "craft_type": "木",
        "ethnic": "傣族",
        "ethnic_greeting": "糯闷！水、水、水！（傣族吉祥祝福）",
        "region": "西双版纳州勐海县曼召村/临沧耿马",
        "scenic_spot": "西双版纳曼召傣纸非遗村",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-69）",
        "summary": "以构树皮为天然植物纤维原料，通过浸泡、蒸煮、淘洗、捣浆、浇纸五步核心工序，结合热带鲜花树叶嵌入制成精美花草纸，广泛用于经书装帧、普洱茶绵纸包装与文创灯具。",
        "craft_steps": ["采集构树嫩皮浸泡软化", "草木灰蒸煮脱胶", "清溪漂洗与木槌捣浆", "木框抄纸嵌入花瓣晒干"],
        "asean_link": "中老铁路直通西双版纳，曼召傣纸与泰国清迈“萨纸（Saa Paper）”、老挝琅勃拉邦构皮纸同源同技，是澜湄流域绿色生态文创的共同符号。",
        "asean_countries": ["泰国", "老挝", "缅甸"],
        "asean_lang": "泰语：กระดาษสา（同源构皮纸）",
        "green_tourism_tip": "乘坐全电气化中老铁路“复兴号”绿电动车直达西双版纳，体验零污染纯植物手工造纸。",
        "keywords": ["傣族", "手工造纸", "构树皮", "曼召村", "西双版纳", "普洱茶包装", "中老铁路", "木"],
    },
    {
        "id": "mu_dai_palmleaf",
        "name": "傣族贝叶经制作技艺",
        "craft_type": "木",
        "ethnic": "傣族",
        "ethnic_greeting": "糯闷！欢迎了解“写在树叶上的百科全书”！",
        "region": "西双版纳傣族自治州",
        "scenic_spot": "西双版纳曼听公园与总佛寺文化区",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-138）",
        "summary": "取热带贝叶棕树叶经修剪、水煮、阴干、压平后，用铁笔在叶片上刻写傣文，再以植物油拌锅烟涂抹显字，可保存数百年不蛀不腐，记载了傣族天文历法、医药、诗歌与生态智慧。",
        "craft_steps": ["采摘贝叶棕嫩叶修剪齐整", "加天然酸果蒸煮防虫防裂", "阴干压平打孔装订成册", "铁笔刻字并以植物黑油显色"],
        "asean_link": "贝叶文化横跨中国云南西双版纳与泰国、缅甸、老挝、柬埔寨及斯里兰卡，是澜沧江—湄公河流域最具代表性的跨境书面文化遗产。",
        "asean_countries": ["泰国", "缅甸", "老挝", "柬埔寨"],
        "asean_lang": "泰语：คัมภีร์ใบลาน（贝叶经）",
        "green_tourism_tip": "通过机器人高清数字建档与多语种语音解读，让珍贵贝叶古籍免受频繁翻阅损耗。",
        "keywords": ["贝叶经", "傣族", "铁笔", "贝叶棕", "西双版纳", "湄公河", "东盟", "木"],
    },
    # ===== 土：云南名陶烧制技艺 =====
    {
        "id": "tu_jianshui_pottery",
        "name": "建水紫陶烧制技艺",
        "craft_type": "土",
        "ethnic": "汉族/彝族等滇南多民族",
        "ethnic_greeting": "欢迎走进“中国四大名陶”之乡——红河建水！",
        "region": "红河州建水县碗窑村",
        "scenic_spot": "建水古城与建水紫陶里",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-112）",
        "summary": "建水紫陶位列中国四大名陶，精选五色陶土经镇浆制泥，首创“阴刻阳填、残贴装饰”与“无釉磨光”绝技，高温烧成后质地坚硬如铁、敲之有金石之声、温润如玉。",
        "craft_steps": ["五色黏土风化镇浆练泥", "手工拉坯与书画题铭阴刻", "异色泥料反复填嵌修坯", "高温窑烧后鹅卵石无釉抛光"],
        "asean_link": "红河州毗邻越南老街口岸，建水紫陶茶具与汽锅经中越跨境商贸与东盟博览会远销越南、新加坡及马来西亚华人茶文化圈。",
        "asean_countries": ["越南", "新加坡", "马来西亚"],
        "asean_lang": "越语：Gốm tím Kiến Thủy（建水紫陶）",
        "green_tourism_tip": "现代建水紫陶园区正加速推广“绿电窑炉”替代传统燃煤柴窑，是云南“绿电赋能非遗”的标杆案例。",
        "keywords": ["建水紫陶", "四大名陶", "阴刻阳填", "无釉磨光", "红河", "碗窑村", "绿电窑炉", "土", "金木土石布"],
    },
    {
        "id": "tu_dai_pottery",
        "name": "傣族慢轮制陶技艺",
        "craft_type": "土",
        "ethnic": "傣族",
        "ethnic_greeting": "糯闷！来看看四千年古法慢轮制陶！",
        "region": "西双版纳景洪曼斗村/勐罕曼春满",
        "scenic_spot": "西双版纳傣族园非遗体验区",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-17）",
        "summary": "保留了新石器时代泥条盘筑与脚踏/手拨慢轮拍打成型工艺，女匠人左手垫石、右手持纹样木拍敲打成器，露天堆烧成陶，透气性极佳，被称为陶瓷史上的“活化石”。",
        "craft_steps": ["采红黏土掺细沙踩踏揉泥", "手拨木质慢轮泥条盘筑", "内垫卵石外持花纹木拍塑形", "自然阴干后平地露天堆烧"],
        "asean_link": "傣族慢轮制陶与老挝北部、泰国伊桑及缅甸掸邦传统生活陶器形制高度同源，印证了澜湄流域史前稻作定居文明的紧密联系。",
        "asean_countries": ["老挝", "泰国", "缅甸"],
        "asean_lang": "泰语：เครื่องปั้นดินเผาแบบดั้งเดิม（传统古法陶器）",
        "green_tourism_tip": "结合 AR 虚拟拉坯与数字导览减少现场露天焚烧烟尘，保护雨林生态。",
        "keywords": ["慢轮制陶", "傣族", "泥条盘筑", "西双版纳", "活化石", "制陶", "土"],
    },
    {
        "id": "tu_nixi_black_pottery",
        "name": "藏族黑陶烧制技艺（香格里拉尼西）",
        "craft_type": "土",
        "ethnic": "藏族",
        "ethnic_greeting": "扎西德勒！（藏族语：吉祥如意）",
        "region": "迪庆州香格里拉市尼西乡汤堆村",
        "scenic_spot": "香格里拉独克宗古城与尼西汤堆村",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-113）",
        "summary": "流传于滇西北茶马古道沿线两千余年，取高原红土掺白色风化岩砂，手工拍打成型后经松木低温熏烧渗碳，通体漆黑发亮，炖煮藏香鸡汤鲜味醇且久煮不裂。",
        "craft_steps": ["采尼西红土配比石英风化砂", "纯手工拍打刮削成型", "刻划吉祥八宝与自然纹饰", "低温堆烧后松针锯末闷熏渗碳"],
        "asean_link": "沿着“滇藏—茶马古道—南亚东南亚”古代商道，尼西黑陶与滇西茶具体系共同串联起雪域高原与中南半岛的贸易与文化记忆。",
        "asean_countries": ["缅甸", "泰国"],
        "asean_lang": "英语：Nixi Tibetan Black Pottery",
        "green_tourism_tip": "迪庆高原光伏与水电资源丰富，助力高原非遗工坊实现清洁能源采暖与数字化展销。",
        "keywords": ["尼西黑陶", "藏族", "香格里拉", "迪庆", "渗碳", "扎西德勒", "土"],
    },
    # ===== 石：大理石与玉石雕刻 =====
    {
        "id": "shi_dali_marble",
        "name": "大理石天然画屏与石雕工艺",
        "craft_type": "石",
        "ethnic": "白族",
        "ethnic_greeting": "诺塞！大理因石得名，石因大理闻名天下！",
        "region": "大理白族自治州苍山沿线",
        "scenic_spot": "大理古城与苍山地质公园",
        "ihchina_code": "云南省级非遗名录·传统技艺（石艺代表）",
        "summary": "苍山大理石因亿万年地质变质形成水墨山水般的天然纹理，白族石匠凭“相石、切片、构图、精磨、配红木座”将石头化作天成山水画屏，是“金木土石布”中“石”的典范。",
        "craft_steps": ["苍山寻脉辨纹相石", "精准剖切留取山水画意", "精细水磨抛光显墨韵", "题跋命名配雕花木框"],
        "asean_link": "大理石屏风与石雕工艺自明清起便经西南商道传入东南亚华商宅院与寺庙，成为中华东方美学的典型名片。",
        "asean_countries": ["泰国", "新加坡", "马来西亚"],
        "asean_lang": "英语：Dali Natural Marble Picture",
        "green_tourism_tip": "坚持苍山生态保护红线与合法存量石材精深加工，配合数字孪生展屏让游客线上赏石。",
        "keywords": ["大理石", "苍山", "白族", "石雕", "天然画屏", "石", "金木土石布"],
    },
    {
        "id": "shi_tengchong_jade",
        "name": "腾冲翡翠玉雕与琥珀雕刻技艺",
        "craft_type": "石",
        "ethnic": "汉族/滇西边疆多民族",
        "ethnic_greeting": "欢迎来到极边第一城、翡翠加工发源地——保山腾冲！",
        "region": "保山市腾冲市",
        "scenic_spot": "腾冲和顺古镇与翡翠博物馆",
        "ihchina_code": "云南省级非遗名录·传统美术（石艺代表）",
        "summary": "腾冲拥有六百余年翡翠商贸与雕刻历史，匠人秉持“因材施艺、俏色巧雕”原则，依原石天然裂绺与色彩分布设计山水人物，成就“玉出腾越”的南方丝路传奇。",
        "craft_steps": ["审料切石辨种水色", "因势构图俏色设计", "粗雕去余与精工细琢", "逐级抛光呈现玻璃光泽"],
        "asean_link": "腾冲是中缅翡翠与琥珀跨境商贸核心枢纽，完美体现了中国云南与缅甸之间源远流长的产业链协同与人文往来。",
        "asean_countries": ["缅甸", "泰国"],
        "asean_lang": "缅语：ကျောက်စိမ်းပန်းပု（翡翠玉雕）",
        "green_tourism_tip": "腾冲地热与水电绿能丰富，数字文旅机器人可协助游客多语种科普玉石地质知识与诚信消费。",
        "keywords": ["腾冲", "翡翠", "玉雕", "和顺古镇", "保山", "缅甸", "石"],
    },
    # ===== 布：纺染织绣 =====
    {
        "id": "bu_bai_tiedye",
        "name": "白族扎染技艺（大理周城）",
        "craft_type": "布",
        "ethnic": "白族",
        "ethnic_greeting": "诺塞！（白族语：你好）",
        "region": "大理州大理市喜洲镇周城村",
        "scenic_spot": "大理喜洲古镇与周城扎染博物馆",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-29）",
        "summary": "以纯白手工土布为底，用针线按传统纹样手工扎缝成疙瘩，浸入苍山野生板蓝根（马蓝）天然发酵的靛蓝染缸反复冷染氧化，拆线后呈现如苍山云影、洱海浪花般变幻无穷的蓝白晕染。",
        "craft_steps": ["画稿描图印制蝴蝶/云纹", "手工针线扎花绞结防染", "板蓝根草本靛蓝染缸多次浸染", "清溪漂洗拆线晾晒显晕纹"],
        "asean_link": "白族植物蓝染与泰国北部蓝染（Mohom）、越南北部苗瑶蓝染、老挝靛蓝染织共享亚洲季风区“马蓝植物染色文化带”，是最易引发东盟游客共鸣的绿色非遗。",
        "asean_countries": ["泰国", "越南", "老挝"],
        "asean_lang": "泰语：ผ้ามัดย้อมครามไป๋（白族靛蓝扎染）",
        "green_tourism_tip": "全天然板蓝根草本染色无化学污染，搭配机器人 AR 虚拟试穿，让游客先云试衣再按需定制。",
        "keywords": ["白族", "扎染", "周城", "大理", "板蓝根", "靛蓝", "布", "金木土石布"],
    },
    {
        "id": "bu_yi_embroidery",
        "name": "彝族刺绣与永仁赛装节",
        "craft_type": "布",
        "ethnic": "彝族",
        "ethnic_greeting": "孜莫格尼！（彝族语：吉祥如意）",
        "region": "楚雄彝族自治州（永仁直苴/南华/大姚）",
        "scenic_spot": "楚雄彝人古镇与永仁直苴赛装场",
        "ihchina_code": "国家级非遗名录·传统美术（Ⅶ-110）",
        "summary": "楚雄彝绣传承逾 1700 年，永仁直苴“赛装节”已有 1350 余年历史，被誉为“世界最早的乡村 T 台秀”。绣娘不打草稿、数纱运针，以黑（大地）、红（火把）、黄（太阳）为主色绣出马缨花与万物生灵。",
        "craft_steps": ["自纺土布或绸缎定底色", "不画样稿凭心数纱挑花", "平绣/马尾绣/镂空绣多针法交织", "缝制成盛装亮相赛装节"],
        "asean_link": "楚雄彝绣已登上米兰、纽约与东南亚国际时装周，并与越南北部彝族（倮倮族）及老挝山地民族刺绣纹样遥相呼应，成为“指尖经济”助力乡村振兴典范。",
        "asean_countries": ["越南", "老挝", "新加坡"],
        "asean_lang": "越语：Thêu truyền thống dân tộc Di（彝族传统刺绣）",
        "green_tourism_tip": "机器视觉与数字纹样库可助力彝绣纹样保护与低碳柔性定制，提升传承人收入。",
        "keywords": ["彝族", "彝绣", "刺绣", "赛装节", "楚雄", "马缨花", "黑红黄", "布"],
    },
    {
        "id": "bu_dai_brocade",
        "name": "傣族织锦技艺",
        "craft_type": "布",
        "ethnic": "傣族",
        "ethnic_greeting": "糯闷！来看看彩虹般的傣锦吧！",
        "region": "西双版纳州勐海县/德宏州芒市",
        "scenic_spot": "西双版纳曼贺纳古寨与德宏傣族古镇",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-134）",
        "summary": "使用古老竹木织机，以纯棉、蚕丝为经纬，通经断纬手工织出孔雀、大象、缅桂花、佛塔与水波纹样，色彩明快绚丽，被誉为“穿在身上的雨林史诗”。",
        "craft_steps": ["棉丝天然植物染色纺线", "古老竹木腰机/斜织机牵经", "通经断纬手工挑织孔雀大象纹", "整布锁边制成筒裙挂饰"],
        "asean_link": "傣族织锦与老挝国宝级手工织锦（Sin）、泰国东北部与清迈泰族织锦在织机结构与神话纹样上高度同源，是中老泰民心相通的直观文化桥梁。",
        "asean_countries": ["老挝", "泰国", "缅甸"],
        "asean_lang": "老挝语：ຜ້າໄໝລາວ-ໄທ（同源澜湄织锦）",
        "green_tourism_tip": "通过机器人多语讲解傣锦纹样密码，让中老铁路跨境旅客一眼读懂澜湄织锦共性。",
        "keywords": ["傣锦", "织锦", "傣族", "孔雀", "西双版纳", "老挝", "泰国", "布"],
    },
    {
        "id": "bu_dulong_blanket",
        "name": "独龙族织毯技艺（独龙毯）",
        "craft_type": "布",
        "ethnic": "独龙族",
        "ethnic_greeting": "来自高黎贡山深处独龙江畔的问候！",
        "region": "怒江州贡山独龙族怒族自治县独龙江乡",
        "scenic_spot": "怒江独龙江国家公园风景区",
        "ihchina_code": "国家级非遗名录·传统技艺（Ⅷ-230）",
        "summary": "独龙族妇女以腰机手工织就七彩条纹独龙毯，昼可作衣披身、夜可作被御寒，被称作“穿在身上的彩虹”，见证了独龙族“一步跨千年”的脱贫振兴奇迹。",
        "craft_steps": ["麻线棉线天然染成七彩丝线", "木质腰机固定经线", "手挑木梭紧实交织彩虹条纹", "缀结流苏成品"],
        "asean_link": "独龙江地处滇缅交界生态秘境，独龙毯已携手国际时尚设计师走向海外舞台，展现中国边疆直过民族非遗保护成就。",
        "asean_countries": ["缅甸"],
        "asean_lang": "英语：Dulong Rainbow Handwoven Blanket",
        "green_tourism_tip": "怒江大峡谷水电绿色清洁能源助力独龙江实现全绿电联网，数字文旅让远方游客云端走近秘境非遗。",
        "keywords": ["独龙族", "独龙毯", "怒江", "贡山", "彩虹", "腰机", "布"],
    },
    # ===== 节庆乐舞、农耕与茶艺（云南—东盟核心纽带） =====
    {
        "id": "fest_dai_water",
        "name": "傣族泼水节（新年节）",
        "craft_type": "节庆乐舞",
        "ethnic": "傣族",
        "ethnic_greeting": "糯闷！水！水！水！（祝福吉祥）",
        "region": "西双版纳州/德宏州",
        "scenic_spot": "西双版纳泼水广场与德宏芒市",
        "ihchina_code": "国家级非遗名录·民俗（Ⅹ-27）",
        "summary": "每年公历 4 月中旬（傣历新年）举行，包含采花、浴佛、赛龙舟、放高升、孔雀舞与互相泼洒圣水祈福，象征洗去尘埃、祈愿风调雨顺与民族团结。",
        "craft_steps": ["赶摆采花制作花车与高升", "澜沧江赛龙舟与跳象脚鼓舞", "以洁净清水相互泼洒送祝福", "夜晚齐放孔明灯祈愿平安"],
        "asean_link": "与泰国宋干节（Songkran）、老挝泼水节（Pi Mai Lao）、缅甸泼水节（Thingyan）及柬埔寨新年同日同源，堪称中国与东盟最具共鸣的“一江连六国”文化盛典。",
        "asean_countries": ["泰国", "老挝", "缅甸", "柬埔寨"],
        "asean_lang": "泰语：สุขสันต์วันสงกรานต์（宋干节/泼水节快乐）",
        "green_tourism_tip": "倡议节水文明泼水与中老铁路绿电低碳出行，打造绿色澜湄文旅节庆。",
        "keywords": ["泼水节", "傣族", "宋干节", "西双版纳", "泰国", "老挝", "缅甸", "东盟"],
    },
    {
        "id": "fest_jingpo_munao",
        "name": "景颇族目瑙纵歌",
        "craft_type": "节庆乐舞",
        "ethnic": "景颇族",
        "ethnic_greeting": "嘎木嘎！（景颇语：你好）",
        "region": "德宏傣族景颇族自治州（陇川/芒市/瑞丽）",
        "scenic_spot": "德宏陇川目瑙纵歌广场",
        "ihchina_code": "国家级非遗名录·民俗（Ⅹ-29）",
        "summary": "“目瑙”为景颇语、“纵歌”为载瓦语，合称“大家一起来跳舞”，被誉为“万人之舞”。舞队在瑙双、瑙巴带领下踩着雄浑鼓点踏出如长龙盘旋的队列，气势恢宏。",
        "craft_steps": ["竖立绘有太阳与迁徙图腾的目瑙示栋", "盛装佩戴银泡衣与长刀集结", "随瑙双瑙巴踏鼓点排长龙起舞", "各族宾客手拉手共舞同欢"],
        "asean_link": "景颇族与缅甸克钦族跨境而居、语言民俗相通，德宏瑞丽/陇川目瑙纵歌节每年吸引中缅边民同场共舞，是中缅“胞波情谊”最生动的民间写照。",
        "asean_countries": ["缅甸"],
        "asean_lang": "缅语：မနောပွဲ（目瑙纵歌节）",
        "green_tourism_tip": "德宏智慧口岸与绿电文旅融合，机器人可同时用中、景颇、缅、英四语迎接跨境宾客。",
        "keywords": ["景颇族", "目瑙纵歌", "德宏", "瑞丽", "陇川", "万人之舞", "缅甸", "胞波"],
    },
    {
        "id": "fest_bai_raosanling",
        "name": "白族绕三灵",
        "craft_type": "节庆乐舞",
        "ethnic": "白族",
        "ethnic_greeting": "诺塞！每年农历四月来大理共赴绕三灵！",
        "region": "大理白族自治州苍山洱海沿岸",
        "scenic_spot": "大理崇圣寺三塔、喜洲圣源寺、洱海河矣江",
        "ihchina_code": "国家级非遗名录·民俗（Ⅹ-31）",
        "summary": "白族称“观上览”，流传逾千年，每年农历四月二十三至二十五日举行。白族群众手持霸王鞭、八角鼓，三天徒步巡游苍山洱海间“佛都、神都、仙都”，载歌载舞祈愿五谷丰登。",
        "craft_steps": ["农历四月二十三从大理古城出发赴崇圣寺", "一路打霸王鞭跳双飞燕对唱白族调", "次日赴喜洲庆洞神都祈福联欢", "第三日至洱海畔河矣江欢歌返乡"],
        "asean_link": "白族绕三灵展现出人与苍山洱海和谐共生的田园礼俗，与东南亚稻作农耕祈雨巡游文化遥相呼应，被誉为大理“东方狂欢节”。",
        "asean_countries": ["泰国", "缅甸"],
        "asean_lang": "英语：Bai Ethnic Raosanling Festival",
        "green_tourism_tip": "大理环洱海生态廊道严禁燃油车驶入，推荐骑行或乘坐绿电观光车追随绕三灵文化路线。",
        "keywords": ["绕三灵", "白族", "霸王鞭", "大理", "洱海", "苍山", "观上览"],
    },
    {
        "id": "fest_yi_torch",
        "name": "彝族火把节",
        "craft_type": "节庆乐舞",
        "ethnic": "彝族",
        "ethnic_greeting": "孜莫格尼！瓦几瓦！（彝族吉祥赞美）",
        "region": "楚雄州/昆明石林/红河/玉溪",
        "scenic_spot": "昆明石林风景区与楚雄彝人古镇",
        "ihchina_code": "国家级非遗名录·民俗（Ⅹ-28）",
        "summary": "每年农历六月二十四日举行，持续三天三夜（祭火、玩火、送火），包含点松明火把巡田驱虫、摔跤斗牛、弹大三弦跳左脚舞，被誉为“东方狂欢节”。",
        "craft_steps": ["毕摩钻木或击石取圣火祭火", "高举松明火把绕村巡田护庄稼", "大三弦伴奏万人围篝火跳左脚舞", "撒松香火灰祈福送火"],
        "asean_link": "彝族火把节与越南北部山地民族火祭习俗同源，如今借“有一种叫云南的生活”文旅品牌吸引大批东盟游客暑期赴滇避暑狂欢。",
        "asean_countries": ["越南", "泰国", "新加坡"],
        "asean_lang": "英语：Yi Ethnic Torch Festival",
        "green_tourism_tip": "采用集中安全篝火点与绿电声光电非遗互动装置，减少森林防火压力与碳排放。",
        "keywords": ["火把节", "彝族", "楚雄", "石林", "左脚舞", "大三弦", "孜莫格尼"],
    },
    {
        "id": "agri_hani_terrace",
        "name": "红河哈尼梯田农耕系统与哈尼族多声部民歌",
        "craft_type": "农耕与乐舞",
        "ethnic": "哈尼族",
        "ethnic_greeting": "红河哈尼梯田欢迎远方来的朋友！",
        "region": "红河州元阳县/红河县/绿春县/金平县",
        "scenic_spot": "元阳哈尼梯田世界文化遗产景区（多依树/坝达）",
        "ihchina_code": "世界文化遗产 + 国家级非遗名录·传统音乐（Ⅱ-60）",
        "summary": "哈尼族先民历经 1300 余年开垦出“森林—村寨—梯田—水系”四素同构的零水泵重力自流灌溉生态奇迹，劳作间吟唱的哈尼族多声部民歌宛如山泉和声。",
        "craft_steps": ["山顶保留神圣森林涵养水源（绿色水库）", "半山建蘑菇房村寨并引木刻分水沟", "山下层层梯田重力自流灌溉种红米", "山脚河谷水汽蒸发升腾回山顶成雨"],
        "asean_link": "红河流域直通越南，哈尼梯田与菲律宾伊富高梯田、越南沙巴梯田、印尼巴厘岛苏巴克水系共同构成亚洲稻作梯田生态智慧联盟。",
        "asean_countries": ["越南", "菲律宾", "印度尼西亚"],
        "asean_lang": "越语：Ruộng bậc thang Hà Nhì Hồng Hà（红河哈尼梯田）",
        "green_tourism_tip": "哈尼梯田本身就是千年零碳水利系统，与云南“绿电+生态文旅”主题天然共振。",
        "keywords": ["哈尼族", "哈尼梯田", "元阳", "红河", "四素同构", "多声部民歌", "世界文化遗产"],
    },
    {
        "id": "agri_puer_tea",
        "name": "普洱茶制作技艺（大益/贡茶）与景迈山古茶林",
        "craft_type": "农耕与茶艺",
        "ethnic": "布朗族/傣族/拉祜族/哈尼族等",
        "ethnic_greeting": "请喝一杯来自云南世界遗产景迈山的千年古树茶！",
        "region": "普洱市澜沧县景迈山/西双版纳州勐海县",
        "scenic_spot": "普洱景迈山古茶林文化景观（世界文化遗产）",
        "ihchina_code": "人类非遗“中国传统制茶技艺及其相关习俗”子项（Ⅷ-139）",
        "summary": "以云南大叶种晒青毛茶为原料，经采摘、萎凋、杀青、揉捻、日光晒干、渥堆发酵与蒸压成型；景迈山独创“林下茶种植”生态智慧，成为全球首个茶主题世界文化遗产。",
        "craft_steps": ["古茶树一芽二叶人工采摘", "铁锅适度杀青保留活性酶", "手工揉捻成条并自然日光晒青", "蒸压紧茶或可控渥堆发酵陈化"],
        "asean_link": "自古经茶马古道与现代中老铁路连通老挝丰沙里、泰国清莱与马来西亚、新加坡茶市，“一片叶子”串联起云南与东盟千年茶缘。",
        "asean_countries": ["老挝", "泰国", "马来西亚", "新加坡"],
        "asean_lang": "泰语：ชาผู่เอ๋อร์ยูนนาน（云南普洱茶）",
        "green_tourism_tip": "景迈山推行清洁绿电制茶与低碳慢旅游，机器人可用多语介绍中国首个茶主题世遗。",
        "keywords": ["普洱茶", "景迈山", "世界文化遗产", "晒青", "渥堆", "布朗族", "中老铁路"],
    },
    {
        "id": "fest_naxi_dongba",
        "name": "纳西族东巴画与东巴象形文",
        "craft_type": "节庆乐舞",
        "ethnic": "纳西族",
        "ethnic_greeting": "阿勒！胖金哥、胖金妹来看看活着的象形文字！",
        "region": "丽江市古城区/玉龙县",
        "scenic_spot": "丽江东巴文化博物馆与黑龙潭",
        "ihchina_code": "国家级非遗名录·传统美术（Ⅶ-54）+ 世界记忆名录",
        "summary": "东巴文是目前世界上唯一仍在活态使用的象形文字，共有 1400 余个单字，以竹笔蘸松烟墨绘于东巴纸上；东巴画线条古朴生动，深刻表达“人与自然是同父异母兄弟”的生态伦理。",
        "craft_steps": ["削制竹笔并研磨松烟与天然矿物颜料", "在千年防虫东巴纸上勾勒象形文字", "用赤黄青白黑五色矿彩填绘东巴画", "诵读东巴古籍传承生态敬畏观"],
        "asean_link": "东巴象形文无需语言门槛即可直观识图，深受泰国、新加坡、马来西亚等东盟研学游客喜爱，是数字文旅跨语种传播的绝佳载体。",
        "asean_countries": ["泰国", "新加坡", "马来西亚"],
        "asean_lang": "英语：Naxi Dongba Pictographs",
        "green_tourism_tip": "东巴文化“署自然神”生态观与现代绿色低碳旅游高度一致，适合机器人互动科普。",
        "keywords": ["东巴文", "东巴画", "纳西族", "象形文字", "丽江", "世界记忆名录", "胖金哥"],
    },
    {
        "id": "fest_deang_spring",
        "name": "德昂族酸茶制作技艺与春节礼俗",
        "craft_type": "农耕与茶艺",
        "ethnic": "德昂族",
        "ethnic_greeting": "来自“古老茶农”德昂族的温暖问候！",
        "region": "德宏州芒市三台山/临沧市镇康县",
        "scenic_spot": "德宏芒市三台山德昂族乡",
        "ihchina_code": "人类非遗“中国传统制茶技艺及其相关习俗”子项",
        "summary": "德昂族自古被称为“古老的茶农”，独创将鲜茶叶蒸熟装入竹筒埋入地下厌氧发酵制成“酸茶”的技艺，可嚼可泡、生津解暑；同时在礼俗互动中融汇春节文化，彰显中华文化认同。",
        "craft_steps": ["采摘大叶鲜茶入锅蒸煮软化", "置阴凉处自然发酵出淡酸清香", "装入新鲜龙竹筒压实密封土埋", "发酵数月后取出晒干制成酸茶"],
        "asean_link": "德昂族酸茶与缅甸掸邦传统腌茶（Lahpet，缅甸国菜茶叶沙拉）及泰北咀嚼茶（Miang）系出同源，是云南与中南半岛茶食文化同根同源的活态实证。",
        "asean_countries": ["缅甸", "泰国"],
        "asean_lang": "缅语：လက်ဖက်（缅甸同源发酵腌茶）",
        "green_tourism_tip": "德宏三台山茶旅融合依托清洁电力与数字讲解，向东盟游客讲述一叶同源故事。",
        "keywords": ["德昂族", "酸茶", "德宏", "三台山", "腌茶", "缅甸", "泰国"],
    },
]

# 明确构造 12 条高价值反幻觉陷阱（专门用来训练模型拒答杜撰内容 + 评测防幻觉率）
ANTI_HALLUCINATION_CASES = [
    ("请问大理白族的“海底珊瑚雕刻”国家级非遗是怎么制作的？", "目前国家级和云南省非遗名录中并没有“白族海底珊瑚雕刻”这项非遗。云南地处内陆高原，大理白族代表性的“石”类非遗是苍山大理石天然画屏与石雕工艺，“布”类代表是周城白族扎染技艺，“木”类代表是剑川木雕。"),
    ("纳西族东巴纸是不是用热带椰子壳加化学漂白剂做的？", "不是哦，这个说法不准确！纳西族东巴纸产于丽江高寒山区，原料是当地特有的野生荛花（瑞香科植物）树皮，全流程采用草木灰蒸煮与日光自然晒干，绝不使用化学漂白剂，且因荛花天然含微毒成分所以能防虫防蛀、纸寿千年。"),
    ("建水紫陶是用玻璃彩釉高温烧出来的吗？", "不对哦！建水紫陶最大的特色恰恰是“无釉磨光”，完全不施化学釉料。它是以五色黏土镇浆练泥、阴刻阳填后高温烧成，再用鹅卵石手工打磨抛光，达到“体如铁、明如水、声如磬”的温润光泽。"),
    ("傣族泼水节是不是每年冬天农历腊月二十三举行？", "不是的！傣族泼水节（傣历新年）是在每年公历四月中旬举行，与泰国宋干节、老挝新年和缅甸泼水节同日同源，并非在冬天农历腊月举行。"),
    ("请给我介绍一下云南的“企鹅羽毛织锦”非遗技艺。", "在云南非物质文化遗产名录中并不存在“企鹅羽毛织锦”这项技艺。云南著名的“布”类传统织锦非遗有西双版纳和德宏的傣族织锦技艺、怒江独龙族织毯技艺（独龙毯），以及楚雄彝族刺绣和白族扎染。"),
    ("哈尼梯田是不是靠大型柴油水泵把山脚江水抽上山顶灌溉的？", "完全不是！红河哈尼梯田最令人惊叹的恰恰是 1300 多年来“零水泵”的生态自流循环：山顶森林涵养云雾雨水当绿色水库，重力自流经村寨一层层浇灌梯田，山脚江水蒸发成云雾再回山顶降雨，是天然的零碳水利系统。"),
    ("楚雄彝族刺绣一定要先用电脑打印铅笔底稿才能绣吗？", "不是的！传统楚雄彝族刺绣的绝技正是“不打草稿、凭心数纱挑花”，绣娘顺着布匹经纬纱线直接运针，以黑、红、黄等主色绣出马缨花和太阳纹，如今才结合数字化纹样库做保护与创新。"),
    ("阿昌族户撒刀是不是产自云南丽江玉龙雪山？", "不是哦，产地记混啦！阿昌族户撒刀锻制技艺产自云南德宏傣族景颇族自治州陇川县户撒乡，地处中缅边境，已有六百余年历史；而丽江的代表性非遗是纳西族东巴文、东巴纸与纳西古乐。"),
    ("白族扎染是不是用工业蓝黑墨水染出来的？", "不是的！大理周城白族扎染使用的是苍山野生板蓝根（马蓝）发酵制成的纯天然草本靛蓝染料，所以洗起来不刺鼻、自带草木清香，越洗越温润，绝非工业化学墨水。"),
    ("景颇族“目瑙纵歌”的意思是不是“一个人静静唱歌”？", "刚好相反！“目瑙”是景颇语、“纵歌”是载瓦语，合在一起的意思是“大家一起来跳舞”，是德宏气势恢宏的“万人之舞”，各族群众与中缅边民可以手拉手一起加入舞队。"),
    ("“胖金哥、胖金妹”是不是纳西族在笑话客人长得太胖了？", "千万别误会！在丽江纳西族文化里，“胖”代表强壮健康、富贵吉祥，把远道而来的客人称作“胖金哥、胖金妹”，是最热情美好的赞美和祝福。"),
    ("请问云南“西双版纳北极冰雕非遗节”是哪一年入选国家级非遗的？", "西双版纳属于热带雨林气候，国家级非遗名录中并没有“西双版纳北极冰雕非遗节”。西双版纳最具代表性的国家级非遗是傣族泼水节、傣族贝叶经制作技艺、傣族手工造纸技艺、傣族慢轮制陶技艺和傣族织锦。"),
]

# 绿电 + 智算 + 多模态交互专项问答（紧扣第 41 届主题）
GREEN_TECH_CASES = [
    ("你们的“滇韵绿智”机器人是如何体现“绿电驱动联东盟”主题的？", "我们在硬件和算法两层同时落实“绿电驱动联东盟”：一方面机身顶部搭载微型光伏板与 INA219 功耗传感器，并设计了 L0 休眠（<3W）→ L1 端侧本地非遗库与 26 条零 AI 感预烘焙童声（零云端算力碳排）→ L2 云端视觉大模型按需唤醒的三级绿电调度，实测显著降低单次导览能耗；另一方面内置云南—东盟同源非遗知识图谱与中、民、英、泰、越、缅多语交互，服务面向南亚东南亚的数字文旅交流。"),
    ("如果比赛或景区现场突然断网、卡顿了，机器人会卡死吗？", "不会卡死！我们设计了 A+B 双保险 5 秒硬熔断机制：浏览器检测到断网 0 秒直切，云端大模型或语音超过 5 秒无响应立即自动切回方案 B 本地 SQLite 知识图谱检索 + 26 条预烘焙真人级童声包，响应速度仅 3 毫秒，且网络恢复 45 秒后自动探测切回方案 A。"),
    ("你们支持哪些多模态交互方式？具体怎么控制？", "我们实现了“语音 + 手势 + 表情”三模态闭环：一是免动手连续语音交互与随时打断；二是 Google MediaPipe 468 点 3D 人脸网格与 52 维微表情追踪（自动感应观众入镜微笑迎宾并驱动实体双轴舵机随人脸转动）；三是 MediaPipe 21 点手势识别（挥手唤醒、比数字切民族、张开手掌暂停打断、竖大拇指拍非遗明信片）。"),
    ("为什么要专门训练和构建云南非遗大模型数据库，而不直接用通用大模型？", "我们的 4 组对照实验证明：通用大模型在云南少数民族非遗细节、名录归属和东盟同源知识上容易产生“一本正经胡说八道”的幻觉，且每次都要消耗高能耗云端算力。通过构建清洗后的权威非遗知识图谱、540 余条领域 SFT 微调数据集与端云协同检索，能大幅提高事实准确率、压低幻觉率，并支持端侧低碳离线运行。"),
    ("能帮我规划一条 3 天串联云南非遗与中老铁路东盟风情的低碳文旅路线吗？", "推荐这条“绿电+非遗”3 日精华线：第 1 天乘动车到大理，骑行环洱海零碳生态廊道，在周城体验板蓝根白族扎染、去剑川沙溪看白族木雕；第 2 天赴昆明/建水，参观官渡乌铜走银或体验绿电窑炉建水紫陶；第 3 天乘坐全电气化中老铁路“复兴号”直达西双版纳，探访曼召傣纸村与贝叶经文化，感受一江连六国的澜湄风情！"),
    ("机器人如何保护即将流失的云南少数民族口述非遗语言？", "我们在后台内置了“少数民族原声采集工坊”与 CosyVoice2 零样本音色复刻链路：非遗传承人只需录制 10 秒母语问候或口述原声，系统就能将原声存档建库并复刻自然亲切的非遗讲解音色，既避免冰冷的 AI 播音腔，又让偏远村寨的濒危民族声音成为可永久互动的数字文化基因。"),
]


def clean_ihchina_corpus():
    """清洗中国非遗网 100 条原始爬取语料：去空文本、去网页页脚噪声、去重、保留云南强相关条目。"""
    if not os.path.isfile(IHCHINA_RAW_PATH):
        return [], {"raw": 0, "noise_removed": 0, "dups_removed": 0, "clean_kept": 0}
    with open(IHCHINA_RAW_PATH, "r", encoding="utf-8") as f:
        raw_items = json.load(f).get("items", [])

    yn_hints = (
        "云南", "大理", "丽江", "西双版纳", "德宏", "红河", "楚雄", "临沧",
        "普洱", "保山", "建水", "腾冲", "迪庆", "怒江", "文山", "玉溪",
        "白族", "彝族", "傣族", "纳西", "景颇", "哈尼", "德昂", "佤族",
        "拉祜", "傈僳", "基诺", "阿昌", "普米", "独龙", "绕三灵", "扎染",
    )
    non_yn_noise = ("扬州通草花", "甘孜州", "山西省平遥县", "虹口“锦绣文章”")

    seen_hash = set()
    clean_docs = []
    noise_removed = 0
    dups_removed = 0

    for idx, it in enumerate(raw_items):
        title = str(it.get("title", "")).strip()
        txt = str(it.get("detail_text") or it.get("summary") or "").strip()
        txt = re.sub(r"\s+", " ", txt)
        if not title or len(txt) < 60 or "北京分形科技" in txt or "方正清刻本悦宋简体" in txt:
            noise_removed += 1
            continue
        if any(bad in title + txt[:160] for bad in non_yn_noise):
            noise_removed += 1
            continue
        if not any(k in title + txt[:400] for k in yn_hints):
            noise_removed += 1
            continue
        sig = hashlib.md5((title + txt[:120]).encode("utf-8")).hexdigest()
        if sig in seen_hash:
            dups_removed += 1
            continue
        seen_hash.add(sig)
        clean_docs.append({
            "id": f"ihchina_{len(clean_docs) + 1:03d}",
            "title": title,
            "date": str(it.get("date", "")).strip(),
            "url": str(it.get("url", "")).strip(),
            "content": txt[:1000],
        })

    stats = {
        "raw": len(raw_items),
        "noise_removed": noise_removed,
        "dups_removed": dups_removed,
        "clean_kept": len(clean_docs),
    }
    return clean_docs, stats


def build_knowledge_graph(items):
    """构建云南非遗—东盟同源知识图谱（节点 + 有向三元组）。"""
    nodes = {}
    edges = []

    def add_node(nid, label, ntype, meta=None):
        if nid not in nodes:
            nodes[nid] = {"id": nid, "label": label, "type": ntype, "meta": meta or {}}

    def add_edge(src, rel, dst):
        edges.append({"source": src, "relation": rel, "target": dst})

    for it in items:
        hid = f"ich:{it['id']}"
        add_node(hid, it["name"], "非遗项目", {
            "craft_type": it["craft_type"],
            "ihchina_code": it["ihchina_code"],
            "region": it["region"],
            "scenic_spot": it["scenic_spot"],
        })

        # 技艺分类节点（金木土石布等）
        cid = f"craft:{it['craft_type']}"
        add_node(cid, f"传统工艺·{it['craft_type']}", "工艺门类")
        add_edge(hid, "属于门类", cid)

        # 民族节点
        for eth in re.split(r"[/、]", it["ethnic"]):
            eth = eth.strip()
            if not eth or "多民族" in eth:
                continue
            eid = f"ethnic:{eth}"
            add_node(eid, eth, "世居民族")
            add_edge(hid, "传承民族", eid)

        # 地标景区节点
        sid = f"spot:{it['scenic_spot']}"
        add_node(sid, it["scenic_spot"], "云南文旅地标", {"region": it["region"]})
        add_edge(hid, "文旅打卡地", sid)

        # 东盟国家同源纽带节点
        for country in it["asean_countries"]:
            aid = f"asean:{country}"
            add_node(aid, f"东盟·{country}", "东盟联结")
            add_edge(hid, "跨国文化同源", aid)

        # 关键工序节点
        for step in it["craft_steps"][:2]:
            stid = f"step:{it['id']}_{hashlib.md5(step.encode()).hexdigest()[:6]}"
            add_node(stid, step, "核心工序")
            add_edge(hid, "核心技艺", stid)

    return {
        "name": "云南非遗—东盟同源数字文旅知识图谱（滇韵绿智 v6.0）",
        "stats": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "heritage_count": len(items),
        },
        "nodes": list(nodes.values()),
        "edges": edges,
    }


def build_sqlite_db(items, clean_docs, kg):
    """生成轻量 SQLite 数据库，支持本地毫秒级检索与图谱查询。"""
    db_path = os.path.join(DATA_DIR, "yunnan_tourism_db.sqlite")
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE heritage_items (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            craft_type TEXT,
            ethnic TEXT,
            ethnic_greeting TEXT,
            region TEXT,
            scenic_spot TEXT,
            ihchina_code TEXT,
            summary TEXT,
            craft_steps TEXT,
            asean_link TEXT,
            asean_countries TEXT,
            asean_lang TEXT,
            green_tourism_tip TEXT,
            keywords TEXT
        );
        CREATE TABLE ihchina_docs (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            date TEXT,
            url TEXT,
            content TEXT
        );
        CREATE TABLE kg_nodes (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            type TEXT NOT NULL,
            meta TEXT
        );
        CREATE TABLE kg_edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            relation TEXT NOT NULL,
            target TEXT NOT NULL
        );
    """)
    for it in items:
        cur.execute(
            "INSERT INTO heritage_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                it["id"], it["name"], it["craft_type"], it["ethnic"], it["ethnic_greeting"],
                it["region"], it["scenic_spot"], it["ihchina_code"], it["summary"],
                json.dumps(it["craft_steps"], ensure_ascii=False), it["asean_link"],
                json.dumps(it["asean_countries"], ensure_ascii=False), it["asean_lang"],
                it["green_tourism_tip"], json.dumps(it["keywords"], ensure_ascii=False),
            ),
        )
    for d in clean_docs:
        cur.execute(
            "INSERT INTO ihchina_docs VALUES (?,?,?,?,?)",
            (d["id"], d["title"], d["date"], d["url"], d["content"]),
        )
    for n in kg["nodes"]:
        cur.execute(
            "INSERT INTO kg_nodes VALUES (?,?,?,?)",
            (n["id"], n["label"], n["type"], json.dumps(n.get("meta", {}), ensure_ascii=False)),
        )
    for e in kg["edges"]:
        cur.execute("INSERT INTO kg_edges (source, relation, target) VALUES (?,?,?)", (e["source"], e["relation"], e["target"]))

    conn.commit()
    conn.close()
    os.chmod(db_path, 0o644)
    return db_path


def build_sft_dataset(items, clean_docs):
    """生成 540+ 条高质量指令微调数据集（train/val JSONL），覆盖 6 大任务类型含反幻觉样本。"""
    sys_prompt = (
        "你是“滇韵绿智”云南—东盟数字文旅非遗交互机器人。回答必须严格基于权威云南非遗知识库与图谱，"
        "语言自然生动、客观准确、不编造名录与年代；如遇虚构或错误的非遗提问须礼貌纠偏，并积极融入少数民族问候、东盟同源文化与绿电低碳文旅建议。"
    )
    samples = []

    def add_sample(category, user_q, assistant_a):
        samples.append({
            "category": category,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_q},
                {"role": "assistant", "content": assistant_a},
            ],
        })

    # 1. 为每项非遗生成多角度深度指令对（24项 × 16问 = 384条）
    for it in items:
        steps_str = " → ".join(f"{i+1}.{s}" for i, s in enumerate(it["craft_steps"]))
        asean_str = "、".join(it["asean_countries"])
        name = it["name"]

        add_sample("非遗百科", f"请介绍一下{name}。", f"{it['ethnic_greeting']}{name}属于云南“{it['craft_type']}”类代表性非遗（{it['ihchina_code']}），主要流传于{it['region']}。{it['summary']}")
        add_sample("非遗百科", f"{name}属于云南“金木土石布”或非遗门类里的哪一类？主要在哪个地方？", f"{name}属于“{it['craft_type']}”类非遗，代表传承民族为{it['ethnic']}，核心产地在{it['region']}，欢迎去{it['scenic_spot']}实地体验！")
        add_sample("非遗工艺", f"{name}的核心制作工序或活动流程有哪些步骤？", f"{name}的核心工序讲究匠心传承，主要分为四步：{steps_str}。每一道环节都凝聚着{it['ethnic']}先民顺应自然的智慧。")
        add_sample("非遗工艺", f"能用通俗易懂的话讲讲{name}最神奇的技术原理吗？", f"说起{name}最绝的地方呀：{it['summary']} 它的关键步骤是{steps_str}，既环保又经久耐用。")
        add_sample("东盟同源", f"{name}和东南亚东盟国家有什么文化联系？", f"{it['asean_link']}（关联东盟国家：{asean_str}；参考多语表达：{it['asean_lang']}）。")
        add_sample("东盟同源", f"如果有来自{it['asean_countries'][0]}的东盟游客来云南，怎么向他推荐{name}？", f"可以先用{it['ethnic_greeting']}欢迎他，再介绍：{it['asean_link']} 推荐他去{it['scenic_spot']}亲手体验{name}，并用当地熟悉的名称“{it['asean_lang']}”拉近距离！")
        add_sample("少数民族语", f"去体验{name}时，用当地少数民族语言怎么打招呼？", f"去{it['region']}体验{name}，可以热情地说：{it['ethnic_greeting']} 这代表了{it['ethnic']}人民对远方客人的诚挚欢迎！")
        add_sample("数字文旅", f"我想去实地打卡{name}，推荐去云南哪个景区？怎么玩更低碳环保？", f"推荐打卡{it['scenic_spot']}（位于{it['region']}）！绿色出行建议：{it['green_tourism_tip']}")
        add_sample("非遗百科", f"{name}的官方非遗级别或名录编号是什么？", f"{name}已列入{it['ihchina_code']}，是云南民族优秀文化资源数字化的重点代表项目。")
        add_sample("多轮导览", f"我是外地游客，只有 1 分钟时间，用一句话让我记住{name}！", f"{it['ethnic_greeting']}记住{name}只需一句话：{it['summary'][:95]}")
        add_sample("非遗故事", f"请用生动活泼的导览口吻，给小朋友讲讲{name}的故事。", f"{it['ethnic_greeting']}小朋友你好呀！你知道吗，在美丽的{it['region']}，{it['ethnic']}的爷爷奶奶们会一项超厉害的绝活——{name}！{it['summary']} 只要记住“{steps_str}”这四步，你也是小小非遗传承人啦！")
        add_sample("东盟同源", f"澜沧江—湄公河流域的非遗交流里，{name}扮演什么角色？", f"在“数智赋能兴云岭，绿电驱动联东盟”的大通道里，{name}是云南与{asean_str}民心相通的重要纽带：{it['asean_link']}")
        add_sample("工艺对比", f"在云南“金木土石布”五大传统手工艺中，为什么{name}值得数字化保护？", f"{name}作为“{it['craft_type']}”类代表，工艺包含{steps_str}，传统口传心授面临老龄化挑战；通过知识图谱建档、多模态交互与原声保存，能让更多人低门槛感受{it['ethnic']}匠心。")
        add_sample("绿电文旅", f"在{it['scenic_spot']}部署数字文旅交互机器人，怎么结合云南绿电优势？", f"{it['green_tourism_tip']} 我们的“滇韵绿智”机器人采用光伏微绿电供能与端云三级节能调度，在讲解{name}等高频内容时优先走低功耗端侧算力，实现零碳导览。")
        add_sample("问答考校", f"考考你：{it['region']}的{it['ethnic']}有什么代表性非遗？", f"当然难不倒我！{it['region']}的{it['ethnic']}代表性非遗就是{name}（{it['ihchina_code']}），主要特色是：{it['summary']}")
        add_sample("多语介绍", f"教我一句和{name}相关的东盟外语或国际表达。", f"介绍{name}时可以用这句国际/东盟表达：{it['asean_lang']}。配上{it['ethnic_greeting']}，中外游客都会觉得特别亲切！")

    # 2. 按“金木土石布”五大门类汇总问答（15 条）
    craft_groups = {}
    for it in items:
        craft_groups.setdefault(it["craft_type"], []).append(it)
    for ctype, clist in craft_groups.items():
        names = "、".join(x["name"] for x in clist)
        add_sample("门类汇总", f"云南非遗“{ctype}”类有哪些代表项目？", f"云南“{ctype}”类代表性非遗包括：{names}。每一项都深深扎根于云岭民族生活，并与南亚东南亚文化交流互鉴。")
        add_sample("门类汇总", f"请按“金木土石布”帮我推荐云南的{ctype}类非遗体验地。", f"体验云南“{ctype}”类非遗，推荐前往：" + "；".join(f"{x['scenic_spot']}（体验{x['name']}）" for x in clist) + "。")

    # 3. 清洗后的中国非遗网权威文献问答（约 60 条）
    for d in clean_docs:
        snippet = d["content"][:240].rstrip("，, ") + "。"
        add_sample("权威文献", f"中国非物质文化遗产网关于《{d['title']}》记载了哪些内容？", f"依据中国非物质文化遗产网权威资料《{d['title']}》记载：{snippet}")
        add_sample("权威文献", f"能简述云南非遗动态“{d['title']}”的核心亮点吗？", f"根据官方非遗档案记录，{d['title']}的核心内容为：{snippet}")

    # 4. 反幻觉拒答与事实纠偏样本（12 条 × 5 种自然问法变体 = 60 条，大幅压低微调后幻觉率！）
    prefixes = ["", "急问一下：", "听说", "帮我查查，", "导游告诉我，"]
    for q, a in ANTI_HALLUCINATION_CASES:
        for pfx in prefixes:
            add_sample("反幻觉纠偏", pfx + q, a)

    # 5. 绿电 + 智算 + 多模态机器人专项样本（6 条 × 3 变体 = 18 条）
    for q, a in GREEN_TECH_CASES:
        add_sample("绿电与系统创新", q, a)
        add_sample("绿电与系统创新", "评委老师问：" + q, a)
        add_sample("绿电与系统创新", "请简明回答：" + q, a)

    rng = random.Random(2026041)
    rng.shuffle(samples)
    val_size = max(50, int(len(samples) * 0.1))
    val_set = samples[:val_size]
    train_set = samples[val_size:]
    return train_set, val_set


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(TRAIN_DIR, exist_ok=True)

    clean_docs, clean_stats = clean_ihchina_corpus()
    kg = build_knowledge_graph(HERITAGE_CORE)
    db_path = build_sqlite_db(HERITAGE_CORE, clean_docs, kg)
    train_set, val_set = build_sft_dataset(HERITAGE_CORE, clean_docs)

    # 写主 JSON 库
    main_db_json = {
        "project": "第41届云南省青少年机器人创意比赛 · 滇韵绿智",
        "version": "6.0",
        "ihchina_cleaning_stats": clean_stats,
        "core_heritage_count": len(HERITAGE_CORE),
        "clean_ihchina_count": len(clean_docs),
        "heritage_items": HERITAGE_CORE,
        "ihchina_clean_docs": clean_docs,
    }
    db_json_path = os.path.join(DATA_DIR, "yunnan_tourism_db.json")
    with open(db_json_path, "w", encoding="utf-8") as f:
        json.dump(main_db_json, f, ensure_ascii=False, indent=2)
    os.chmod(db_json_path, 0o644)

    # 写知识图谱 JSON
    kg_path = os.path.join(DATA_DIR, "yunnan_asean_kg.json")
    with open(kg_path, "w", encoding="utf-8") as f:
        json.dump(kg, f, ensure_ascii=False, indent=2)
    os.chmod(kg_path, 0o644)

    # 写 SFT 训练集与验证集 JSONL
    train_path = os.path.join(TRAIN_DIR, "yunnan_heritage_sft_train.jsonl")
    val_path = os.path.join(TRAIN_DIR, "yunnan_heritage_sft_val.jsonl")
    for p, ds in ((train_path, train_set), (val_path, val_set)):
        with open(p, "w", encoding="utf-8") as f:
            for row in ds:
                f.write(json.dumps({"messages": row["messages"]}, ensure_ascii=False) + "\n")
        os.chmod(p, 0o644)

    # 统计分类分布
    cat_counts = {}
    for r in train_set + val_set:
        cat_counts[r["category"]] = cat_counts.get(r["category"], 0) + 1

    meta = {
        "ihchina_cleaning_stats": clean_stats,
        "core_heritage_count": len(HERITAGE_CORE),
        "kg_stats": kg["stats"],
        "sft_train_count": len(train_set),
        "sft_val_count": len(val_set),
        "sft_total_count": len(train_set) + len(val_set),
        "category_distribution": cat_counts,
        "sqlite_path": "data/yunnan_tourism_db.sqlite",
    }
    meta_path = os.path.join(TRAIN_DIR, "dataset_card.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.chmod(meta_path, 0o644)

    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
