---
name: aws-architecture-svg
description: >-
  AWS 公式アイコン（Architecture Icons）を使ったアーキテクチャ図を、座標指定の SVG として Python で生成・検証する。
  1 つの構成図を描き、論点ごとに強調範囲と要点を重ねた派生図を作る使い方、通信経路の図、互換表に更新の矢印を重ねる図、タイムラインに向く。
  アイコンは <image> ではなくベクター図形として埋め込むため、出力の <svg> を HTML に埋め込めるほか、PowerPoint で図形に変換してもアイコンが消えない。
  アイコン名も配色・フォントもコードに書かない。アイコンは XDG キャッシュに取得した Asset Package から正式名で引き（短縮名は TOML）、色・フォント・枠の種類はテーマ TOML で切り替え・上書きできる。
  作法（リソースはアイコン＋太字の名称・長方形は囲みだけ・同じものは揃え余白を空ける・矢印は 1 本・接続と通信を分ける・一対多か多対一・ポートは「TCP 443」・色＝実行主体・破線＝一部のみ・強調は 1 本の線）を references/style-guide_ja.md に持つ。
  トリガー例: 「アーキテクチャ図を描いて」「構成図を SVG で」「AWS アイコンで図を作って」「この図の一部を強調した版を作って」「architecture diagram」「構成図を資料に埋め込みたい」。
license: MIT No Attribution
metadata:
  author: aws-jp-fsi-sa
  version: "1.1"
---

# aws-architecture-svg

アーキテクチャ図を、部品関数と座標から 1 つの SVG 文字列として Python で組み立てるスキル。
draw.io などの作図ツールは使わない。出力は HTML に埋め込めるほか、アイコンをベクター図形として
埋め込むため PowerPoint の「図形に変換」でもアイコンが消えない。

## 前提条件

- **Python 3.11 以上**（標準ライブラリのみ）。`uv` で実行する。3.11 はセキュリティ修正を受けられる
  最低の版。下限は毎年 10 月に <https://devguide.python.org/versions/> で見直す。
- **AWS Architecture Icons の Asset Package**（同梱しない）。最初に 1 回
  `uv run --project scripts scripts/icons.py fetch` を実行する。`assets/asset-package.toml` で
  固定した版を <https://aws.amazon.com/architecture/icons/> からダウンロードし、SHA-256 を確かめて
  SVG アイコンをキャッシュに展開する（置き場所は下の「ファイルの置き場所」）。インターネットに
  出られない環境では、その zip を別の端末で取得して `icons.py fetch --from <zip>` を実行する。
- 画像での確認は任意。`png` エクストラ（`uv run --extra png ...`）を使う。図を独立した 2 つの
  SVG エンジン、cairosvg と librsvg（pyvips。`pyvips-binary` の wheel に libvips と librsvg が
  同梱）で描き、両者を比べる。cairosvg にはネイティブの Cairo ライブラリが要る（macOS は
  `brew install cairo`、多くの Linux は標準で入る）。片方だけ使えるときは比較なしで PNG を作り、
  どちらも無ければ検査のみ行う。どちらも Python のプロセス内で動き、ブラウザなど別のプログラムは
  起動しない。

アイコンは取得したパッケージから正式名で引くので、新しい版が出ても `assets/asset-package.toml` の
固定を更新するだけでよい。更新したら `icons.py fetch` と `icons.py check` で短縮名がまだ引けることを
確かめる。キャッシュが消えても `icons.py fetch` で同じアイコンが戻る。

### ファイルの置き場所

