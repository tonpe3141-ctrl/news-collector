# news-collector — 今日のニュース

Google Antigravity の定期タスク「日次ニュースブリーフィング」が使うリポジトリ（Private）です。
国内外のニュース36〜40本と、相場・企業短信・深掘り・社説の論調までを、忙しい大人が短時間で理解できるようにまとめたページ「今日のニュース」を、日経新聞のように1日3回更新し、公開専用リポジトリ（GitHub Pages・PWA 対応）へ配信します。

| 刊 | 定期タスク | 中身 |
|---|---|---|
| 朝刊 | 毎日 7:00 JST | その日のページを作り直す。主要36〜40本・マーケット・深掘り・短信15〜25本・社説の論調くらべ |
| 昼刊 | 平日 11:45 JST | 朝刊のあとのニュース8〜12本を**足す**。東京市場の前場の値・短信0〜10本・昼刊の3行まとめ |
| 夕刊 | 平日 17:00 JST | 昼刊のあとのニュース10〜15本を**足す**。大引けの値・午後の決算などの短信0〜10本・夕刊の3行まとめ |

ページは1つで URL も変わりません。昼刊・夕刊は朝刊の記事を消さずに足すので、朝に読み残した記事も夕方まで読め、既読の印もそのままです。ページの上に「夕刊の新着」「昼刊の新着」が3行まとめつきで出て、「N本を読む」でその刊の記事だけに絞れます。記事と短信には「昼刊」「夕刊」の印が付きます。マーケット欄はいちばん新しい刊の値を見せ、推移のグラフは毎朝（朝刊）の値でつなぎます。今日の朝刊が出ていないときは、昼刊・夕刊の定期タスクが代わりに朝刊を作ります。

一般のニュースに加えて、読者の関心が強い **電力**（電力業界）・**AI**・**家族**（家族と過ごす時間の幸せ）・**ランニング** を独立した分野にして、毎朝2〜4本ずつ載せます。

**日本経済新聞の購読の代わりになること**をめざしています。経済紙として欠かせない次のものを、毎朝そろえます。

| 日経でいうと | このページでは |
|---|---|
| マーケット面（株価・為替・金利・商品） | 「市場」タブ。日経平均・TOPIX・NYダウ・ナスダック・ドル円・長期金利・原油などの値と前日比、相場のひとこと、今日の注目点。値は毎日たまり、指標を押すと推移のグラフ（最大60日）が出る |
| 企業面・投資情報面 | 主要記事のうち「企業」5〜6本・「電力」3〜4本・「AI」3〜4本（3段落で背景と見通しまで）と、「ビジネス短信」15〜25本（決算・人事・提携・新製品など） |
| 1面の解説・分析記事 | 「きょうの深掘り」1本。3〜4節の長い分析に、核心の数字・立場ごとの見方・これからの焦点・参照元 |
| 社説・オピニオン | 「社説・論調くらべ」。同じテーマを各紙がどう論じたかを並べ、論点を整理する |
| 記事の「仕事への意味」 | 記事ごとの「ビジネスの視点」（一覧では「ビジネス」の印） |
| 解説の図・グラフ | 図解。「今日のつながり」の流れ図と、記事・深掘りごとの流れ・比べる表・数字の棒 |
| 経済カレンダー | 「これからの予定」に種類（指標・決算・金融政策など）を付け、市場タブにも指標・決算・政策の予定を並べる |
| 夕刊・電子版の速報 | 昼刊（前場の値と午前のニュース）と夕刊（大引けの値と午後の決算・発表）。朝刊のページに新しい記事を足す |

日経の独自取材（スクープ・調査報道）や記事の全文、企業データベースの代わりにはなりません。参照元のリンクから各社の記事を読めます。

「見やすく・使いやすく・実用的に」「頭に残る」をめざして、ページは下のタブで「読む」「市場」の2つに分かれています。PWA 対応（`manifest.json`・Network-First の `sw.js`）により、スマホのホーム画面に追加してアプリのように全画面で開け、地下鉄などのオフライン環境でも読めます。

- 公開先（GitHub Pages）: https://tonpe3141-ctrl.github.io/daily-briefing/
- 公開専用リポジトリ（Public）: `tonpe3141-ctrl/daily-briefing`
- お気に入りワード管理（Google スプレッドシート）: https://docs.google.com/spreadsheets/d/1O3LhY__CG8DoKP2psnWHzBBWY5Cts5OOAjFJVYEDp44/edit
- 定期タスクの実行手順: [BRIEFING_TASK.md](BRIEFING_TASK.md)

## 中身

| パス | 役割 |
|---|---|
| `BRIEFING_TASK.md` | 定期タスクが毎回読む手順書（ニュースの選び方・記事の型・文章のルール・公開手順） |
| `scripts/publish.py` | 準備（前回ページの同期・Google スプレッドシートからお気に入りワード取得・履歴/刊チェック）と公開（GitHub Pages 用リポジトリへの push） |
| `scripts/briefing.py` | 記事データ・特集データ（マーケット・深掘り・短信・論調くらべを含む）の検証と、HTML の7か所の差し替え。前回のページから過去の記録（相場の値を含む）を引き継ぐ |
| `template/briefing.html` | ページのデザインの正本。定期タスクは毎朝これを土台に組み立てる |
| `template/pwa/` | PWA 用ファイル（`manifest.json`・`sw.js`・アイコン各種） |

