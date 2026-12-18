"""General-purpose dynamic web listing watcher with SQLite dedup and optional vision check.

Uses local Google Chrome via Playwright (no extra browser download required) and
persists seen items in studio.sqlite so only brand-new or price-dropped items
trigger vision inspection or LUNA notifications.
"""
import json
import os
from pathlib import Path
import random
import re
import shutil
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import research117
import studio
import vision15

CHROME_CANDIDATES = ('/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser')
DEFAULT_EXCLUDE = ('分期', '月繳', '自開價', '勿直下', '收購', '租帳', '選號', '白號', '頭期')

VISION_MATCH_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['matched', 'targets', 'confidence', 'summary'],
    'properties': {
        'matched': {'type': 'boolean'},
        'targets': {'type': 'array', 'items': {'type': 'string'}},
        'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']},
        'summary': {'type': 'string'},
    },
}


def init(c):
    c.execute('''CREATE TABLE IF NOT EXISTS web_watch_seen15 (
        watch_id TEXT NOT NULL,
        item_id TEXT NOT NULL,
        last_price INTEGER,
        verdict TEXT NOT NULL,
        summary TEXT NOT NULL,
        url TEXT NOT NULL,
        updated_at REAL NOT NULL,
        PRIMARY KEY (watch_id, item_id)
    )''')


def chrome_path():
    for cand in CHROME_CANDIDATES:
        if Path(cand).is_file():
            return cand
    found = shutil.which('google-chrome') or shutil.which('chromium')
    if not found:
        raise ValueError('找不到本機 Chrome/Chromium，請先安裝 google-chrome')
    return found


def filter_listing(item, rules):
    """Deterministic zero-token pre-filter for marketplace listings."""
    price = item.get('price')
    if not isinstance(price, int):
        return False, '價格無效'
    min_p = int(rules.get('min_price', 300))
    max_p = int(rules.get('max_price', 2000))
    if price < min_p or price > max_p:
        return False, f'價格 {price} 超出區間 [{min_p}, {max_p}]'

    blob = ' '.join(str(item.get(k) or '') for k in ('title', 'description', 'server'))
    excludes = rules.get('exclude_keywords')
    if excludes is None:
        excludes = DEFAULT_EXCLUDE
    for word in excludes:
        if word and word in blob:
            return False, f'命中排除關鍵字：{word}'

    servers = rules.get('allowed_servers')
    if servers:
        srv = str(item.get('server') or '')
        if not any(s in srv or s in blob for s in servers):
            return False, f'伺服器不符合（{srv or "未標示"}）'

    min_rev = int(rules.get('min_seller_reviews', 1))
    reviews = item.get('seller_reviews')
    if isinstance(reviews, int) and reviews < min_rev:
        return False, f'賣家評價過低（{reviews} < {min_rev}）'

    if rules.get('require_initial_or_affidavit'):
        has_initial = bool(item.get('has_initial'))
        has_affidavit = bool(item.get('has_affidavit'))
        if not (has_initial or has_affidavit):
            return False, '無初始信箱且無線上切結書'

    return True, '通過規則初篩'


def should_inspect(watch_id, item_id, price):
    with studio.db() as c:
        init(c)
        row = c.execute(
            'SELECT last_price, verdict FROM web_watch_seen15 WHERE watch_id=? AND item_id=?',
            (watch_id, str(item_id)),
        ).fetchone()
    if not row:
        return True, 'new'
    old_price, _ = row
    if isinstance(price, int) and isinstance(old_price, int) and price < old_price:
        return True, 'price_drop'
    return False, 'seen'


