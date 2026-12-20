#!/usr/bin/env python3
"""「今日のニュース」Artifact の記事データを検証し、HTML を差し替えるツール。

使い方:
  python3 scripts/briefing.py date
      JST の今日の日付を表示する（例: 2026.10.04 SUN）。
  python3 scripts/briefing.py extract --html work/current.html --out work/previous.json
      既存 HTML から記事データ（const S）を JSON として取り出す。
  python3 scripts/briefing.py history --html work/current.html
      既存 HTML から、前回と過去の日の見出しを日付ごとに表示する（続報さがし・重複よけ用）。
  python3 scripts/briefing.py edition --html work/current.html --edition 昼刊
      公開中のページが今日の何刊まで出ているか、新しい記事の番号がいくつから始まるか、今日の見出しを表示する（昼刊・夕刊用）。
  python3 scripts/briefing.py check --data work/articles.json --day work/day.json [--favs work/favorites.json] [--prev work/current.html] [--edition 昼刊]
      記事データと「今日の特集」データを手順書のルールで検証する。エラーがあれば終了コード 1。
  python3 scripts/briefing.py build --html template/briefing.html --prev work/current.html --data work/articles.json --day work/day.json [--favs work/favorites.json] --out work/briefing.html
      検証に通ったら、許可された7か所（記事データ・特集データ・お気に入りワード・過去の記録・日付2か所・既読キー）だけを書き換えた HTML を出力する。
      --prev には公開中のページ（前回分）を渡す。前回分を「過去の記録」（const PAST）の先頭に足して引き継ぐ。
      --edition 昼刊・夕刊 のときは、--prev（今日の朝刊が出ているページ）の記事のあとに新しい記事を足し、
      --day には昼刊・夕刊の分（{sum, mkt, brief, cal}）だけを渡す。同じ刊をもう一度作ると、前の分と入れ替える。

--favs は今朝調べたお気に入りワードの JSON 配列（例: ["東京ガス"]）。省略時は登録なし（[]）として扱う。
--day は「今日を3行で」「まずはこの3本」「今日のつながり」「マーケット」「深掘り」「短信」などのデータ（JSON オブジェクト）。

標準ライブラリのみで動く（Python 3.9 以上）。
"""
import argparse
import datetime
import json
import re
import sys
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

FAVCAT = 'お気に入り'
CATS = [FAVCAT, '国際', '政治', '経済', '企業', '電力', 'AI', 'テック', '社会', '家族', 'スポーツ', 'ランニング']
CAT_RANGE = {'国際': (4, 5), '政治': (2, 3), '経済': (4, 5), '企業': (5, 6), '電力': (3, 4), 'AI': (3, 4),
             'テック': (2, 3), '社会': (3, 4), '家族': (2, 3), 'スポーツ': (2, 3), 'ランニング': (2, 3)}
TOTAL = (36, 40)           # お気に入り以外の記事数（最小・最大）
FAV_MAX = 10               # お気に入り記事の上限（ワードの上限と同じ）
FAV_PER_WORD = 2           # 1ワードあたりのお気に入り記事の目安
FAV_LEN = 30               # ワードの最大文字数（ページ側と同じ）
TITLE_MAX = 36             # 見出しの最大字数（スマホの一覧で2行に収まる長さ）
LEAD_MAX = 80              # リード文の目安（これを超えたら注意）
BODY_MIN, BODY_MAX = 120, 200
BODY_N = (2, 3)            # 本文の段落数（重要な記事は3段落: 何が起きたか／背景・経緯／影響・見通し）
BODY3_SHARE = 0.4          # 3段落の記事の割合の目安（これを下回ったら注意）
BIZ_MAX = 80               # ビジネスの視点（biz）の最大字数
UPD_MAX = 80               # 続報（upd）: 前回からの変化の最大字数
LIFE_MAX = 80              # くらしとのつながり（life）の最大字数
LIFE_SHARE = 0.75          # life を書く記事の割合の目安（これを超えたら注意。全記事に書くと目印の意味がなくなる）
BIZ_SHARE = 0.75           # biz も同じ
# 図解（zu）: 記事・深掘り・今日のつながりに付ける小さな図
ZU_KINDS = ['flow', 'vs', 'bars']
ZU_T_MAX, ZU_NOTE_MAX = 30, 40
ZU_FLOW_N, ZU_FLOW_T_MAX, ZU_FLOW_S_MAX = (3, 5), 20, 36
ZU_VS_ROWS, ZU_VS_H_MAX, ZU_VS_L_MAX, ZU_VS_CELL_MAX = (2, 5), 12, 8, 28
ZU_BARS_ROWS, ZU_BARS_L_MAX, ZU_BARS_U_MAX = (2, 6), 14, 8
ZU_SHARE = 0.3             # zu を付ける記事の割合の目安（これを下回ったら注意）
SUM_N, SUM_MAX = 3, 70     # 今日を3行で: 行数・1行の最大字数
CAL_N, CAL_T_MAX = 10, 40  # これからの予定: 最大の件数・1件の最大字数
CAL_KINDS = ['指標', '決算', '金融政策', '政治', '国際', 'くらし', 'スポーツ', 'その他']
# マーケット（mkt）
MKT_GROUPS = ['日本株', '米国株', '為替', '金利', '商品', 'その他']
MKT_ROWS = (8, 16)
ED_MKT_ROWS = (4, 16)       # 昼刊・夕刊のマーケット欄（東京市場と為替が中心なので少なくてよい）
MKT_NOTE_MAX, MKT_WATCH_N, MKT_WATCH_MAX, MKT_ASOF_MAX = 200, 3, 60, 40
MKT_NUM_RE = re.compile(r'^[+\-−±]?[0-9][0-9,]*(\.[0-9]+)?%?$')
MKT_REQUIRED = ['日経平均', 'ドル円']   # 必ず入れる指標（名前の一部が一致すればよい）
# ビジネス短信（brief）
BRIEF_N = (15, 25)
BRIEF_T_MAX, BRIEF_S_MAX = 40, 110
BRIEF_CORP = ('企業', '経済', '電力', 'AI', 'テック')   # 短信の6割以上をこの分野にする
# きょうの深掘り（deep）
DEEP_T_MAX, DEEP_LEAD_MAX = 40, 120
DEEP_SECS = (3, 4)
DEEP_H_MAX, DEEP_P_MIN, DEEP_P_MAX = 24, 150, 400
DEEP_VIEWS = (2, 4)
DEEP_WHO_MAX, DEEP_SAY_MAX = 20, 100
DEEP_WATCH = (2, 3)
DEEP_WATCH_MAX = 60
# 社説・論調くらべ（ed）
ED_TOPIC_MAX, ED_PAPERS = 30, (2, 5)
ED_N_MAX, ED_T_MAX, ED_SAY_MAX, ED_POINT_MAX = 8, 40, 90, 160
PAST_DAYS = 60             # 過去の記録（const PAST）に残す日数（言葉帳・過去のまとめ）
PAST_DETAIL_DAYS = 14      # そのうち見出しとクイズまで残す日数（ページを重くしすぎないため）
PICKS_N = 3                # まずはこの3本
# 朝刊・昼刊・夕刊。朝刊がその日のページを作り、昼刊・夕刊は同じページに新しい記事を足す
EDITIONS = ['朝刊', '昼刊', '夕刊']
ED_TOTAL = {'昼刊': (8, 12), '夕刊': (10, 15)}   # 昼刊・夕刊で足す記事の数（最小・最大）
ED_BRIEF_N = (0, 10)       # 昼刊・夕刊で足す短信の数
EDAY_KEYS = ['brief', 'cal', 'mkt', 'sum']       # 昼刊・夕刊の特集データ
KEYS = ['cat', 'kw', 'emoji', 'title', 'lead', 'figs', 'zu', 'body', 'life', 'biz', 'tl', 'terms', 'dig',
        'upd', 'rel', 'srcs']
DAY_KEYS = ['sum', 'picks', 'smile', 'zu', 'cal', 'mkt', 'deep', 'brief', 'ed']
DAY_OPT = ['eds']          # 昼刊・夕刊の記録（スクリプトが足す。朝刊の day.json には書かない）
PAST_KEYS = ['d', 'sum', 'deep', 'mk', 'heads', 'brief']   # 過去の記録に残す項目

