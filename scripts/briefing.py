#!/usr/bin/env python3
"""「今日の20本」Artifact の記事データを検証し、HTML を差し替えるツール。

使い方:
  python3 scripts/briefing.py date
      JST の今日の日付を表示する（例: 2026.10.04 SUN）。
  python3 scripts/briefing.py extract --html work/current.html --out work/previous.json
      既存 HTML から記事データ（const S）を JSON として取り出す。
  python3 scripts/briefing.py history --html work/current.html
      既存 HTML から、前回と過去の日の見出しを日付ごとに表示する（続報さがし・重複よけ用）。
  python3 scripts/briefing.py check --data work/articles.json --day work/day.json [--favs work/favorites.json] [--prev work/current.html]
      記事データと「今日の特集」データを手順書のルールで検証する。エラーがあれば終了コード 1。
  python3 scripts/briefing.py build --html template/briefing.html --prev work/current.html --data work/articles.json --day work/day.json [--favs work/favorites.json] --out work/briefing.html
      検証に通ったら、許可された7か所（記事データ・特集データ・お気に入りワード・過去の記録・日付2か所・既読キー）だけを書き換えた HTML を出力する。
      --prev には公開中のページ（前回分）を渡す。前回分を「過去の記録」（const PAST）の先頭に足して引き継ぐ。

--favs は今朝調べたお気に入りワードの JSON 配列（例: ["東京ガス"]）。省略時は登録なし（[]）として扱う。
--day は「今日を3行で」「まずはこの3本」「ほっとひと息」「これからの予定」「ニュースクイズ」などのデータ（JSON オブジェクト）。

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
CATS = [FAVCAT, '国際', '政治', '経済', 'テック', '社会', 'スポーツ']
CAT_RANGE = {'国際': (3, 5), '政治': (2, 3), '経済': (4, 4), 'テック': (2, 3), '社会': (4, 5), 'スポーツ': (2, 3)}
TOTAL = 20                 # お気に入り以外の記事数
FAV_MAX = 10               # お気に入り記事の上限（ワードの上限と同じ）
FAV_PER_WORD = 2           # 1ワードあたりのお気に入り記事の目安
FAV_LEN = 30               # ワードの最大文字数（ページ側と同じ）
TITLE_MAX = 36             # 見出しの最大字数（スマホの一覧で2行に収まる長さ）
LEAD_MAX = 80              # リード文の目安（これを超えたら注意）
BODY_MIN, BODY_MAX = 120, 180
TALK_MAX = 80              # 話のネタ（talk）の最大字数
UPD_MAX = 80               # 続報（upd）: 前回からの変化の最大字数
LIFE_MAX = 80              # くらしとのつながり（life）の最大字数
QA_Q_MAX, QA_A_MAX = 40, 100  # 聞かれたら（qa）: 想定質問・答えの最大字数
ASK_MAX = 50               # 聞いてみる（ask）の最大字数
LIFE_SHARE = 0.75          # life を書く記事の割合の目安（これを超えたら注意。全記事に書くと目印の意味がなくなる）
# 考える（think）: 思考の型。ページにはこの名前がそのまま出る
THINK_TYPES = ['原因と結果', '立場を変える', '数字を読む', '反対から考える', '比べて考える', '自分が決めるなら', '事実と意見を分ける']
THINK_Q_MAX, THINK_HINT_MAX, THINK_VIEW_MAX = 60, 80, 160
THINK_SHARE = 0.5          # think を書く記事の割合の目安（これを下回ったら注意）
DRILL_Q_MAX, DRILL_STEP_MAX, DRILL_VIEW_MAX = 80, 60, 220
WORD_T_MAX, WORD_D_MAX, WORD_USE_MAX = 20, 80, 80
SUM_N, SUM_MAX = 3, 70     # 今日を3行で: 行数・1行の最大字数
CAL_N, CAL_T_MAX = 6, 40   # これからの予定: 最大の件数・1件の最大字数
PAST_DAYS = 60             # 過去の記録（const PAST）に残す日数（言葉帳・過去のまとめ）
PAST_DETAIL_DAYS = 14      # そのうち見出しとクイズまで残す日数（ページを重くしすぎないため）
PICKS_N = 3                # まずはこの3本
QUIZ_N, QUIZ_OPTS = 3, 3   # クイズの問題数・選択肢の数
KEYS = ['cat', 'kw', 'emoji', 'title', 'lead', 'figs', 'body', 'life', 'tl', 'terms', 'dig',
        'think', 'talk', 'qa', 'ask', 'upd', 'rel', 'srcs']
DAY_KEYS = ['sum', 'picks', 'smile', 'cal', 'drill', 'word', 'quiz']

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
    """1日分の記録: 3行まとめ・今日の言葉・今日の問い・クイズ（元記事の見出しつき）・見出し。"""
    data = data if isinstance(data, list) else []
    day = day if isinstance(day, dict) else {}
    title = lambda i: data[i].get('title', '') if isinstance(i, int) and 0 <= i < len(data) and isinstance(data[i], dict) else ''
    word = day.get('word') if isinstance(day.get('word'), dict) else None
    drill = day.get('drill') if isinstance(day.get('drill'), dict) else {}
    quiz = [{'q': q.get('q', ''), 'opts': q.get('opts', []), 'a': q.get('a', 0), 'why': q.get('why', ''), 't': title(q.get('i'))}
            for q in day.get('quiz') or [] if isinstance(q, dict)]
    heads = [{'c': s.get('cat', ''), 'e': s.get('emoji', ''), 't': s.get('title', '')}
             for s in data if isinstance(s, dict)]
    return {'d': f'{d:%Y.%m.%d}', 'sum': [t for t in day.get('sum') or [] if isinstance(t, str)],
            'word': word and {k: word.get(k, '') for k in ('t', 'd', 'use')},
            'drill': drill.get('q', '') if isinstance(drill.get('q'), str) else '',
            'quiz': quiz, 'heads': heads}


def carry_past(prev_html, d):
    """前回のページから、今日のページに載せる過去の記録を作る。(past, メッセージ) を返す。"""
    if prev_html is None:
        return [], '注意: --prev がないため、過去の記録（言葉帳・ふりかえりクイズ・過去のまとめ）は空になります'
    past = [p for p in extract_past(prev_html) if isinstance(p, dict) and isinstance(p.get('d'), str)]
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
            p['heads'], p['quiz'] = [], []
    return past, f'過去の記録: {len(past)} 日分（最新 {past[0]["d"] if past else "なし"}）'


def past_words(html):
    """言葉帳にすでにある言葉（ページの今日の言葉＋過去の記録）。新しい順に (日付, 言葉) を返す。"""
    out = []
    day, pd = extract_day(html), page_date(html)
    if isinstance(day, dict) and isinstance(day.get('word'), dict) and pd:
        out.append((f'{pd:%Y.%m.%d}', day['word'].get('t', '')))
    for p in extract_past(html):
        if isinstance(p, dict) and isinstance(p.get('word'), dict):
            out.append((str(p.get('d', '')), p['word'].get('t', '')))
    return [(d, t) for d, t in out if isinstance(t, str) and t]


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


def validate(data, favs=()):
    """(errors, warnings) を返す。"""
    errs, warns = [], []
    if not isinstance(data, list):
        return ['記事データが配列（[...]）になっていません'], []
    n_main = sum(1 for s in data if not (isinstance(s, dict) and s.get('cat') == FAVCAT))
    n_fav = len(data) - n_main
    if n_main != TOTAL:
        errs.append(f'お気に入り以外の記事数が {n_main} 本です（{TOTAL} 本必要）')
    if n_fav > FAV_MAX:
        errs.append(f'お気に入り記事が {n_fav} 本です（最大 {FAV_MAX} 本）')
    if n_fav and not favs:
        errs.append('お気に入り記事がありますが、--favs でワードが渡されていません')

    last_cat, order_ok = -1, True
    for i, s in enumerate(data):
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
                errs.append(f'{p} ここで分野の並び順が崩れています（お気に入り→国際→政治→経済→テック→社会→スポーツ）')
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

        for k in ('title', 'lead', 'talk'):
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

        # talk / life / ask / upd: 字数。life・ask・upd は該当しなければ ""
        for k, mx in (('talk', TALK_MAX), ('life', LIFE_MAX), ('ask', ASK_MAX), ('upd', UPD_MAX)):
            v = s[k]
            if not isinstance(v, str):
                errs.append(f'{p} {k} は文字列にしてください（該当なしは ""）')
            elif len(v) > mx:
                errs.append(f'{p} {k} が {len(v)} 字です（最大 {mx} 字）')
        if is_str(s['ask']) and not s['ask'].rstrip().endswith(('？', '?')):
            warns.append(f'{p} ask が問いかけ（？）で終わっていません')
        if is_str(s['talk']) and s['talk'].rstrip().endswith(('？', '?')):
            warns.append(f'{p} talk が問いかけで終わっています。問いかけは ask に書いてください')

        # qa: 聞き手から出そうな質問と答え。記事で答えられなければ null
        qa = s['qa']
        if qa is not None:
            if not (isinstance(qa, dict) and sorted(qa) == ['a', 'q'] and is_str(qa['q']) and is_str(qa['a'])):
                errs.append(f'{p} qa は {{q, a}} か null にしてください')
            else:
                if len(qa['q']) > QA_Q_MAX:
                    errs.append(f'{p} qa.q が {len(qa["q"])} 字です（最大 {QA_Q_MAX} 字）')
                if len(qa['a']) > QA_A_MAX:
                    errs.append(f'{p} qa.a が {len(qa["a"])} 字です（最大 {QA_A_MAX} 字）')
                if not qa['q'].rstrip().endswith(('？', '?')):
                    warns.append(f'{p} qa.q が問いかけ（？）で終わっていません')

        # body: 2段落・各120〜180字
        if not (isinstance(s['body'], list) and len(s['body']) == 2 and all(is_str(b) for b in s['body'])):
            errs.append(f'{p} body は文字列2要素にしてください')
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
                elif not 0 <= r < len(data):
                    errs.append(f'{p} rel の {r} は存在しない記事です（0〜{len(data) - 1}）')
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

        # 日本語以外の文字の混入（参照元タイトルは原題のままでよいので対象外）
        # think: 思考力を高める問い。{t, q, hint, view} か null
        th = s['think']
        if th is not None:
            if not (isinstance(th, dict) and sorted(th) == ['hint', 'q', 't', 'view']
                    and all(is_str(th[k]) for k in ('t', 'q', 'hint', 'view'))):
                errs.append(f'{p} think は {{t, q, hint, view}}（すべて空でない文字列）か null にしてください')
            else:
                if th['t'] not in THINK_TYPES:
                    errs.append(f'{p} think.t は {"・".join(THINK_TYPES)} のどれかにしてください: {th["t"]!r}')
                for k, mx in (('q', THINK_Q_MAX), ('hint', THINK_HINT_MAX), ('view', THINK_VIEW_MAX)):
                    if len(th[k]) > mx:
                        errs.append(f'{p} think.{k} が {len(th[k])} 字です（最大 {mx} 字）')
                if not th['q'].rstrip().endswith(('？', '?')):
                    warns.append(f'{p} think.q が問いかけ（？）で終わっていません')

        texts = [s['title'], s['lead'], s['talk'], s['ask'], s['life'], s['upd']] + list(s['body']) + list(s['dig'])
        if isinstance(th, dict):
            texts += [th.get(k, '') for k in ('q', 'hint', 'view') if isinstance(th.get(k), str)]
        if isinstance(qa, dict):
            texts += [qa.get('q', ''), qa.get('a', '')]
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
        if not lo <= counts[c] <= hi:
            warns.append(f'{c} が {counts[c]} 本です（目安 {lo}〜{hi} 本）')
    thinks = [s['think'] for s in data if isinstance(s, dict) and isinstance(s.get('think'), dict)]
    if data and len(thinks) < THINK_SHARE * len(data):
        warns.append(f'think が {len(thinks)} / {len(data)} 本です。半分以上の記事に考える問いを付けてください')
    types = {t.get('t') for t in thinks}
    if len(thinks) >= 6 and len(types) < 4:
        warns.append(f'think の型が {len(types)} 種類しかありません。いろいろな型を使ってください')
    n_life = sum(1 for s in data if isinstance(s, dict) and is_str(s.get('life')))
    if data and n_life > LIFE_SHARE * len(data):
        warns.append(f'life が {n_life} / {len(data)} 本に書かれています。くらしに具体的につながる記事だけに絞ってください')
    for w in favs:
        n = sum(1 for s in data if isinstance(s, dict) and s.get('cat') == FAVCAT
                and isinstance(s.get('kw'), list) and s['kw'][:1] == [w])
        if n > FAV_PER_WORD:
            warns.append(f'お気に入り「{w}」の記事が {n} 本です（目安 {FAV_PER_WORD} 本まで）')
    return errs, warns


def validate_day(day, data, today=None):
    """特集データ（今日を3行で・まずはこの3本・ほっとひと息・予定・クイズなど）を検証する。(errors, warnings) を返す。"""
    errs, warns = [], []
    if not isinstance(day, dict):
        return ['特集データがオブジェクト（{...}）になっていません'], []
    missing = [k for k in DAY_KEYS if k not in day]
    extra = [k for k in day if k not in DAY_KEYS]
    if missing:
        return [f'特集データの項目が足りません: {", ".join(missing)}'], []
    if extra:
        errs.append(f'特集データに余分な項目があります: {", ".join(extra)}')
    data = data if isinstance(data, list) else []
    n = len(data)
    is_idx = lambda i: isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n
    is_main = lambda i: is_idx(i) and isinstance(data[i], dict) and data[i].get('cat') != FAVCAT

    sm = day['sum']
    if not (isinstance(sm, list) and len(sm) == SUM_N and all(is_str(t) for t in sm)):
        errs.append(f'sum（今日を3行で）は文字列 {SUM_N} 要素にしてください')
    else:
        for j, t in enumerate(sm):
            if len(t) > SUM_MAX:
                errs.append(f'sum[{j}] が {len(t)} 字です（最大 {SUM_MAX} 字）')
        foreign = sorted({ch for t in sm for ch in FOREIGN_RE.findall(t)})
        if foreign:
            errs.append(f'sum に日本語以外の文字が混ざっています: {"".join(foreign)}')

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

    cal = day['cal']
    if not (isinstance(cal, list) and len(cal) <= CAL_N):
        errs.append(f'cal（これからの予定）は最大 {CAL_N} 件の配列にしてください（なければ []）')
    else:
        last = ''
        for j, c in enumerate(cal):
            p = f'cal[{j}]'
            if not (isinstance(c, dict) and sorted(c) == ['d', 'i', 't'] and is_str(c['t']) and isinstance(c['d'], str)):
                errs.append(f'{p} は {{d, t, i}} の形にしてください')
                continue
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

    dr = day['drill']
    if dr is not None:
        if not (isinstance(dr, dict) and sorted(dr) == ['q', 'rel', 'steps', 'view']):
            errs.append('drill（ニュースをつなげて考える）は {q, rel, steps, view} か null にしてください')
        else:
            for k, mx in (('q', DRILL_Q_MAX), ('view', DRILL_VIEW_MAX)):
                if not is_str(dr[k]):
                    errs.append(f'drill.{k} は空でない文字列にしてください')
                elif len(dr[k]) > mx:
                    errs.append(f'drill.{k} が {len(dr[k])} 字です（最大 {mx} 字）')
            rel = dr['rel']
            if not (isinstance(rel, list) and 2 <= len(rel) <= 4 and all(is_idx(i) for i in rel)):
                errs.append(f'drill.rel はつなげる記事のインデックス2〜4個にしてください（0〜{n - 1}）')
            elif len(set(rel)) != len(rel):
                errs.append('drill.rel に重複があります')
            st = dr['steps']
            if not (isinstance(st, list) and 2 <= len(st) <= 3 and all(is_str(t) for t in st)):
                errs.append('drill.steps は考える手順2〜3個（文字列）にしてください')
            else:
                for j, t in enumerate(st):
                    if len(t) > DRILL_STEP_MAX:
                        errs.append(f'drill.steps[{j}] が {len(t)} 字です（最大 {DRILL_STEP_MAX} 字）')
    else:
        warns.append('drill がありません（ページの「ニュースをつなげて考える」が出ません）')

    wd = day['word']
    if wd is not None:
        if not (isinstance(wd, dict) and sorted(wd) == ['d', 't', 'use'] and all(is_str(wd[k]) for k in ('t', 'd', 'use'))):
            errs.append('word（今日の言葉）は {t, d, use}（すべて空でない文字列）か null にしてください')
        else:
            for k, mx in (('t', WORD_T_MAX), ('d', WORD_D_MAX), ('use', WORD_USE_MAX)):
                if len(wd[k]) > mx:
                    errs.append(f'word.{k} が {len(wd[k])} 字です（最大 {mx} 字）')
            alltext = json.dumps(data, ensure_ascii=False)
            if wd['t'] not in alltext:
                warns.append(f'word の「{wd["t"]}」が今日の記事に出てきません。記事に出た言葉を選んでください')

    qz = day['quiz']
    if not (isinstance(qz, list) and len(qz) == QUIZ_N):
        errs.append(f'quiz は {QUIZ_N} 問の配列にしてください')
        return errs, warns
    qkeys = ['q', 'opts', 'a', 'i', 'why']
    answers = []
    for j, q in enumerate(qz):
        p = f'quiz[{j}]'
        if not isinstance(q, dict) or sorted(q) != sorted(qkeys):
            errs.append(f'{p} は {{{", ".join(qkeys)}}} の形にしてください')
            continue
        if not is_str(q['q']) or not is_str(q['why']):
            errs.append(f'{p} q と why は空でない文字列にしてください')
        opts = q['opts']
        if not (isinstance(opts, list) and len(opts) == QUIZ_OPTS and all(is_str(o) for o in opts)):
            errs.append(f'{p} opts は文字列 {QUIZ_OPTS} 要素にしてください')
        elif len(set(opts)) != len(opts):
            errs.append(f'{p} opts に同じ選択肢があります')
        a = q['a']
        if not (isinstance(a, int) and not isinstance(a, bool) and 0 <= a < QUIZ_OPTS):
            errs.append(f'{p} a は正解の選択肢の番号（0〜{QUIZ_OPTS - 1}）にしてください')
        else:
            answers.append(a)
        if not is_idx(q['i']):
            errs.append(f'{p} i は答えが書いてある記事のインデックスにしてください（0〜{n - 1}）')
        texts = [q['q'], q['why']] + (opts if isinstance(opts, list) else [])
        foreign = sorted({ch for t in texts if isinstance(t, str) for ch in FOREIGN_RE.findall(t)})
        if foreign:
            errs.append(f'{p} 日本語以外の文字が混ざっています: {"".join(foreign)}')
    if len(answers) == QUIZ_N and len(set(answers)) == 1:
        warns.append('クイズの正解がすべて同じ位置です。位置をばらしてください')
    qi = [q['i'] for q in qz if isinstance(q, dict) and 'i' in q]
    if len(set(map(str, qi))) < len(qi):
        warns.append('クイズの元記事が重複しています。別々の記事から出すと楽しめます')
    return errs, warns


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
    ap = argparse.ArgumentParser(description='「今日の20本」の検証・差し替えツール')
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('date', help='JST の今日の日付を表示')
    p = sp.add_parser('extract', help='既存 HTML から記事データを取り出す')
    p.add_argument('--html', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--day-out', help='特集データ（const DAY）の書き出し先。古いページにはない')
    p = sp.add_parser('history', help='既存 HTML から前回と過去の見出しを表示する')
    p.add_argument('--html', required=True)
    p.add_argument('--days', type=int, default=7, help='表示する日数（前回分を含む）')
    p = sp.add_parser('check', help='記事データを検証する')
    p.add_argument('--data', required=True)
    p.add_argument('--day', required=True, help='今日の特集データ（JSON）')
    p.add_argument('--favs', help='今朝調べたお気に入りワード（JSON 配列）。省略時は []')
    p.add_argument('--prev', help='公開中のページ（前回分）。今日の言葉が過去と重なっていないかを確かめる')
    p.add_argument('--date', help='YYYY.MM.DD（省略時は JST の今日）')
    p = sp.add_parser('build', help='検証して HTML を差し替える')
    p.add_argument('--html', required=True, help='デザインの正本（template/briefing.html）')
    p.add_argument('--prev', help='公開中のページ（前回分）。過去の記録を引き継ぐ')
    p.add_argument('--data', required=True, help='今日の記事データ（JSON）')
    p.add_argument('--day', required=True, help='今日の特集データ（JSON）')
    p.add_argument('--favs', help='今朝調べたお気に入りワード（JSON 配列）。省略時は []')
    p.add_argument('--out', required=True, help='公開用 HTML の出力先')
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
            for h in p['heads']:
                print(f'- [{h.get("c", "")}] {h.get("t", "")}')
            print()
            shown += 1
        if not shown:
            print('見出しの記録がありません')
        used = past_words(html)
        if used:
            print('## これまでの「今日の言葉」（同じ言葉は選ばない。分野が偏っていたら別の分野から選ぶ）')
            print('・'.join(t for _, t in used))
        return

    data = load_json(a.data)
    favs = load_json(a.favs) if a.favs else []
    errs = validate_favs(favs)
    if errs:
        report(errs, [])
        sys.exit(1)
    day = load_json(a.day)
    errs, warns = validate(data, favs)
    d = parse_date(a.date)
    e2, w2 = validate_day(day, data, d)
    errs, warns = errs + e2, warns + w2
    prev = None
    if a.prev:
        with open(a.prev, encoding='utf-8') as f:
            prev = f.read()
        wt = day['word'].get('t') if isinstance(day, dict) and isinstance(day.get('word'), dict) else None
        for pd_, t in past_words(prev):
            if wt == t and pd_ < f'{d:%Y.%m.%d}':
                warns.append(f'word の「{wt}」は {pd_} の「今日の言葉」と同じです。言葉帳にない言葉を選んでください')
                break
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
        print(f'{label(d)} 版を {a.out} に書き出しました')


if __name__ == '__main__':
    main()