## お気に入りワード

ページ上部の「★ お気に入りワード」欄の「シートで編集」から Google スプレッドシートを開き、`お気に入り` シートの `A2〜A11` に追いかけたい単語（例: 東京ガス）を最大10個登録できます。
毎朝の定期タスクが `scripts/publish.py prepare` でスプレッドシートを読み込み、関連ニュースを探して「★ お気に入り」欄に1ワードあたり最大2本載せます。
主要記事の中に関係する記事があれば、その記事にも ★ 印が付きます。登録・削除は次の朝の更新から反映されます。

## スクリプトの使い方

Python 3.9 以上、追加のライブラリは不要です。

```bash
# 準備（前回ページ取得・お気に入りワード取得・履歴/刊チェック）
python3 scripts/publish.py prepare --edition 朝刊

# 検証・ビルド（朝刊）
python3 scripts/briefing.py build --html template/briefing.html --prev work/current.html --data work/articles.json --day work/day.json --favs work/favorites.json --out work/briefing.html

# 公開（GitHub Pages へ push）
python3 scripts/publish.py deploy --html work/briefing.html --edition 朝刊 --summary "1文要約"

# 昼刊・夕刊（--edition 夕刊 も同じ）
python3 scripts/publish.py prepare --edition 昼刊
python3 scripts/briefing.py build --edition 昼刊 --html template/briefing.html --prev work/current.html --data work/articles.json --day work/day.json --favs work/favorites.json --out work/briefing.html
python3 scripts/publish.py deploy --html work/briefing.html --edition 昼刊 --summary "昼刊: 1文要約"
```

昼刊・夕刊の `--data` はその刊で足す記事だけ（8〜12本・10〜15本。`ED_TOTAL`）、`--day` は `{sum, mkt, brief, cal}` だけです。スクリプトが今日のページの記事のあとに足し、刊の記録を `DAY.eds`（`[{e, at, from, sum, mkt}]`。`from` はその刊の最初の記事の番号）に、足した短信には `e`（刊の名前）を付けます。同じ刊をもう一度作ると、その刊（とそれより後の刊）の分を入れ替えます。

`work/` は作業用で、git には入りません。

`build --prev` は、公開中のページ（前回分）の3行まとめ・見出し・深掘りの題・短信の見出し・相場の値を「過去の記録」（`const PAST`）の先頭に足して、今日のページに引き継ぎます。60日分を残し（相場の値も60日分。これが推移のグラフになる）、見出し・短信は直近14日分だけ残します（`PAST_DAYS`・`PAST_DETAIL_DAYS`）。見出しは、定期タスクが続報を探すのに使います。古い号に入っていたクイズや言葉は、引き継ぐときに落とします。

## 手順を変えたいとき

ニュースの本数・分野の内訳・文章のルールなどは `BRIEFING_TASK.md` を編集して main に push すれば、次回の実行から反映されます。
本数や字数の機械チェックを変えるときは、`scripts/briefing.py` の先頭にある定数（`TOTAL`、`TITLE_MAX`、`BODY_MIN`、`BODY_MAX`、`UPD_MAX`、`CAL_N`、`MKT_ROWS`、`BRIEF_N`、`DEEP_SECS`、`ZU_SHARE`、`ZU_FLOW_N` など）もあわせて直してください。図解の種類を増やすときは、`ZU_KINDS` と `validate_zu`、`template/briefing.html` の `zuHTML` を一緒に直してください。分野を増やすときは、`scripts/briefing.py` の `CATS`・`CAT_RANGE`（短信の企業寄りの分野なら `BRIEF_CORP` も）と、`template/briefing.html` の `ORDER`・`CC`・分野の色 `--c-*`（明るい・暗い画面の3か所）を一緒に直してください。

デザインを変えたいときは `template/briefing.html` を編集して main に push します。読みやすさのために、次の決まりを守ってください。

- 書体は端末の日本語ゴシック（ヒラギノ・Noto Sans JP・游ゴシック）1つだけ。Web フォントは読み込まない
- 文字の大きさは 12・13・14・15・17・19・24・28px の8段階だけ（記事の本文は17px）。12px より小さくしない
- 文字の色は `--ink`・`--ink-2`・`--ink-3` の3段階。`--ink-3` がいちばん薄く、これでも背景との差（コントラスト）4.5:1 以上
- 日本語の見出しやラベルに字間（letter-spacing）を広げない。英語のラベル（MIN、PREV など）は使わない
- 囲みの形は角丸の面（`--surface-2` など）1種類。区切りは細い線、見出しの下だけ太い線

次の朝の実行から公開中のページに反映されます。書き換えの目印（`const S = [`〜`\n];`、`const DAY = {`〜`\n};`、`const FAV = [...]`、`const PAST = [`〜`\n];`、日付2か所、`const KEY`）は消さないでください。

既読と設定は、閲覧した端末のブラウザ（localStorage）に保存されます。日ごとのキーは `brief-YYYYMMDD-read`（既読）・`-deep`（深掘りを読んだ）、日をまたぐものは `brief-scale`・`brief-theme`・`brief-compact` です。