S_RE = re.compile(r'const S = \[.*?\n\];', re.S)
DATELINE_RE = re.compile(r'(<div class="dateline">\s*<span>)\d{4}\.\d{2}\.\d{2} [A-Z]{3}(</span>)')
COLOPHON_RE = re.compile(r'(<div class="colophon">)\d{4}\.\d{2}\.\d{2}( 日次ブリーフィング)')
KEY_RE = re.compile(r"const KEY = 'brief-\d{8}-read';")
FAV_RE = re.compile(r'const FAV = \[[^\n]*\];')
DAY_RE = re.compile(r'const DAY = \{.*?\n\};', re.S)
PAST_RE = re.compile(r'const PAST = \[.*?\n\];', re.S)
DATE_RE = re.compile(r'^\d{4}\.\d{2}\.\d{2}$')

# 日本語の記事に混ざってはいけない文字（キリル・ハングル・アラビア・タイ・ギリシャなど）
FOREIGN_RE = re.compile(r'[Ͱ-ϿЀ-ӿ֐-׿؀-ۿ฀-๿'
                        r'ᄀ-ᇿ㄰-㆏가-힯]')
# 小文字を含む4文字以上の英単語（AI・NATO などの略語は対象外）
LATIN_WORD_RE = re.compile(r'[A-Za-z]*[a-z][A-Za-z]*')
EMOJI_RE = re.compile(r'[\U0001F000-\U0001FAFF☀-➿️]')
# 絵文字1つ分として許す文字（絵文字本体・異体字セレクタ・ZWJ・肌色・国旗など）
EMOJI_ONLY_RE = re.compile(r'[\U0001F000-\U0001FAFF☀-➿⌀-⏿⬀-⯿\u200d\ufe0f\u20e3]+')


def jst_today():
    return datetime.datetime.now(ZoneInfo('Asia/Tokyo')).date()


def parse_date(s):
    if not s:
        return jst_today()
    return datetime.datetime.strptime(s, '%Y.%m.%d').date()


def label(d):
    return f"{d:%Y.%m.%d} {d.strftime('%a').upper()}"


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def extract_s(html):
    m = S_RE.search(html)
    if not m:
        raise SystemExit('エラー: HTML に `const S = [ ... ];` が見つかりません')
    return json.loads(m.group(0)[len('const S = '):-1])


def extract_day(html):
    """特集データ（const DAY）を取り出す。古いページで見つからなければ None。"""
    m = DAY_RE.search(html)
    if not m:
        return None
    return json.loads(m.group(0)[len('const DAY = '):-1])


def extract_past(html):
    """過去の記録（const PAST）を取り出す。古いページで見つからなければ []。"""
    m = PAST_RE.search(html)
    if not m:
        return []
    past = json.loads(m.group(0)[len('const PAST = '):-1])
    return past if isinstance(past, list) else []


def page_date(html):
    """ページの日付（dateline の YYYY.MM.DD）。見つからなければ None。"""
    m = DATELINE_RE.search(html)
    if not m:
        return None
    return datetime.datetime.strptime(m.group(0)[len(m.group(1)):len(m.group(1)) + 10], '%Y.%m.%d').date()


def past_entry(d, data, day):
    """1日分の記録: 3行まとめ・見出し・深掘り・短信・相場の値。"""
    data = data if isinstance(data, list) else []
    day = day if isinstance(day, dict) else {}
    heads = [{'c': s.get('cat', ''), 'e': s.get('emoji', ''), 't': s.get('title', '')}
             for s in data if isinstance(s, dict)]
    mkt = day.get('mkt') if isinstance(day.get('mkt'), dict) else {}
    mk = {r['n']: r['v'] for r in mkt.get('rows') or []
          if isinstance(r, dict) and isinstance(r.get('n'), str) and isinstance(r.get('v'), str)}
    deep = day.get('deep') if isinstance(day.get('deep'), dict) else {}
    brief = [b.get('t', '') for b in day.get('brief') or [] if isinstance(b, dict) and isinstance(b.get('t'), str)]
    return {'d': f'{d:%Y.%m.%d}', 'sum': [t for t in day.get('sum') or [] if isinstance(t, str)],
            'deep': deep.get('t', '') if isinstance(deep.get('t'), str) else '',
            'mk': mk, 'heads': heads, 'brief': brief}


def carry_past(prev_html, d):
    """前回のページから、今日のページに載せる過去の記録を作る。(past, メッセージ) を返す。"""
    if prev_html is None:
        return [], '注意: --prev がないため、過去の記録（相場の推移・続報さがし用の見出し）は空になります'
    past = [{k: p[k] for k in PAST_KEYS if k in p}   # 古い号のクイズ・言葉などは落とす
            for p in extract_past(prev_html) if isinstance(p, dict) and isinstance(p.get('d'), str)]
    pd = page_date(prev_html)
    if pd is None:
        return past, '注意: 前回のページの日付が読めないため、前回分は過去の記録に足しません'
    if pd < d:
        past = [past_entry(pd, extract_s(prev_html), extract_day(prev_html))] + [p for p in past if p['d'] != f'{pd:%Y.%m.%d}']
    past = [p for p in past if p['d'] < f'{d:%Y.%m.%d}']
    past.sort(key=lambda p: p['d'], reverse=True)
    past = past[:PAST_DAYS]
    for k, p in enumerate(past):
        if k >= PAST_DETAIL_DAYS:
            p['heads'], p['brief'] = [], []
    return past, f'過去の記録: {len(past)} 日分（最新 {past[0]["d"] if past else "なし"}）'


def is_str(x):
    return isinstance(x, str) and x.strip() != ''


def validate_favs(favs):
    """お気に入りワードの配列を検証する。エラーのリストを返す。"""
    if not isinstance(favs, list) or not all(is_str(w) for w in favs):
        return ['お気に入りワードは文字列の配列（例: ["東京ガス"]）にしてください']
    errs = []
    if len(favs) > FAV_MAX:
        errs.append(f'お気に入りワードが {len(favs)} 個です（最大 {FAV_MAX} 個）')
    if len(set(favs)) != len(favs):
        errs.append('お気に入りワードに重複があります')
    for w in favs:
        if len(w) > FAV_LEN or w != w.strip() or re.search(r'[\n\];]', w):
            errs.append(f'お気に入りワードの形式が正しくありません: {w!r}')
    return errs


