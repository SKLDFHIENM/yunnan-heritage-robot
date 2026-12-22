#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中国非物质文化遗产网（ihchina.cn）云南非遗专题资料逐页采集脚本
目标入口：https://www.ihchina.cn/search_result/keyword/%E4%BA%91%E5%8D%97/order/0/category/20/p/<N>
原则：仅单线程礼貌抓取公开页面、自动 IPv4、每页间隔 0.8s、自动去重与结构化落盘。
"""

import html as html_lib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

BASE_URL = "https://www.ihchina.cn"
LIST_URL_TPL = "https://www.ihchina.cn/search_result/keyword/%E4%BA%91%E5%8D%97/order/0/category/20/p/{page}"
OUT_DIR = "/opt/codeserver_antigravity/workspace/ai_outputs/yunnan_heritage_robot/data"
OUT_JSON = os.path.join(OUT_DIR, "ihchina_yunnan_cat20.json")


def fetch_html(url, retries=3):
    for attempt in range(1, retries + 1):
        res = subprocess.run(
            [
                "curl", "-4", "-sS", "-L",
                "--connect-timeout", "8",
                "--max-time", "20",
                "-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
                "-H", "Accept-Language: zh-CN,zh;q=0.9",
                url,
            ],
            capture_output=True,
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout.decode("utf-8", errors="replace")
        time.sleep(1.0 * attempt)
    return ""


def strip_tags(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    s = html_lib.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def parse_list_page(page_html, page_num):
    items = []
    # 按 <div class="list-item"> 切分
    blocks = re.split(r'<div\s+class="list-item"[^>]*>', page_html)
    for blk in blocks[1:]:
        m_link = re.search(r'<div\s+class="h16"[^>]*>[\s\S]*?<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', blk, re.I)
        if not m_link:
            continue
        href = m_link.group(1).strip()
        full_url = href if href.startswith("http") else (BASE_URL + (href if href.startswith("/") else "/" + href))
        title = strip_tags(m_link.group(2))

        m_date = re.search(r'<div\s+class="rq"[^>]*>([\s\S]*?)</div>', blk, re.I)
        pub_date = strip_tags(m_date.group(1)) if m_date else ""

        m_sec = re.search(r'<div\s+class="date"[^>]*>[\s\S]*?<div\s+class="s"[^>]*>([\s\S]*?)</div>', blk, re.I)
        section = strip_tags(m_sec.group(1)) if m_sec else ""

        m_sum = re.search(r'<div\s+class="p"[^>]*>([\s\S]*?)</div>', blk, re.I)
        summary = strip_tags(m_sum.group(1)) if m_sum else ""

        item_type = "video" if "/video_detail/" in href else ("article" if "/zx_detail/" in href else "other")
        items.append({
            "page": page_num,
            "title": title,
            "url": full_url,
            "date": pub_date,
            "section": section,
            "summary": summary,
            "type": item_type,
        })
    pages = [int(x) for x in re.findall(r"/category/20/p/(\d+)", page_html)]
    max_page = max(pages) if pages else page_num
    return items, max_page


def parse_detail_meta(detail_html):
    videos = re.findall(r'https?://[^\s"\'<>]+\.(?:mp4|m3u8)', detail_html, re.I)
    if not videos:
        rel_vids = re.findall(r'["\'](/Uploads/[^\s"\'<>]+\.(?:mp4|m3u8))["\']', detail_html, re.I)
        videos = [BASE_URL + v for v in rel_vids]
    # 抓取正文段落
    paragraphs = []
    m_art = re.search(r'<div[^>]+class="[^"]*(?:article-cont|cont_txt|content|detail_txt|txt_box|p_box)[^"]*"[^>]*>([\s\S]*?)</div>', detail_html, re.I)
    scope = m_art.group(1) if m_art else detail_html
    for p in re.findall(r"<p[^>]*>([\s\S]*?)</p>", scope, re.I):
        t = strip_tags(p)
        if len(t) >= 12 and not any(bad in t for bad in ["版权所有", "中国非物质文化遗产网", "京ICP备", "技术支持", "联系我们"]):
            paragraphs.append(t)
    detail_text = "\n".join(paragraphs[:8])[:1200]
    return {
        "video_urls": list(dict.fromkeys(videos))[:3],
        "detail_text": detail_text,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    all_items = []
    seen_urls = set()
    page = 1
    max_page = 1
    max_hard_limit = 50

    print("[1/2] 开始逐页抓取 ihchina.cn 云南分类(category/20)搜索结果...")
    while page <= max_page and page <= max_hard_limit:
        url = LIST_URL_TPL.format(page=page)
        h = fetch_html(url)
        if not h:
            print(f"  [WARN] 第 {page} 页获取失败，跳过")
            page += 1
            continue
        page_items, detected_max = parse_list_page(h, page)
        if detected_max > max_page:
            max_page = detected_max
        added = 0
        for it in page_items:
            if it["url"] not in seen_urls:
                seen_urls.add(it["url"])
                all_items.append(it)
                added += 1
        print(f"  第 {page}/{max_page} 页：解析 {len(page_items)} 条，新增 {added} 条（累计 {len(all_items)} 条）")
        if not page_items:
            break
        page += 1
        time.sleep(0.7)

    # 第二步：逐条温和拉取详情页补充正文摘要与视频直链（若有）
    print(f"[2/2] 开始抓取全部 {len(all_items)} 条记录的详情页元数据（正文讲解/视频链接）...")
    vid_found = 0
    txt_found = 0
    for idx, it in enumerate(all_items, 1):
        dh = fetch_html(it["url"], retries=2)
        if dh:
            meta = parse_detail_meta(dh)
            it["video_urls"] = meta["video_urls"]
            if meta["detail_text"]:
                it["detail_text"] = meta["detail_text"]
                txt_found += 1
            if meta["video_urls"]:
                vid_found += 1
        else:
            it["video_urls"] = []
        if idx % 15 == 0 or idx == len(all_items):
            print(f"  详情进度：{idx}/{len(all_items)}（提取正文 {txt_found} 条，提取视频直链 {vid_found} 条）")
        time.sleep(0.45)

    payload = {
        "source_entry": LIST_URL_TPL.format(page=1),
        "source_name": "中国非物质文化遗产网·中国非物质文化遗产数字博物馆 (ihchina.cn)",
        "keyword": "云南",
        "category": 20,
        "crawled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_pages": max_page,
        "total_items": len(all_items),
        "video_count": sum(1 for x in all_items if x["type"] == "video"),
        "article_count": sum(1 for x in all_items if x["type"] == "article"),
        "video_direct_url_count": vid_found,
        "items": all_items,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.chmod(OUT_JSON, 0o644)
    print(f"[DONE] 已完整保存至 {OUT_JSON}（共 {len(all_items)} 条，{max_page} 页）")


if __name__ == "__main__":
    main()