def record_seen(watch_id, item_id, price, verdict, summary, url):
    now = time.time()
    with studio.db() as c:
        init(c)
        c.execute('''INSERT OR REPLACE INTO web_watch_seen15
            (watch_id, item_id, last_price, verdict, summary, url, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (watch_id, str(item_id), price, verdict, summary[:300], url[:300], now))


def _download_images(urls, dest_dir, limit=4):
    saved = []
    for idx, url in enumerate(urls[:limit]):
        if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
            continue
        ext = '.jpg'
        low = url.lower().split('?', 1)[0]
        for cand in ('.webp', '.png', '.jpeg', '.jpg'):
            if low.endswith(cand):
                ext = cand
                break
        else:
            for cand in ('.webp', '.png', '.jpeg', '.jpg'):
                if cand in low:
                    ext = cand
                    break
        target = dest_dir / f'img_{idx}{ext}'
        req = Request(url, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36'})
        try:
            with urlopen(req, timeout=20) as resp:
                data = resp.read(vision15.MAX_IMAGE_BYTES + 1)
            if len(data) <= vision15.MAX_IMAGE_BYTES and len(data) > 512:
                target.write_bytes(data)
                saved.append(target)
        except Exception:
            continue
    return saved


def fetch_8591_listings(config):
    """Fetch public 8591 listings via local Chrome + Playwright with polite pacing."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ValueError('尚未安裝 playwright，請先於 .venv 執行 pip install playwright') from exc

    game_id = int(config.get('game_id', 37500))
    ware_type = int(config.get('ware_type', 2))
    keywords = config.get('keywords') or ['爪刀', '簡帳']
    max_price = int(config.get('max_price', 2000))
    min_price = int(config.get('min_price', 300))
    max_items = min(int(config.get('max_items', 12)), 25)
    seen_ids = set()
    items = []

    display = os.environ.get('DUO_BROWSER_DISPLAY', '').strip()
    headless = (os.environ.get('DUO_BROWSER_HEADLESS', '1') != '0') and not display
    launch_env = {**os.environ, 'DISPLAY': display} if display else None

    profile_dir = Path(os.environ.get('DUO_BROWSER_PROFILE') or (Path.home() / '.duo-research' / 'chrome-profile')).expanduser()
    profile_dir.mkdir(parents=True, exist_ok=True)
    chrome_args = [
        '--disable-blink-features=AutomationControlled',
        '--no-sandbox',
        '--window-size=1280,800',
        '--no-first-run',
        '--no-default-browser-check',
    ]
    ua = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'

    with sync_playwright() as pw:
        browser = None
        try:
            context = pw.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                executable_path=chrome_path(),
                headless=headless,
                env=launch_env,
                locale='zh-TW',
                viewport={'width': 1280, 'height': 800},
                user_agent=ua,
                args=chrome_args,
            )
        except Exception:
            browser = pw.chromium.launch(
                executable_path=chrome_path(),
                headless=headless,
                env=launch_env,
                args=chrome_args,
            )
            context = browser.new_context(
                locale='zh-TW',
                viewport={'width': 1280, 'height': 800},
                user_agent=ua,
            )
        page = context.pages[0] if context.pages else context.new_page()
        try:
            for kw in keywords[:4]:
                qs = urlencode({'ware_type': ware_type, 'search_key': kw, 'price_min': min_price, 'price_max': max_price})
                list_url = f'https://www.8591.com.tw/v3/mall/list/{game_id}?{qs}'
                page.goto(list_url, wait_until='domcontentloaded', timeout=30000)
                page.wait_for_timeout(random.randint(1800, 3200))
                links = page.eval_on_selector_all(
                    'a[href*="/v3/mall/detail/"]',
                    'els => els.map(e => ({href: e.href, text: (e.innerText || "").trim()}))'
                )
                for row in links:
                    m = re.search(r'/v3/mall/detail/(\d+)', row.get('href', ''))
                    if not m:
                        continue
                    item_id = m.group(1)
                    if item_id in seen_ids:
                        continue
                    seen_ids.add(item_id)
                    if len(items) >= max_items:
                        break
                    detail_url = f'https://www.8591.com.tw/v3/mall/detail/{item_id}'
                    page.goto(detail_url, wait_until='domcontentloaded', timeout=30000)
                    page.wait_for_timeout(random.randint(1500, 2800))
                    body_text = page.inner_text('body')[:12000]
                    title = (page.title() or row.get('text') or '').split('-')[0].strip()
                    price_m = re.search(r'(?:NT\$|\$)\s*([0-9,]+)', body_text)
                    price = int(price_m.group(1).replace(',', '')) if price_m else None
                    rev_m = re.search(r'評價\s*[:：]?\s*(\d+)', body_text)
                    reviews = int(rev_m.group(1)) if rev_m else None
                    has_initial = bool(re.search(r'(?:附初始|有初始|含初始|初始信箱)', body_text)) and not bool(
                        re.search(r'(?:無初始|初始不出售|沒有初始)', body_text)
                    )
                    has_affidavit = bool(re.search(r'(?:可提供(?:線上)?切結書|可簽切結)', body_text))
                    srv_m = re.search(r'伺服器\s*[:：]?\s*([^\n]{1,20})', body_text)
                    server = srv_m.group(1).strip() if srv_m else ''
                    raw_imgs = page.eval_on_selector_all(
                        'img',
                        'els => els.map(e => ({w: e.naturalWidth || 0, h: e.naturalHeight || 0, src: e.currentSrc || e.src || ""}))'
                    )
                    ware_imgs = [x['src'] for x in raw_imgs if 'uploadcdn.8591.com.tw/ware/' in x['src'] and x['w'] >= 400]
                    if ware_imgs:
                        img_urls = ware_imgs
                    else:
                        img_urls = [
                            x['src'] for x in raw_imgs
                            if x['src'].startswith('http') and x['w'] >= 400 and x['h'] >= 250
                            and not any(bad in x['src'].lower() for bad in ('_nuxt', 'qrcode', 'logo', 'default-img', 'googlesyndication', 'avatar', 'icon'))
                        ]
                    items.append({
                        'id': item_id,
                        'title': title,
                        'price': price,
                        'server': server,
                        'seller_reviews': reviews,
                        'has_initial': has_initial,
                        'has_affidavit': has_affidavit,
                        'description': body_text[:1500],
                        'url': detail_url,
                        'images': list(dict.fromkeys(img_urls))[:6],
                    })
                if len(items) >= max_items:
                    break
        finally:
            context.close()
            if browser is not None:
                browser.close()
    return items


def run_watch(watch_id, config, *, fetcher=None, inspector=None):
    """Execute one watch cycle: fetch -> dedup -> rule filter -> optional vision check."""
    fetcher = fetcher or fetch_8591_listings
    inspector = inspector or vision15.inspect_images
    listings = fetcher(config)
    vision_enabled = bool(config.get('vision_prompt'))
    vision_limit = min(int(config.get('max_vision_calls', 4)), 10)
    vision_calls = 0
    hits = []
    skipped_seen = 0
    filtered_out = 0

    for item in listings:
        item_id = str(item['id'])
        price = item.get('price')
        url = str(item.get('url') or '')
        inspect_needed, reason = should_inspect(watch_id, item_id, price)
        if not inspect_needed:
            skipped_seen += 1
            continue
        ok, filter_msg = filter_listing(item, config)
        if not ok:
            filtered_out += 1
            record_seen(watch_id, item_id, price, 'filtered', filter_msg, url)
            continue

        matched = True
        verdict_summary = f'${price} {item.get("title", "")[:60]}'
        vision_result = None
        if vision_enabled and item.get('images') and vision_calls < vision_limit:
            with tempfile.TemporaryDirectory(prefix='duo-watch-img-') as td:
                img_files = _download_images(item['images'], Path(td), limit=int(config.get('images_per_item', 4)))
                if img_files:
                    vision_calls += 1
                    vision_result = inspector(
                        img_files,
                        config['vision_prompt'] + f'\n\n商品標題：{item.get("title", "")}\n價格：${price}',
                        model=config.get('vision_model', 'gpt-6.2-sol'),
                        effort=config.get('vision_effort', 'low'),
                        schema=VISION_MATCH_SCHEMA,
                    )
                    matched = bool(vision_result.get('matched'))
                    verdict_summary = f'${price} ' + str(vision_result.get('summary') or item.get('title', ''))[:120]

        verdict = 'matched' if matched else 'vision_rejected'
        record_seen(watch_id, item_id, price, verdict, verdict_summary, url)
        if matched:
            hits.append({
                'id': item_id,
                'price': price,
                'title': item.get('title', ''),
                'url': url,
                'reason': reason,
                'vision': vision_result,
                'summary': verdict_summary,
            })

    fp = research117.fingerprint([h['id'] for h in hits])
    if hits:
        first = hits[0]
        summary = f'命中 {len(hits)} 筆符合條件：{first["summary"]} ({first["url"]})'
    else:
        summary = f'巡檢 {len(listings)} 筆（已看過 {skipped_seen}、規則排除 {filtered_out}、看圖 {vision_calls} 次），無新命中'
    return {
        'status': 'ok',
        'changed': bool(hits),
        'fingerprint': fp,
        'summary': summary,
        'detail': {
            'scanned': len(listings),
            'skipped_seen': skipped_seen,
            'filtered_out': filtered_out,
            'vision_calls': vision_calls,
            'hits': hits,
        },
        'notice_state': 'done' if hits else None,
    }