def validate(data, favs=(), edition='朝刊', base=0):
    """(errors, warnings) を返す。
    昼刊・夕刊では data はその刊で足す記事だけ。base はその前にある記事の数（新しい記事の番号は base から始まる）。"""
    errs, warns = [], []
    if not isinstance(data, list):
        return ['記事データが配列（[...]）になっていません'], []
    n_all = base + len(data)
    n_main = sum(1 for s in data if not (isinstance(s, dict) and s.get('cat') == FAVCAT))
    n_fav = len(data) - n_main
    lo, hi = TOTAL if edition == '朝刊' else ED_TOTAL[edition]
    # 本数の下限は目安（少なくても公開する。BRIEFING_TASK.md「更新を見送らないこと」）。上限と0本だけをエラーにする
    if n_main > hi or n_main == 0:
        errs.append(f'{"お気に入り以外の記事数" if edition == "朝刊" else edition + "で足す記事数"}が {n_main} 本です（1〜{hi} 本にしてください）')
    elif n_main < lo:
        warns.append(f'{"お気に入り以外の記事数" if edition == "朝刊" else edition + "で足す記事数"}が {n_main} 本です（目安 {lo}〜{hi} 本。少なくても公開してよい）')
    if edition != '朝刊' and n_fav:
        errs.append(f'{edition}にはお気に入り記事（cat: "お気に入り"）を入れられません。ワードの記事は分野に入れて kw にワードを書いてください')
    if n_fav > FAV_MAX:
        errs.append(f'お気に入り記事が {n_fav} 本です（最大 {FAV_MAX} 本）')
    if n_fav and not favs:
        errs.append('お気に入り記事がありますが、--favs でワードが渡されていません')

    last_cat, order_ok = -1, True
    for i, s in enumerate(data, base):
        p = f'[{i}]'
        if not isinstance(s, dict):
            errs.append(f'{p} オブジェクトではありません')
            continue
        missing = [k for k in KEYS if k not in s]
        extra = [k for k in s if k not in KEYS]
        if missing:
            errs.append(f'{p} 項目が足りません: {", ".join(missing)}')
            continue
        if extra:
            errs.append(f'{p} 余分な項目があります: {", ".join(extra)}')
        p = f'[{i}]「{str(s["title"])[:20]}」'

        if s['cat'] not in CATS:
            errs.append(f'{p} cat が不正です: {s["cat"]!r}')
        else:
            c = CATS.index(s['cat'])
            if c < last_cat and order_ok:
                errs.append(f'{p} ここで分野の並び順が崩れています（{"→".join(CATS)}）')
                order_ok = False
            last_cat = max(last_cat, c)

        # kw: 関係するお気に入りワード。お気に入り記事は1つ以上必須、それ以外は該当がなければ []
        kw = s['kw']
        if not isinstance(kw, list) or not all(is_str(w) for w in kw):
            errs.append(f'{p} kw は文字列の配列にしてください（該当なしは []）')
        else:
            for w in kw:
                if w not in favs:
                    errs.append(f'{p} kw の「{w}」はお気に入りワードにありません')
            if len(set(kw)) != len(kw):
                errs.append(f'{p} kw に重複があります')
            if s['cat'] == FAVCAT and not kw:
                errs.append(f'{p} お気に入り記事は kw にワードを1つ以上入れてください')

        for k in ('title', 'lead'):
            if not is_str(s[k]):
                errs.append(f'{p} {k} が空か文字列ではありません')
        if is_str(s['title']) and EMOJI_RE.search(s['title']):
            errs.append(f'{p} title に絵文字が入っています')
        if is_str(s['title']) and len(s['title']) > TITLE_MAX:
            errs.append(f'{p} title が {len(s["title"])} 字です（最大 {TITLE_MAX} 字。いちばん大事な事実1つに絞り、残りは lead に回す）')
        if is_str(s['lead']) and len(s['lead']) > LEAD_MAX:
            warns.append(f'{p} lead が {len(s["lead"])} 字です（目安 {LEAD_MAX} 字以内の1文）')

        # emoji: 記事を表す絵文字1つ
        e = s['emoji']
        if not is_str(e) or not EMOJI_ONLY_RE.fullmatch(e) or len(e) > 8:
            errs.append(f'{p} emoji は絵文字1つにしてください: {e!r}')

        # life / biz / upd: 字数。該当しなければ ""
        for k, mx in (('life', LIFE_MAX), ('biz', BIZ_MAX), ('upd', UPD_MAX)):
            v = s[k]
            if not isinstance(v, str):
                errs.append(f'{p} {k} は文字列にしてください（該当なしは ""）')
            elif len(v) > mx:
                errs.append(f'{p} {k} が {len(v)} 字です（最大 {mx} 字）')
        # body: 2〜3段落・各120〜200字
        if not (isinstance(s['body'], list) and BODY_N[0] <= len(s['body']) <= BODY_N[1] and all(is_str(b) for b in s['body'])):
            errs.append(f'{p} body は文字列{BODY_N[0]}〜{BODY_N[1]}要素にしてください')
        else:
            for j, b in enumerate(s['body']):
                if not BODY_MIN <= len(b) <= BODY_MAX:
                    errs.append(f'{p} body[{j}] が {len(b)} 字です（{BODY_MIN}〜{BODY_MAX} 字）')

        # dig: 必ず2項目
        if not (isinstance(s['dig'], list) and len(s['dig']) == 2 and all(is_str(d) for d in s['dig'])):
            errs.append(f'{p} dig は文字列2要素にしてください')
        else:
            for j, d in enumerate(s['dig']):
                if d.rstrip().endswith(('？', '?', 'か。')):
                    warns.append(f'{p} dig[{j}] が問いかけで終わっています。調べた事実で書いてください')

        # figs
        figs = s['figs']
        if not isinstance(figs, list) or not all(isinstance(f, dict) and is_str(f.get('v')) and is_str(f.get('l')) and len(f) == 2 for f in figs):
            errs.append(f'{p} figs は {{v, l}} の配列にしてください')
        elif len(figs) > 3:
            errs.append(f'{p} figs が {len(figs)} 個です（最大3個）')
        elif len(figs) == 1:
            warns.append(f'{p} figs が1個です（2〜3個、なければ []）')

        # tl
        tl = s['tl']
        if not isinstance(tl, list) or not all(isinstance(t, dict) and is_str(t.get('d')) and is_str(t.get('t')) and len(t) == 2 for t in tl):
            errs.append(f'{p} tl は {{d, t}} の配列にしてください')
        elif len(tl) > 5 or 0 < len(tl) < 3:
            warns.append(f'{p} tl が {len(tl)} 項目です（3〜5項目、なければ []）')

        # terms
        terms = s['terms']
        if not isinstance(terms, list) or not all(isinstance(t, dict) and is_str(t.get('t')) and is_str(t.get('d')) and len(t) == 2 for t in terms):
            errs.append(f'{p} terms は {{t, d}} の配列にしてください')
        elif len(terms) > 2:
            errs.append(f'{p} terms が {len(terms)} 個です（最大2個）')

        # rel: 実在するインデックスで、自分自身を指さない
        rel = s['rel']
        if not isinstance(rel, list) or not all(isinstance(r, int) and not isinstance(r, bool) for r in rel):
            errs.append(f'{p} rel は整数の配列にしてください')
        else:
            for r in rel:
                if r == i:
                    errs.append(f'{p} rel が自分自身（{r}）を指しています')
                elif not 0 <= r < n_all:
                    errs.append(f'{p} rel の {r} は存在しない記事です（0〜{n_all - 1}）')
            if len(set(rel)) != len(rel):
                errs.append(f'{p} rel に重複があります')

        # srcs: 2〜3件・URL の形式
        srcs = s['srcs']
        if not isinstance(srcs, list) or not all(isinstance(x, dict) and is_str(x.get('n')) and is_str(x.get('u')) and len(x) == 2 for x in srcs):
            errs.append(f'{p} srcs は {{n, u}} の配列にしてください')
        else:
            if not 2 <= len(srcs) <= 3:
                warns.append(f'{p} srcs が {len(srcs)} 件です（2〜3件）')
            for x in srcs:
                u = urlparse(x['u'])
                if u.scheme not in ('http', 'https') or '.' not in u.netloc or re.search(r'\s', x['u']):
                    errs.append(f'{p} URL の形式が正しくありません: {x["u"]}')

        # zu: 図解。{k, t, ...} か null
        errs += [f'{p} {e}' for e in validate_zu(s['zu'])]

        texts = [s['title'], s['lead'], s['life'], s['biz'], s['upd']] + list(s['body']) + list(s['dig'])
        if isinstance(figs, list):
            texts += [f.get('v', '') + f.get('l', '') for f in figs if isinstance(f, dict)]
        if isinstance(tl, list):
            texts += [t.get('t', '') for t in tl if isinstance(t, dict)]
        if isinstance(terms, list):
            texts += [t.get('t', '') + t.get('d', '') for t in terms if isinstance(t, dict)]
        texts = [t for t in texts if isinstance(t, str)]
        foreign = sorted({ch for t in texts for ch in FOREIGN_RE.findall(t)})
        if foreign:
            errs.append(f'{p} 日本語以外の文字が混ざっています: {"".join(foreign)}')
        words = sorted({w for t in texts for w in LATIN_WORD_RE.findall(t) if len(w) >= 4})
        if words:
            warns.append(f'{p} 英単語が入っています（意図したものか確認）: {", ".join(words)}')

    counts = {c: sum(1 for s in data if isinstance(s, dict) and s.get('cat') == c) for c in CATS}
    for c, (lo, hi) in CAT_RANGE.items():
        if edition == '朝刊' and not lo <= counts[c] <= hi:
            warns.append(f'{c} が {counts[c]} 本です（目安 {lo}〜{hi} 本）')
    zus = [s['zu'] for s in data if isinstance(s, dict) and isinstance(s.get('zu'), dict)]
    if data and len(zus) < ZU_SHARE * len(data):
        warns.append(f'zu（図解）が {len(zus)} / {len(data)} 本です。経済・企業・国際の記事を中心に3割以上に付けてください')
    kinds = {z.get('k') for z in zus}
    if len(zus) >= 5 and len(kinds) < 2:
        warns.append('zu の種類が1つだけです。flow・vs・bars を中身に合わせて使い分けてください')
    n_life = sum(1 for s in data if isinstance(s, dict) and is_str(s.get('life')))
    if data and n_life > LIFE_SHARE * len(data):
        warns.append(f'life が {n_life} / {len(data)} 本に書かれています。くらしに具体的につながる記事だけに絞ってください')
    n_biz = sum(1 for s in data if isinstance(s, dict) and is_str(s.get('biz')))
    if data and n_biz > BIZ_SHARE * len(data):
        warns.append(f'biz が {n_biz} / {len(data)} 本に書かれています。仕事や業界に具体的につながる記事だけに絞ってください')
    n_b3 = sum(1 for s in data if isinstance(s, dict) and isinstance(s.get('body'), list) and len(s['body']) == 3)
    if edition == '朝刊' and data and n_b3 < BODY3_SHARE * len(data):
        warns.append(f'3段落の記事が {n_b3} / {len(data)} 本です。経済・企業・国際の重要な記事は3段落（背景・見通しまで）で書いてください')
    for w in favs:
        n = sum(1 for s in data if isinstance(s, dict) and s.get('cat') == FAVCAT
                and isinstance(s.get('kw'), list) and s['kw'][:1] == [w])
        if n > FAV_PER_WORD:
            warns.append(f'お気に入り「{w}」の記事が {n} 本です（目安 {FAV_PER_WORD} 本まで）')
    return errs, warns