スキルのフォルダは読み取り専用で、何も書き込まない。それ以外は
[XDG Base Directory Specification](https://specifications.freedesktop.org/basedir-spec/latest/)
に従い、スキル名のフォルダを切る。

| 場所（既定） | 置くもの |
|---|---|
| `$XDG_CONFIG_HOME/fsi-ra/aws-architecture-svg/`（`~/.config/...`） | 任意の `config.toml`（例は `assets/config.example.toml`）、`icon-aliases.toml`（短縮名の追加・上書き）、`themes/*.toml` |
| `$XDG_CACHE_HOME/fsi-ra/aws-architecture-svg/`（`~/.cache/...`） | `icons.py fetch` が置く `asset-package/<版>/`、確認用 PNG の `render/`、`venv/`（下記） |
| カレントディレクトリか指定した場所 | 生成した図（SVG）。スキルのフォルダには置かない |

uv の仮想環境もスキルのフォルダに作らない。下の `uv run --project scripts ...` を実行する前に
`export UV_PROJECT_ENVIRONMENT="${XDG_CACHE_HOME:-$HOME/.cache}/fsi-ra/aws-architecture-svg/venv"`
を設定する。手元にある Asset Package を使うときは、そのフォルダを `AWS_ICON_PACKAGE`（または
`config.toml` の `asset_package`）で指定する。

下のコマンドはこのスキルのフォルダからの相対パスで書いている。別のディレクトリで作業するとき（通常は
そうする）は、両方の箇所をスキルのフォルダの絶対パスで書く。例：`SKILL=<このフォルダの絶対パス>` として
`uv run --project "$SKILL/scripts" --extra png "$SKILL/scripts/render.py" 図.svg`。作業ディレクトリから
相対の `scripts/render.py` を実行すると "No such file or directory" で失敗する。

## Usage

1. **作法を読む**：`references/style-guide_ja.md`。特に「最初の図は構成だけ」「論点ごとの図は重ね描き」。
2. **アイコンを探す**：`uv run --project scripts scripts/icons.py search aurora`。指定は正式名
   （`"Amazon Aurora"`。大文字小文字・先頭の Amazon/AWS は区別しない）、短縮名（`"ec2"`。
   `assets/icon-aliases.toml`）、曖昧なときは `kind:名前` か `名前 @カテゴリ`。
3. **記入例をコピーして描く**：`scripts/example.py`（構成図）・`scripts/example_matrix.py`
   （互換表に更新の矢印を重ねる図）・`scripts/example_timeline.py`（作業の時期と停止枠の
   タイムライン）のいずれかを作業ディレクトリにコピーし、`scripts/` を `sys.path` に加えて
   `import diagram as D` する。
   - 構成図は `base(k, sub)` のような関数にまとめる。`k` は図ごとに変える id の接頭辞、`sub` は
     ノードの役割の行の差し替え。
   - 派生図は `D.svg(タイトル, base("q1", {...}) + D.focus("q1", [多角形], W, H) + ラベル, W, H)`。
4. **検査と画像化（読者へ渡す前の完了条件）**：
   `uv run --project scripts --extra png scripts/render.py 図.svg`
   （HTML 内の図なら `render.py page.html --index 0 2`）。構造と配置を検査してから、
   `<名前>.cairo.png` と `<名前>.librsvg.png` を書き出す。`png` エクストラがあれば図のフォントを
   使って Cairo と Pango でラベルの実寸を測り（広い方を使う）、無ければ結果に
   `[text widths: estimated]` と明記する。`WARN engine-diff` は 2 枚の PNG が食い違う場所を示す
   ので、そこを両方で見る。cairosvg は斜体を無視し、太字を細く描いたり文字位置がずれたりするため、
   太字・斜体の文字だけの差なら多くは Cairo 側の誤り。それ以外の差（要素の欠け、形の違い）は図を
   直す。すべての `NG` を直し、作成者が
   PNG を開いて style-guide_ja.md の「確認」をすべて終えてから図を渡す。人の確認は好みと
   フィードバックのためであり、この検査の代わりにしない。直したら `--tag v2` などで別名にする。
   画像を読めないモデルでは PNG を開こうとしない（呼び出しが失敗してセッションが終わる）。検査結果に
   頼り、画像での確認がまだであることと PNG の場所を報告に書く。
5. お客様の固有名（社名・システム名）は図に入れてよいが、**スキル側（このディレクトリ）には
   書き込まない**。作業ディレクトリに置く。

### 参照図を機械監査付きで再現する場合

公開済みの図を再現するときは、座標から書き始めない。次のファイルをスキル外の作業ディレクトリに置く：

1. 参照契約：URL・取得日、サービスと所属範囲、個数、必須／禁止関係、参照元の既知の制約、維持する
   視覚文法を先に固定する。
2. `assets/audit-manifest.example.toml` をコピーしたTOML監査マニフェスト。重要な要素には
   `meta={"key": "..."}` で安定したキーを付ける。意味のある全`arrow()`／`connect()`には
   `flow=`・`source=`・`target=`・`relation=`を付け、色や座標から意味を推測させない。
   マニフェストは描く**前に**参照契約から書き、監査を通すために書き換えない。監査が NG なら、
   図か契約のどちらかが間違っている。契約が本当に誤っていた場合は、先に契約を直し、そのことを報告に書く。
3. `uv run --project scripts scripts/audit.py 図.svg audit.toml`を実行し、続けて`png`エクストラ付きの
   `render.py`を実行する。両方が合格してから画像を確認する。
4. 必須要素／関係の削除、方向反転、宣言した親枠外への移動など、少なくとも1種類の改変図を作り、
   監査／配置ゲートが拒否することを証明する。正常図だけのテストでは欠落を検出できる証拠にならない。

通常の図でも反復配置には宣言的メタデータを使う。`member_of`は矢印のない文脈要素も包含検査し、
`align="x:名前"`／`"y:名前"`、`distribute="x:名前"`／`"y:名前"`、
`centre_in="親キー"`、`symmetry="x:名前"`／`"y:名前"`は整列・間隔・中央・対称性をNGにできる。
親枠には`meta={"key": "親キー"}`を付ける。反復座標を手書きせず`grid_positions()`と`repeat()`を使う。

## テーマ

色・フォント・枠の種類は `assets/themes/default.toml` から読む。変えるときは
`~/.config/fsi-ra/aws-architecture-svg/themes/<名前>.toml` にコピーし、変える項目だけ残して、
`D.use_theme("<名前>")` か `config.toml` の `theme = "<名前>"` で選ぶ。既定は本文に AWS の
ブランド色を使わない（カテゴリの色はアイコン集に従う）。

## 主な関数（`scripts/diagram.py`）

| 関数 | 用途 |
|---|---|
| `icon(spec, x, y, s, boundary, meta)` | 公式アイコン。`boundary="VPC"`で意図した境界上配置を宣言し、`meta`でキーと配置制約を付ける |
| `group(kind, x, y, w, h, label, ..., meta)` | テーマから選ぶ枠。包含の基準にする枠は`meta={"key": "..."}`で一意化する |
| `node(cx, cy, icon, name, role, ..., boundary, meta)` | **1リソース＝アイコン＋名称**。名称は太字、`role`は通常体。`boundary`と`meta`はアイコンへ渡る |
| `card(...)` / `instance_box(...)` | 左上にアイコンを置いた長方形。中に別のリソースを入れて囲むとき（EBS を持つ EC2 など）だけに使う |
| `span_box(x, y, w, h, icon, title, sub, ...)` | 子の枠／AZ列を横断する1つの論理的なマネージドサービス。既定は透明で、子の見出しより下に置く（例：2つのAZにまたがる1つのALB） |
| `markers(k, colors)` / `arrow(..., flow, source, target, relation, meta)` | 矢印の先端と折れ線。意味フィールドを`data-*`へ出して`audit.py`で検査する。斜め線は明示が必要 |
| `edge(...)` / `route(...)` / `connect(...)` | アイコンの辺を選び直角経路で接続する。`connect()`も同じ意味フィールドを受け、出発／進入方向の不一致を拒否する |
| `grid_positions(...)` / `repeat(builder, positions)` | 行優先の一定グリッドと反復部品の描画。反復座標の手書きを避ける |
| `arc(...)` / `step(...)` / `pill(...)` | 状態を飛ばす弧／丸数字の手順番号／線の上の角丸ラベル |
| `cell(x, y, w, h, fill, stroke)` / `dot(cx, cy, color)` | 表の図のマスと状態の点。配置検査が中身・矢印の行き先として数えるよう印を付ける |
| `fit_group(kind, label, body, pad=None, header=26, min_w=0, min_h=0)` / `content_box(body)` | 子要素からテーマの `padding` で枠の大きさを決める。`(svg, box)` を返すので親枠も順に合わせられる |
| `svg(title, body, w, h, max_padding=None, max_gap=None, show_title=False)` | `title` はアクセシビリティ用の名前。図の上端に描くのは `show_title=True` のときだけ（図の中にタイトルを入れてほしいと言われたとき。それ以外は文書側で図の下にキャプションを書く）。`data-max-padding`（テーマ `[layout] max_padding`、既定 40px）と `data-max-gap`（`max_gap`、既定 80px）を書き出し、`excess-padding`／`excess-margin`／`excess-gap` が使う |
| `state()` / `group("workflow")` / `group("lane")` | ワークフロー枠の中の Step Functions ステート、流れの段階を表す網掛けレーン |
| `caption()` / `span_frame()` / `step_key()` | 線の横の動詞、AZ の枠を横切るスコープ（namespace、Auto Scaling グループ）、文字に合わせて寸法を決める「処理の流れ」（`title=None` で、手順が日本語なら「処理の流れ」、英語なら「How it works」） |
| `tier()` / `terminal()` / `decision()` / `stack()` / `frame_stack()` | アプリケーションの層、フローチャートの開始・終了と判断、並列のコピー、重ねたスコープ |
| `meta={"cross-ok": "1"}` / `{"jog-ok": "1"}` / `{"pad-ok": "top"}` / `{"gap-ok": "1"}` | 意図した交差・段差・隣枠の行揃えによる空き・枠内の格子揃えの間隔を宣言する。宣言のないものは `NG` |
| `label_box(...)` / `note_box(...)` / `legend(x, y, w, rows)` | 1 行ラベル／複数行注記／凡例の箱（`title=None` でラベルの言語に合わせ「凡例」か「Legend」。`rows` = `[(種類, 色, ラベル)]`、種類は `arrow`/`dash`/`box`） |
| `focus(k, shapes, W, H, opacity=0.6)` | 強調範囲以外を薄め、1 本の線で囲む（くり抜いた 1 枚の図形。`<mask>` を使わない） |
| `timeline(title, columns, panels, rows, ...)` | 横＝時期、縦＝作業の種類のタイムライン。方式ごとにパネルを並べ、`<svg>` 全体を返す。タイトルは `show_title=True` のときだけ描き、凡例・破線・境界の語はラベルの言語に合わせる |
| `svg(title, body, W, H)` / `translate(dx, dy, body)` | 図全体／部品群の平行移動 |

色は `D.C[...]`、`D.dash()` は破線の属性、`D.text_width()` は描画幅の見積り（東アジア文字は約 1.9 倍）。

### CLI（`scripts/icons.py`）

| コマンド | 用途 |
|---|---|
| `icons.py search <語> [--kind ...]` | 名前・カテゴリに全語を含むアイコン。出力はそのまま `spec` に使える |
| `icons.py list [--kind ...]` | パッケージの全アイコン |
| `icons.py fetch [--from <zip>] [--force]` | 固定した版をダウンロード（または取得済みの zip を使用）し、SHA-256 を確かめて SVG アイコンをキャッシュに展開する |
| `icons.py check` | `icon-aliases.toml` の各短縮名が 1 つに引けるか検査（固定する版を更新したら実行する） |

### 意味監査CLI（`scripts/audit.py`）

`uv run --project scripts scripts/audit.py 図.svg audit.toml`で実行する。マニフェストは
`role.*`・`text.*`・`flow.*`・`relation.*`・`key.*`・`name.*`の厳密な件数と、`source`・`target`・
`flow`・`relation`で照合する必須／禁止関係を検査する。記入例は
`assets/audit-manifest.example.toml`。

- `audit.py 基本図.svg --emit > base.toml`：確認済みの基本図からマニフェストを書き出す（アイコン・枠の
  名前の件数と、意味付きの全矢印）。作業ファイルの横に置き、描き直したら必ず再実行する。描き直しで
  落ちた矢印は必須関係の欠落として NG になる。
- `audit.py 強調図.svg --same-base 基本図.svg`：基本図から作った図で、アイコン・枠・矢印が欠けた・
  増えた・動いた場合に NG。文字は比べないので役割の行は書き換えてよい。
- `[[required_links]]`／`[[forbidden_links]]`（`from`・`to`・`count`・`both_ways`）は、矢印の両端が
  触れているリソースを、読み手に見える名前（リソース名か公式アイコン名）で判定する。参照契約の関係に
  使う。図に書き込んだ`source=`／`target=`を信用しないので、落ちた矢印やつなぎ違いは、図自身の意味
  データが揃って見えても NG になる。
- ページ内の図は`文書.html#N`（N 番目の`<svg>`、0 始まり）で指定する。
- `render.py 文書.html`は本文と図の照合も行う（`doc-colour`・`doc-position`、style guide 参照）。

## Notes

- 同じ HTML に複数の図を載せるときは、図ごとに `k`（id の接頭辞）を変える。`render.py` が id の
  重複を検出し、PowerPoint の「図形に変換」で消える・崩れる要素（`<image>`／`<mask>`／`<filter>`／
  `<foreignObject>`）があれば警告する。このスキルはいずれも使わない。
- サブネットなど塗りのある枠の後に描いた要素が上に来る。外から枠に入る矢印は最後に描く。
- `icons.py` は描画可能なベクター要素が1つもないアイコンSVGを拒否する。正式名を解決できても
  空白のアイコンが図へ黙って入ることはない。
- **生成した SVG にはアイコンの図形が埋め込まれる。このスキルのディレクトリにコミットしない。**
  記入例はこのため出力を実行ディレクトリに書く。
- アイコンの利用条件は AWS Architecture Icons の案内に従う（図への利用は可。アイコン集自体の
  再配布はしない）。
- 部品関数は `<tspan>` 等の SVG 書式を使えるよう文字列をそのまま埋め込む。自分で書いた以外の
  文字列（社外から受け取った文面など）は `esc()` を通してから渡す。

## サードパーティのライセンス

`png` エクストラで入る次のパッケージは、このリポジトリの MIT No Attribution とは別のライセンスで提供されている。利用前にライセンスを確認すること（原文の告知を以下に示す）。

Although this repository is released under the MIT No Attribution license, it depends on third-party packages that are installed or retrieved at install time, build time, or run time. These packages are licensed under their own terms, which you must accept to use them. Some of these licenses may be restricted by your company's open source policy, so please review them before proceeding.

The list below reflects the licenses identified in each package's documentation as of Amazon's most recent review. It is provided for convenience only and may not be complete or current; please check each package's download site for the latest licensing information.

* CairoSVG (https://courtbouillon.org/cairosvg): LGPL-3.0-or-later
* pyvips-binary (https://github.com/kleisauke/pyvips-binary): LGPL-3.0-or-later
