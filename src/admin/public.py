"""Read-only public catalog. The authenticated studio is served by Directus."""
from html import escape
from urllib.parse import parse_qs, urlencode

from .atlas import public_page


def catalog(server, query):
    result = public_page(server, query, thumbnails=True)
    q = parse_qs(query).get("q", [""])[0]
    page = result["page"]

    def link(number, title):
        params = escape(urlencode({"page": number, "q": q}))
        return f'<a href="?{params}">{title}</a>'

    cards = []
    for i, row in enumerate(result["items"]):
        priority = 'fetchpriority="high"' if i < 6 else 'loading="lazy"'
        base = f'/pazuani/catalog/{row["id"]}'
        cards.append(f"""<a class="card" href="{base}/portrait?v={row['portrait']}" target="_blank" rel="noopener">
        <small>No.{row['number']} · {row['stars']} 星</small>
        <img {priority} decoding="async" width="100" height="100" src="{base}/avatar?thumb={row['avatar']}" alt="">
        <b>{escape(row['name'])}</b></a>""")
    return f"""<!doctype html><html lang="zh-Hans"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>武将图鉴 · Pazuani</title>
    <style>
    body{{background:#f4f6fa;color:#243650;font:16px system-ui;margin:0 auto;max-width:1220px;padding:2vw}}
    a{{color:#2558b1;text-decoration:none}}header,nav{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap}}
    form{{display:flex;gap:8px;margin-bottom:22px}}input,button{{border:1px solid #ccd5e4;font:inherit;padding:.6rem;border-radius:8px}}
    button{{background:#2558b1;color:white}}main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(158px,1fr));gap:12px}}
    .card{{display:grid;justify-items:center;gap:8px;text-align:center;padding:16px;background:white;border-radius:12px;
    color:inherit;border:1px solid #dfe4ef}}.card:hover{{border-color:#2558b1}}img{{object-fit:contain}}small{{color:#536888}}
    nav{{margin:25px 0}}</style>
    <header><h1>武将图鉴 <small>{result['total']}</small></h1><a href="/admin/pazuani">进入游戏管理 →</a></header>
    <form><input name="q" value="{escape(q)}" placeholder="武将名称或图鉴号" maxlength="100"><button>搜索</button></form>
    <main>{''.join(cards) or '未找到匹配的武将'}</main>
    <nav>{link(page - 1, '上一页') if page > 1 else ''}<span>第 {page} 页</span>
    {link(page + 1, '下一页') if result['more'] else ''}</nav></html>""".encode()