def foreign_in(texts):
    return sorted({ch for t in texts if isinstance(t, str) for ch in FOREIGN_RE.findall(t)})


def check_len(errs, name, v, mx, mn=0):
    """空でない文字列で mn〜mx 字か。"""
    if not is_str(v):
        errs.append(f'{name} は空でない文字列にしてください')
        return False
    if len(v) > mx:
        errs.append(f'{name} が {len(v)} 字です（最大 {mx} 字）')
    elif len(v) < mn:
        errs.append(f'{name} が {len(v)} 字です（{mn}〜{mx} 字）')
    return True


def check_srcs(errs, name, srcs, lo, hi):
    if not (isinstance(srcs, list) and lo <= len(srcs) <= hi and all(
            isinstance(x, dict) and sorted(x) == ['n', 'u'] and is_str(x['n']) and is_str(x['u']) for x in srcs)):
        errs.append(f'{name} は {{n, u}} の配列 {lo}〜{hi} 件にしてください')
        return
    for x in srcs:
        u = urlparse(x['u'])
        if u.scheme not in ('http', 'https') or '.' not in u.netloc or re.search(r'\s', x['u']):
            errs.append(f'{name} の URL の形式が正しくありません: {x["u"]}')


def validate_zu(z, is_idx=None):
    """図解。flow（矢印でつなぐ）・vs（2列で比べる）・bars（数字の棒）。エラーのリストを返す。null は可。
    is_idx を渡したとき（今日のつながり）だけ、flow の各箱に記事のインデックス i を付けられる。"""
    if z is None:
        return []
    errs = []
    if not (isinstance(z, dict) and z.get('k') in ZU_KINDS):
        return [f'zu は {{k: {"/".join(ZU_KINDS)}, ...}} か null にしてください']
    k = z['k']
    allowed = {'flow': {'k', 't', 'n', 'note'}, 'vs': {'k', 't', 'a', 'b', 'rows', 'note'},
               'bars': {'k', 't', 'u', 'rows', 'note'}}[k]
    need = allowed - {'note'}
    if not need <= set(z) or not set(z) <= allowed:
        return [f'zu（{k}）は {{{", ".join(sorted(need))}}}（note は任意）の形にしてください']
    check_len(errs, 'zu.t', z['t'], ZU_T_MAX)
    if 'note' in z and not (isinstance(z['note'], str) and len(z['note']) <= ZU_NOTE_MAX):
        errs.append(f'zu.note は {ZU_NOTE_MAX} 字以内の文字列にしてください')
    texts = [z['t'], z.get('note', '')]
    if k == 'flow':
        ns = z['n']
        if not (isinstance(ns, list) and ZU_FLOW_N[0] <= len(ns) <= ZU_FLOW_N[1]):
            return errs + [f'zu.n（flow の箱）は {ZU_FLOW_N[0]}〜{ZU_FLOW_N[1]} 個にしてください']
        for j, n in enumerate(ns):
            keys = {'t', 's', 'i'} if is_idx else {'t', 's'}
            if not (isinstance(n, dict) and {'t', 's'} <= set(n) <= keys):
                errs.append(f'zu.n[{j}] は {{t, s{", i" if is_idx else ""}}} の形にしてください（s は補足、なければ ""）')
                continue
            check_len(errs, f'zu.n[{j}].t', n['t'], ZU_FLOW_T_MAX)
            if not (isinstance(n['s'], str) and len(n['s']) <= ZU_FLOW_S_MAX):
                errs.append(f'zu.n[{j}].s は {ZU_FLOW_S_MAX} 字以内の文字列にしてください（なければ ""）')
            if is_idx and 'i' in n and n['i'] is not None and not is_idx(n['i']):
                errs.append(f'zu.n[{j}].i は記事のインデックスか null にしてください')
            texts += [n.get('t'), n.get('s')]
    elif k == 'vs':
        check_len(errs, 'zu.a', z['a'], ZU_VS_H_MAX)
        check_len(errs, 'zu.b', z['b'], ZU_VS_H_MAX)
        rows = z['rows']
        if not (isinstance(rows, list) and ZU_VS_ROWS[0] <= len(rows) <= ZU_VS_ROWS[1]):
            return errs + [f'zu.rows（vs）は {ZU_VS_ROWS[0]}〜{ZU_VS_ROWS[1]} 行にしてください']
        for j, r in enumerate(rows):
            if not (isinstance(r, dict) and sorted(r) == ['a', 'b', 'l']):
                errs.append(f'zu.rows[{j}] は {{l, a, b}} の形にしてください')
                continue
            check_len(errs, f'zu.rows[{j}].l', r['l'], ZU_VS_L_MAX)
            check_len(errs, f'zu.rows[{j}].a', r['a'], ZU_VS_CELL_MAX)
            check_len(errs, f'zu.rows[{j}].b', r['b'], ZU_VS_CELL_MAX)
            texts += [r.get('l'), r.get('a'), r.get('b')]
        texts += [z['a'], z['b']]
    else:
        if not (isinstance(z['u'], str) and len(z['u']) <= ZU_BARS_U_MAX):
            errs.append(f'zu.u（単位）は {ZU_BARS_U_MAX} 字以内の文字列にしてください（なければ ""）')
        rows = z['rows']
        if not (isinstance(rows, list) and ZU_BARS_ROWS[0] <= len(rows) <= ZU_BARS_ROWS[1]):
            return errs + [f'zu.rows（bars）は {ZU_BARS_ROWS[0]}〜{ZU_BARS_ROWS[1]} 行にしてください']
        for j, r in enumerate(rows):
            if not (isinstance(r, dict) and {'l', 'v'} <= set(r) <= {'l', 'v', 'hi'}):
                errs.append(f'zu.rows[{j}] は {{l, v}}（強調する行だけ "hi": true）の形にしてください')
                continue
            check_len(errs, f'zu.rows[{j}].l', r['l'], ZU_BARS_L_MAX)
            v = r['v']
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                errs.append(f'zu.rows[{j}].v は 0 以上の数値にしてください（文字列にしない）: {v!r}')
            if 'hi' in r and not isinstance(r['hi'], bool):
                errs.append(f'zu.rows[{j}].hi は true/false にしてください')
            texts.append(r.get('l'))
    f = foreign_in(texts)
    if f:
        errs.append(f'zu に日本語以外の文字が混ざっています: {"".join(f)}')
    return errs


def validate_mkt(m, is_idx, nrows=MKT_ROWS):
    """マーケット欄: {asof, rows: [{g, n, v, ch, pct}], note, watch, rel} か null。"""
    errs, warns = [], []
    if m is None:
        return [], ['mkt がありません（マーケット欄が出ません）。調べられなかったときだけ null にしてください']
    keys = ['asof', 'note', 'rel', 'rows', 'watch']
    if not (isinstance(m, dict) and sorted(m) == keys):
        return [f'mkt は {{{", ".join(keys)}}} か null にしてください'], []
    check_len(errs, 'mkt.asof', m['asof'], MKT_ASOF_MAX)
    check_len(errs, 'mkt.note', m['note'], MKT_NOTE_MAX)
    rows = m['rows']
    if not (isinstance(rows, list) and len(rows) <= nrows[1]):
        errs.append(f'mkt.rows は {nrows[1]} 行までの配列にしてください')
        rows = rows if isinstance(rows, list) else []
    elif len(rows) < nrows[0]:
        warns.append(f'mkt.rows が {len(rows)} 行です（目安 {nrows[0]}〜{nrows[1]} 行）')
    last_g, names = -1, []
    for j, r in enumerate(rows):
        p = f'mkt.rows[{j}]'
        if not (isinstance(r, dict) and sorted(r) == ['ch', 'g', 'n', 'pct', 'v']):
            errs.append(f'{p} は {{g, n, v, ch, pct}} の形にしてください')
            continue
        if r['g'] not in MKT_GROUPS:
            errs.append(f'{p}.g は {"・".join(MKT_GROUPS)} のどれかにしてください: {r["g"]!r}')
        else:
            gi = MKT_GROUPS.index(r['g'])
            if gi < last_g:
                errs.append(f'{p} グループの順（{"→".join(MKT_GROUPS)}）に並べてください')
            last_g = max(last_g, gi)
        if not is_str(r['n']) or len(r['n']) > 16:
            errs.append(f'{p}.n は16字以内の指標名にしてください')
        else:
            names.append(r['n'])
        if not (isinstance(r['v'], str) and MKT_NUM_RE.match(r['v'])):
            errs.append(f'{p}.v は数値の文字列にしてください（例 "38,512.30"）: {r["v"]!r}')
        for k in ('ch', 'pct'):
            if not (isinstance(r[k], str) and (r[k] == '' or MKT_NUM_RE.match(r[k]))):
                errs.append(f'{p}.{k} は符号つきの数値の文字列か "" にしてください（例 "+120.5" "-0.85%"）: {r[k]!r}')
        if isinstance(r['pct'], str) and r['pct'] and not r['pct'].endswith('%'):
            errs.append(f'{p}.pct は % で終えてください: {r["pct"]!r}')
    if len(set(names)) != len(names):
        errs.append('mkt.rows に同じ指標名があります（推移のグラフは名前で日をまたいでつなぐ）')
    for need in MKT_REQUIRED:
        if names and not any(need in n for n in names):
            warns.append(f'mkt.rows に「{need}」がありません')
    w = m['watch']
    if not (isinstance(w, list) and len(w) <= MKT_WATCH_N and all(is_str(t) for t in w)):
        errs.append(f'mkt.watch は文字列 0〜{MKT_WATCH_N} 個にしてください')
    else:
        for j, t in enumerate(w):
            check_len(errs, f'mkt.watch[{j}]', t, MKT_WATCH_MAX)
    rel = m['rel']
    if not (isinstance(rel, list) and len(rel) <= 4 and all(is_idx(i) for i in rel)):
        errs.append('mkt.rel は関係する記事のインデックス 0〜4 個にしてください')
    f = foreign_in([m.get('asof'), m.get('note')] + (w if isinstance(w, list) else []))
    if f:
        errs.append(f'mkt に日本語以外の文字が混ざっています: {"".join(f)}')
    return errs, warns


def validate_deep(dp, is_idx):
    """きょうの深掘り: {emoji, t, lead, figs, zu, secs, views, watch, rel, srcs} か null。"""
    errs, warns = [], []
    if dp is None:
        return [], ['deep がありません（きょうの深掘りが出ません）']
    keys = ['emoji', 'figs', 'lead', 'rel', 'secs', 'srcs', 't', 'views', 'watch', 'zu']
    if not (isinstance(dp, dict) and sorted(dp) == keys):
        return [f'deep は {{{", ".join(keys)}}} か null にしてください'], []
    if not (is_str(dp['emoji']) and EMOJI_ONLY_RE.fullmatch(dp['emoji']) and len(dp['emoji']) <= 8):
        errs.append(f'deep.emoji は絵文字1つにしてください: {dp["emoji"]!r}')
    check_len(errs, 'deep.t', dp['t'], DEEP_T_MAX)
    check_len(errs, 'deep.lead', dp['lead'], DEEP_LEAD_MAX)
    if dp['zu'] is None:
        warns.append('deep.zu（図解）がありません。深掘りには図解を1つ付けてください')
    errs += ['deep.' + e for e in validate_zu(dp['zu'])]
    figs = dp['figs']
    if not (isinstance(figs, list) and len(figs) <= 3 and all(
            isinstance(f, dict) and sorted(f) == ['l', 'v'] and is_str(f['v']) and is_str(f['l']) for f in figs)):
        errs.append('deep.figs は {v, l} の配列 0〜3 個にしてください')
    secs = dp['secs']
    texts = [dp['t'], dp['lead']]
    if not (isinstance(secs, list) and DEEP_SECS[0] <= len(secs) <= DEEP_SECS[1]):
        errs.append(f'deep.secs は {DEEP_SECS[0]}〜{DEEP_SECS[1]} 節にしてください')
    else:
        for j, x in enumerate(secs):
            if not (isinstance(x, dict) and sorted(x) == ['h', 'p']):
                errs.append(f'deep.secs[{j}] は {{h, p}} にしてください')
                continue
            check_len(errs, f'deep.secs[{j}].h', x['h'], DEEP_H_MAX)
            check_len(errs, f'deep.secs[{j}].p', x['p'], DEEP_P_MAX, DEEP_P_MIN)
            texts += [x['h'], x['p']]
    views = dp['views']
    if not (isinstance(views, list) and DEEP_VIEWS[0] <= len(views) <= DEEP_VIEWS[1]):
        errs.append(f'deep.views は {DEEP_VIEWS[0]}〜{DEEP_VIEWS[1]} 個にしてください')
    else:
        for j, v in enumerate(views):
            if not (isinstance(v, dict) and sorted(v) == ['say', 'who']):
                errs.append(f'deep.views[{j}] は {{who, say}} にしてください')
                continue
            check_len(errs, f'deep.views[{j}].who', v['who'], DEEP_WHO_MAX)
            check_len(errs, f'deep.views[{j}].say', v['say'], DEEP_SAY_MAX)
            texts += [v['who'], v['say']]
    wt = dp['watch']
    if not (isinstance(wt, list) and DEEP_WATCH[0] <= len(wt) <= DEEP_WATCH[1]):
        errs.append(f'deep.watch は {DEEP_WATCH[0]}〜{DEEP_WATCH[1]} 個にしてください')
    else:
        for j, t in enumerate(wt):
            check_len(errs, f'deep.watch[{j}]', t, DEEP_WATCH_MAX)
            texts.append(t)
    rel = dp['rel']
    if not (isinstance(rel, list) and 1 <= len(rel) <= 4 and all(is_idx(i) for i in rel)):
        errs.append('deep.rel は関係する記事のインデックス 1〜4 個にしてください')
    check_srcs(errs, 'deep.srcs', dp['srcs'], 2, 5)
    f = foreign_in(texts)
    if f:
        errs.append(f'deep に日本語以外の文字が混ざっています: {"".join(f)}')
    return errs, warns


def validate_brief(br, data, rng=BRIEF_N):
    """ビジネス短信: [{c, t, s, n, u}] を rng 件。昼刊・夕刊で足した短信には、スクリプトが e（刊の名前）を付ける。"""
    errs, warns = [], []
    if not (isinstance(br, list) and len(br) <= rng[1]):
        return [f'brief（ビジネス短信）は {rng[1]} 件までの配列にしてください'], []
    if len(br) < rng[0]:
        warns.append(f'brief（ビジネス短信）が {len(br)} 件です（目安 {rng[0]}〜{rng[1]} 件）')
    titles = {s.get('title') for s in data if isinstance(s, dict)}
    cats = [c for c in CATS if c != FAVCAT]
    n_corp = 0
    for j, b in enumerate(br):
        p = f'brief[{j}]'
        if isinstance(b, dict) and 'e' in b and b['e'] in EDITIONS[1:]:
            b = {k: v for k, v in b.items() if k != 'e'}
        if not (isinstance(b, dict) and sorted(b) == ['c', 'n', 's', 't', 'u']):
            errs.append(f'{p} は {{c, t, s, n, u}} の形にしてください')
            continue
        if b['c'] not in cats:
            errs.append(f'{p}.c は {"・".join(cats)} のどれかにしてください: {b["c"]!r}')
        n_corp += b['c'] in BRIEF_CORP
        check_len(errs, f'{p}.t', b['t'], BRIEF_T_MAX)
        check_len(errs, f'{p}.s', b['s'], BRIEF_S_MAX)
        check_len(errs, f'{p}.n', b['n'], 30)
        if b['t'] in titles:
            warns.append(f'{p} は主要記事と同じ見出しです。短信には主要記事にない出来事を入れてください')
        check_srcs(errs, p, [{'n': b['n'], 'u': b['u']}] if is_str(b['u']) else [], 1, 1)
        if EMOJI_RE.search(str(b['t'])):
            errs.append(f'{p}.t に絵文字が入っています')
        f = foreign_in([b['t'], b['s']])
        if f:
            errs.append(f'{p} 日本語以外の文字が混ざっています: {"".join(f)}')
    if br and n_corp < len(br) * 0.6:
        warns.append(f'brief のうち{"・".join(BRIEF_CORP)}が {n_corp} 件です。短信は企業・業界の動き（決算・人事・提携・新製品など）を中心にしてください')
    return errs, warns


def validate_ed(ed, is_idx):
    """社説・論調くらべ: {topic, papers: [{n, t, say}], point, i} か null。"""
    errs, warns = [], []
    if ed is None:
        return [], []
    keys = ['i', 'papers', 'point', 'topic']
    if not (isinstance(ed, dict) and sorted(ed) == keys):
        return [f'ed は {{{", ".join(keys)}}} か null にしてください'], []
    check_len(errs, 'ed.topic', ed['topic'], ED_TOPIC_MAX)
    check_len(errs, 'ed.point', ed['point'], ED_POINT_MAX)
    if ed['i'] is not None and not is_idx(ed['i']):
        errs.append('ed.i は関係する記事のインデックスか null にしてください')
    ps = ed['papers']
    texts = [ed['topic'], ed['point']]
    if not (isinstance(ps, list) and ED_PAPERS[0] <= len(ps) <= ED_PAPERS[1]):
        errs.append(f'ed.papers は {ED_PAPERS[0]}〜{ED_PAPERS[1]} 紙にしてください')
    else:
        for j, x in enumerate(ps):
            if not (isinstance(x, dict) and sorted(x) == ['n', 'say', 't']):
                errs.append(f'ed.papers[{j}] は {{n, t, say}} にしてください')
                continue
            check_len(errs, f'ed.papers[{j}].n', x['n'], ED_N_MAX)
            check_len(errs, f'ed.papers[{j}].t', x['t'], ED_T_MAX)
            check_len(errs, f'ed.papers[{j}].say', x['say'], ED_SAY_MAX)
            texts += [x['say']]
        names = [x.get('n') for x in ps if isinstance(x, dict)]
        if len(set(names)) != len(names):
            errs.append('ed.papers に同じ新聞があります')
    f = foreign_in(texts)
    if f:
        errs.append(f'ed に日本語以外の文字が混ざっています: {"".join(f)}')
    return errs, warns


def validate_day(day, data, today=None):
    """特集データ（今日を3行で・まずはこの3本・ほっとひと息・予定・クイズなど）を検証する。(errors, warnings) を返す。"""
    errs, warns = [], []
    if not isinstance(day, dict):
        return ['特集データがオブジェクト（{...}）になっていません'], []
    missing = [k for k in DAY_KEYS if k not in day]
    extra = [k for k in day if k not in DAY_KEYS + DAY_OPT]
    if missing:
        return [f'特集データの項目が足りません: {", ".join(missing)}'], []
    if extra:
        errs.append(f'特集データに余分な項目があります: {", ".join(extra)}')
    data = data if isinstance(data, list) else []
    n = len(data)
    is_idx = lambda i: isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n
    is_main = lambda i: is_idx(i) and isinstance(data[i], dict) and data[i].get('cat') != FAVCAT

    errs += validate_sum(day['sum'])

    pk = day['picks']
    if not (isinstance(pk, list) and len(pk) == PICKS_N and all(is_main(i) for i in pk)):
        errs.append(f'picks（まずはこの3本）はお気に入り以外の記事のインデックス {PICKS_N} 個にしてください（0〜{n - 1}）')
    elif len(set(pk)) != len(pk):
        errs.append('picks に重複があります')

    sl = day['smile']
    if sl is not None and not is_idx(sl):
        errs.append(f'smile（ほっとひと息）は記事のインデックスか null にしてください（0〜{n - 1}）')
    elif isinstance(pk, list) and sl in pk:
        warns.append('smile が picks と同じ記事です。別の記事にすると読み物が増えます')

    e, w = validate_cal(day['cal'], n, today)
    errs += e; warns += w

    e, w = validate_mkt(day['mkt'], is_idx)
    errs += e; warns += w
    e, w = validate_deep(day['deep'], is_idx)
    errs += e; warns += w
    br = day['brief']
    if isinstance(br, list) and any(isinstance(b, dict) and 'e' in b for b in br):   # 昼刊・夕刊の短信が足されたページ
        n_am = sum(1 for b in br if not (isinstance(b, dict) and 'e' in b))
        if n_am > BRIEF_N[1]:
            errs.append(f'朝刊の brief（ビジネス短信）は {BRIEF_N[1]} 件までにしてください')
        e, w = validate_brief(br, data, (0, BRIEF_N[1] + ED_BRIEF_N[1] * 2))
    else:
        e, w = validate_brief(br, data)
    errs += e; warns += w
    e, w = validate_ed(day['ed'], is_idx)
    errs += e; warns += w

    if day['zu'] is None:
        warns.append('zu（今日のつながり）がありません。今日いちばん太い因果の流れを flow で描いてください')
    elif isinstance(day['zu'], dict) and day['zu'].get('k') != 'flow':
        errs.append('zu（今日のつながり）は flow にしてください')
    else:
        errs += ['今日のつながりの' + e for e in validate_zu(day['zu'], is_idx)]

    if 'eds' in day:
        e, w = validate_eds(day['eds'], n, is_idx)
        errs += e; warns += w
    return errs, warns


def validate_sum(sm, name='sum（今日を3行で）'):
    if not (isinstance(sm, list) and len(sm) == SUM_N and all(is_str(t) for t in sm)):
        return [f'{name} は文字列 {SUM_N} 要素にしてください']
    errs = []
    for j, t in enumerate(sm):
        if len(t) > SUM_MAX:
            errs.append(f'sum[{j}] が {len(t)} 字です（最大 {SUM_MAX} 字）')
    foreign = sorted({ch for t in sm for ch in FOREIGN_RE.findall(t)})
    if foreign:
        errs.append(f'sum に日本語以外の文字が混ざっています: {"".join(foreign)}')
    return errs


def validate_cal(cal, n, today=None):
    """これからの予定: [{d, t, k, i}] を最大 CAL_N 件。n は記事の数。"""
    errs, warns = [], []
    is_idx = lambda i: isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n
    if not (isinstance(cal, list) and len(cal) <= CAL_N):
        return [f'cal（これからの予定）は最大 {CAL_N} 件の配列にしてください（なければ []）'], []
    last = ''
    for j, c in enumerate(cal):
        p = f'cal[{j}]'
        if not (isinstance(c, dict) and sorted(c) == ['d', 'i', 'k', 't'] and is_str(c['t']) and isinstance(c['d'], str)):
            errs.append(f'{p} は {{d, t, k, i}} の形にしてください')
            continue
        if c['k'] not in CAL_KINDS:
            errs.append(f'{p}.k は {"・".join(CAL_KINDS)} のどれかにしてください: {c["k"]!r}')
        if not DATE_RE.match(c['d']):
            errs.append(f'{p}.d は YYYY.MM.DD にしてください: {c["d"]!r}')
        elif today and c['d'] < f'{today:%Y.%m.%d}':
            warns.append(f'{p} の日付 {c["d"]} は今日より前です。これからの予定だけを載せてください')
        elif c['d'] < last:
            errs.append(f'{p} 日付の早い順に並べてください')
        last = c['d'] if DATE_RE.match(c['d']) else last
        if len(c['t']) > CAL_T_MAX:
            errs.append(f'{p}.t が {len(c["t"])} 字です（最大 {CAL_T_MAX} 字）')
        if c['i'] is not None and not is_idx(c['i']):
            errs.append(f'{p}.i は関係する記事のインデックスか null にしてください（0〜{n - 1}）')
        if FOREIGN_RE.search(c['t']):
            errs.append(f'{p} 日本語以外の文字が混ざっています')
    return errs, warns


def validate_eds(eds, n, is_idx):
    """昼刊・夕刊の記録: [{e, at, from, sum, mkt?}]。スクリプトが作るので、壊れていないかだけを見る。"""
    errs, warns = [], []
    if not isinstance(eds, list):
        return ['eds は配列にしてください'], []
    last_e, last_from = 0, 0
    for j, x in enumerate(eds):
        p = f'eds[{j}]'
        if not (isinstance(x, dict) and {'e', 'at', 'from', 'sum'} <= set(x) <= {'e', 'at', 'from', 'sum', 'mkt'}):
            errs.append(f'{p} は {{e, at, from, sum, mkt}} の形にしてください')
            continue
        if x['e'] not in EDITIONS[1:] or EDITIONS.index(x['e']) <= last_e:
            errs.append(f'{p}.e は昼刊・夕刊の順にしてください: {x["e"]!r}')
        else:
            last_e = EDITIONS.index(x['e'])
        f = x['from']
        if not (isinstance(f, int) and not isinstance(f, bool) and last_from <= f <= n):
            errs.append(f'{p}.from（その刊の最初の記事の番号）が正しくありません: {f!r}')
        else:
            last_from = f
        if not (isinstance(x['at'], str) and re.fullmatch(r'\d{2}:\d{2}', x['at'])):
            errs.append(f'{p}.at は HH:MM にしてください')
        errs += [f'{p}.' + e for e in validate_sum(x['sum'])]
        if 'mkt' in x:
            me, _ = validate_mkt(x['mkt'], is_idx, ED_MKT_ROWS)
            errs += [f'{p}.' + m for m in me]
    return errs, warns


def validate_eday(eday, data, base, edition, today=None):
    """昼刊・夕刊の特集データ {sum, mkt, brief, cal} を検証する。
    data はその刊で足す記事、base はその前の記事の数。mkt・cal は null なら朝刊（前の刊）のものを残す。"""
    if not isinstance(eday, dict):
        return ['特集データがオブジェクト（{...}）になっていません'], []
    if sorted(eday) != EDAY_KEYS:
        return [f'{edition}の特集データは {{{", ".join(EDAY_KEYS)}}} の4項目にしてください（mkt・cal は変えないなら null）'], []
    n = base + (len(data) if isinstance(data, list) else 0)
    is_idx = lambda i: isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n
    errs, warns = validate_sum(eday['sum'], f'sum（{edition}を3行で）'), []
    if eday['mkt'] is None:
        warns.append(f'mkt が null です。{edition}のマーケット欄は前の刊の値のままになります')
    else:
        e, w = validate_mkt(eday['mkt'], is_idx, ED_MKT_ROWS)
        errs += e; warns += w
    e, w = validate_brief(eday['brief'], data, ED_BRIEF_N)
    errs += e; warns += w
    if eday['cal'] is not None:
        e, w = validate_cal(eday['cal'], n, today)
        errs += e; warns += w
    return errs, warns


def jst_hhmm():
    return datetime.datetime.now(ZoneInfo('Asia/Tokyo')).strftime('%H:%M')


def edition_base(html, edition):
    """昼刊・夕刊を足す前のページの状態: (記事, 特集, 残す刊の記録, 消す刊の名前)。
    同じ刊やそれより後の刊がもう載っていれば（作り直し）、その分を落とす。"""
    data, day = extract_s(html), extract_day(html)
    if day is None:
        raise SystemExit('エラー: 公開中のページに特集データ（const DAY）がありません。朝刊として作り直してください')
    k = EDITIONS.index(edition)
    eds = [x for x in day.get('eds') or [] if isinstance(x, dict)]
    keep = [x for x in eds if x.get('e') in EDITIONS and EDITIONS.index(x['e']) < k]
    drop = [x for x in eds if x not in keep]
    cut = min([x.get('from', len(data)) for x in drop] + [len(data)])
    return data[:cut], day, keep, [x.get('e') for x in drop]


def merge_edition(html, data, eday, edition, at):
    """今日のページに昼刊・夕刊を足す。(記事, 特集) を返す。"""
    base, day, keep, dropped = edition_base(html, edition)
    cut = len(base)
    day = json.loads(json.dumps(day))
    for c in day.get('cal') or []:   # 作り直しで消えた記事を指す予定は、つながりを外す
        if isinstance(c, dict) and isinstance(c.get('i'), int) and c['i'] >= cut:
            c['i'] = None
    entry = {'e': edition, 'at': at, 'from': cut, 'sum': eday['sum']}
    if eday['mkt'] is not None:
        entry['mkt'] = eday['mkt']
    day['eds'] = keep + [entry]
    if eday['cal'] is not None:
        day['cal'] = eday['cal']
    day['brief'] = [b for b in day.get('brief') or [] if not (isinstance(b, dict) and b.get('e') in dropped + [edition])] \
        + [dict(b, e=edition) for b in eday['brief']]
    return base + data, day


def report(errs, warns):
    for w in warns:
        print(f'注意: {w}')
    for e in errs:
        print(f'エラー: {e}')
    if errs:
        print(f'\n検証失敗: エラー {len(errs)} 件 / 注意 {len(warns)} 件')
    else:
        print(f'検証OK（注意 {len(warns)} 件）')


def sub_once(regex, repl, text, name):
    out, n = regex.subn(repl, text)
    if n != 1:
        raise SystemExit(f'エラー: {name} の置換箇所が {n} か所見つかりました（1か所のはず）。HTML の構造が変わっていないか確認してください')
    return out


def skeleton(html):
    """書き換えてよい7か所を伏せた HTML。デザインが変わっていないかの比較に使う。"""
    html = S_RE.sub('const S = [];', html)
    html = PAST_RE.sub('const PAST = [];', html)
    html = DAY_RE.sub('const DAY = {};', html)
    html = FAV_RE.sub('const FAV = [];', html)
    html = DATELINE_RE.sub(r'\1#\2', html)
    html = COLOPHON_RE.sub(r'\1#\2', html)
    return KEY_RE.sub("const KEY = '#';", html)


def past_js(past):
    """1日1行の JSON 配列（ページを軽く保つため字下げしない）。"""
    lines = [json.dumps(p, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/') for p in past]
    return '[\n' + ',\n'.join(lines) + '\n]'


def build(html, data, favs, day, d, past=()):
    past = list(past)
    js = json.dumps(data, ensure_ascii=False, indent=1).replace('</', '<\\/')
    dj = json.dumps(day, ensure_ascii=False, indent=1).replace('</', '<\\/')
    fj = json.dumps(list(favs), ensure_ascii=False).replace('</', '<\\/')
    out = sub_once(S_RE, lambda _: f'const S = {js};', html, '記事データ（const S）')
    out = sub_once(DAY_RE, lambda _: f'const DAY = {dj};', out, '特集データ（const DAY）')
    out = sub_once(FAV_RE, lambda _: f'const FAV = {fj};', out, 'お気に入りワード（const FAV）')
    pj = past_js(past)
    out = sub_once(PAST_RE, lambda _: f'const PAST = {pj};', out, '過去の記録（const PAST）')
    out = sub_once(DATELINE_RE, lambda m: m.group(1) + label(d) + m.group(2), out, '日付（dateline）')
    out = sub_once(COLOPHON_RE, lambda m: m.group(1) + f'{d:%Y.%m.%d}' + m.group(2), out, '日付（フッター）')
    out = sub_once(KEY_RE, lambda _: f"const KEY = 'brief-{d:%Y%m%d}-read';", out, '既読キー（KEY）')
    if skeleton(out) != skeleton(html):
        raise SystemExit('エラー: 許可された7か所以外が変わっています')
    if extract_s(out) != data or extract_day(out) != day or extract_past(out) != past:
        raise SystemExit('エラー: 書き込んだデータを読み戻せません')
    return out


def main():
    ap = argparse.ArgumentParser(description='「今日のニュース」の検証・差し替えツール')
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('date', help='JST の今日の日付を表示')
    p = sp.add_parser('extract', help='既存 HTML から記事データを取り出す')
    p.add_argument('--html', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--day-out', help='特集データ（const DAY）の書き出し先。古いページにはない')
    p = sp.add_parser('history', help='既存 HTML から前回と過去の見出しを表示する')
    p.add_argument('--html', required=True)
    p.add_argument('--days', type=int, default=7, help='表示する日数（前回分を含む）')
    p = sp.add_parser('edition', help='公開中のページが今日の何刊まで出ているかと、今日の見出しを表示する（昼刊・夕刊用）')
    p.add_argument('--html', required=True)
    p.add_argument('--edition', required=True, choices=EDITIONS[1:])
    p.add_argument('--date', help='YYYY.MM.DD（省略時は JST の今日）')
    p = sp.add_parser('check', help='記事データを検証する')
    p.add_argument('--data', required=True)
    p.add_argument('--day', required=True, help='今日の特集データ（JSON）')
    p.add_argument('--favs', help='今朝調べたお気に入りワード（JSON 配列）。省略時は []')
    p.add_argument('--prev', help='公開中のページ（前回分）。昼刊・夕刊では必須')
    p.add_argument('--edition', choices=EDITIONS, default='朝刊')
    p.add_argument('--date', help='YYYY.MM.DD（省略時は JST の今日）')
    p = sp.add_parser('build', help='検証して HTML を差し替える')
    p.add_argument('--html', required=True, help='デザインの正本（template/briefing.html）')
    p.add_argument('--prev', help='公開中のページ（前回分）。過去の記録を引き継ぐ')
    p.add_argument('--data', required=True, help='今日の記事データ（JSON）')
    p.add_argument('--day', required=True, help='今日の特集データ（JSON）')
    p.add_argument('--favs', help='今朝調べたお気に入りワード（JSON 配列）。省略時は []')
    p.add_argument('--out', required=True, help='公開用 HTML の出力先')
    p.add_argument('--edition', choices=EDITIONS, default='朝刊',
                   help='朝刊（ページを作る）・昼刊・夕刊（--prev の今日のページに記事を足す）')
    p.add_argument('--time', help='HH:MM（昼刊・夕刊の時刻。省略時は JST の今）')
    p.add_argument('--date', help='YYYY.MM.DD（省略時は JST の今日）')
    a = ap.parse_args()

    if a.cmd == 'date':
        print(label(jst_today()))
        return
    if a.cmd == 'extract':
        with open(a.html, encoding='utf-8') as f:
            html = f.read()
        data = extract_s(html)
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print(f'{len(data)} 本を {a.out} に書き出しました')
        if a.day_out:
            day = extract_day(html)
            if day is None:
                print('特集データ（const DAY）はこのページにありません')
            else:
                with open(a.day_out, 'w', encoding='utf-8') as f:
                    json.dump(day, f, ensure_ascii=False, indent=1)
                print(f'特集データを {a.day_out} に書き出しました')
        return
    if a.cmd == 'history':
        with open(a.html, encoding='utf-8') as f:
            html = f.read()
        pd = page_date(html)
        days = ([past_entry(pd, extract_s(html), extract_day(html))] if pd else []) + extract_past(html)
        shown = 0
        for p in days:
            if not isinstance(p, dict) or not p.get('heads'):
                continue
            if shown >= a.days:
                break
            print(f'## {p["d"]}')
            if p.get('deep'):
                print(f'- [深掘り] {p["deep"]}')
            for h in p['heads']:
                print(f'- [{h.get("c", "")}] {h.get("t", "")}')
            for t in p.get('brief') or []:
                print(f'- [短信] {t}')
            print()
            shown += 1
        if not shown:
            print('見出しの記録がありません')
        mk = [(p['d'], p.get('mk') or {}) for p in days if isinstance(p, dict) and p.get('mk')][:5]
        if mk:
            print('## 前回までの相場（前日比を確かめるのに使う。数値は必ず当日の報道で確認する）')
            for d_, m in mk:
                print(f'- {d_}: ' + ' / '.join(f'{k} {v}' for k, v in list(m.items())[:8]))
            print()
        return

    if a.cmd == 'edition':
        with open(a.html, encoding='utf-8') as f:
            html = f.read()
        d, pd = parse_date(a.date), page_date(html)
        if pd != d:
            print(f'今日（{d:%Y.%m.%d}）の朝刊はまだ出ていません（公開中のページは {pd:%Y.%m.%d} 版）。' if pd else
                  '公開中のページの日付が読めません。')
            print('→ 手順書の「今日の朝刊が出ていないとき」に従い、朝刊として作ってください。')
            sys.exit(2)
        base, day, keep, dropped = edition_base(html, a.edition)
        print(f'今日（{d:%Y.%m.%d}）のページ: 朝刊' + ''.join(f'・{x["e"]}（{x.get("at", "")}）' for x in keep))
        if dropped:
            print(f'注意: {"・".join(dropped)}はもう出ています。作り直すと、その分の記事と短信を入れ替えます')
        print(f'いまの記事: {len(base)} 本（番号 0〜{len(base) - 1}）。{a.edition}の記事の番号は {len(base)} から始まる（rel・cal・mkt.rel に使う）')
        mkt = (keep[-1].get('mkt') if keep and keep[-1].get('mkt') else None) or day.get('mkt') or {}
        if mkt:
            print(f'いまのマーケット欄: {mkt.get("asof", "")}')
            print('  ' + ' / '.join(f'{r.get("n")} {r.get("v")}（{r.get("ch") or "—"}）' for r in mkt.get('rows') or [] if isinstance(r, dict)))
        froms = [x['from'] for x in keep]
        print('\n## 今日すでに載せた記事（同じ出来事は新しい動きがあるときだけ、upd を付けて書く）')
        for i, s_ in enumerate(base):
            e_ = EDITIONS[sum(1 for f in froms if i >= f)]
            print(f'- [{i}] {e_}・{s_.get("cat", "")}: {s_.get("title", "")}')
        br = [b for b in day.get('brief') or [] if isinstance(b, dict) and b.get('e') not in dropped]
        if br:
            print('\n## 今日すでに載せた短信')
            for b in br:
                print(f'- {b.get("t", "")}')
        return

    data = load_json(a.data)
    favs = load_json(a.favs) if a.favs else []
    errs = validate_favs(favs)
    if errs:
        report(errs, [])
        sys.exit(1)
    day = load_json(a.day)
    d = parse_date(a.date)
    prev = None
    if getattr(a, 'prev', None):
        with open(a.prev, encoding='utf-8') as f:
            prev = f.read()
    if a.edition == '朝刊':
        errs, warns = validate(data, favs)
        e2, w2 = validate_day(day, data, d)
    else:
        if prev is None:
            raise SystemExit(f'エラー: {a.edition}には --prev（今日の朝刊が出ている公開中のページ）が必要です')
        if page_date(prev) != d:
            raise SystemExit(f'エラー: --prev のページは今日（{d:%Y.%m.%d}）の版ではありません。今日の朝刊が出ていないので、朝刊として作ってください')
        base = edition_base(prev, a.edition)[0]
        errs, warns = validate(data, favs, a.edition, len(base))
        e2, w2 = validate_eday(day, data, len(base), a.edition, d)
        if not errs and not e2:   # 足したあとのページ全体も確かめる
            data, day = merge_edition(prev, data, day, a.edition, getattr(a, 'time', None) or jst_hhmm())
            n = len(data)
            e3, _ = validate_eds(day['eds'], n, lambda i: isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n)
            e2 += ['足したあとのページ: ' + e for e in e3]
    errs, warns = errs + e2, warns + w2
    report(errs, warns)
    if errs:
        sys.exit(1)
    if a.cmd == 'build':
        with open(a.html, encoding='utf-8') as f:
            html = f.read()
        past, msg = carry_past(prev, d)
        print(msg)
        out = build(html, data, favs, day, d, past)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(out)
        print(f'{label(d)} {a.edition}（記事 {len(data)} 本）を {a.out} に書き出しました')


if __name__ == '__main__':
    main()
