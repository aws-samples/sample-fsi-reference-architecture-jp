# 優先順位付けルーブリック（FMEA準拠）

障害モードの優先順位付けにはFMEA（Failure Mode and Effects Analysis）の手法を用いる。

Risk Priority Number（RPN）= **Severity × Occurrence × Detection**

---

## Severity（影響度）

ユーザーストーリーと業務への影響度。

| スコア | レベル | 定義 | 例 |
|---|---|---|---|
| 5 | Catastrophic | 全面障害、データ喪失、重大な法令違反、ブランド毀損 | 全顧客のデータ喪失、決済不能、個人情報漏洩 |
| 4 | Critical | コア機能停止、復旧数時間〜、顧客離反リスク大 | 購入フロー停止、ログイン不可、SLA違反 |
| 3 | Major | 重要機能の一部停止、一部顧客影響、ワークアラウンド必要 | 特定地域で使えない、一部決済手段不可 |
| 2 | Moderate | 周辺機能の停止、影響は限定的、UX劣化 | レコメンド非表示、画像表示遅延、検索精度低下 |
| 1 | Minor | 気付かれない、または運用で吸収できる | ログ欠損、ダッシュボード一時不可 |

### 判定の指針
- RTO/RPOの目標値と照らし合わせる
- 金銭的損失見積もり（ダウンタイム1時間あたりの機会損失）
- 法令・コンプライアンス影響
- 顧客が課金されているサービスか、無料機能か

---

## Occurrence（発生可能性）

1年間にこの障害モードが発生する可能性。

| スコア | レベル | 定義 | 目安 |
|---|---|---|---|
| 5 | Very High | 週に1回以上発生する、または継続的に発生 | > 50回/年 |
| 4 | High | 月に数回発生する、既知の問題 | 12〜50回/年 |
| 3 | Moderate | 四半期に数回、似た障害が他システムで起きている | 3〜12回/年 |
| 2 | Low | 年に1回以下だが、過去に1度は起きた | 1〜3回/年 |
| 1 | Very Low | 理論上起こりうるが、まだ発生していない | < 1回/年 |

### 判定の指針
- 過去のインシデントレポート
- 業界内の類似事例（他社のポストモーテム公開情報）
- AWS Health Dashboard / Service Health Dashboard の履歴
- 依存サービスのSLA（99.9% → 月に約44分のダウンタイム許容）
- カオステストで実証されたか

---

## Detection（検知可能性）

障害発生時、どれだけ早く検知できるか。**値が大きいほど検知しにくい**。

| スコア | レベル | 定義 | 例 |
|---|---|---|---|
| 5 | Very Low | 検知手段なし、顧客クレームで気付く | Gray failure、サイレントデータ破損 |
| 4 | Low | 手動で調査しないと分からない | ログを集計すれば分かる、週次レビューで気付く |
| 3 | Moderate | 汎用的なモニタリングで気付く（数分〜数十分遅延） | CloudWatchメトリクスアラーム、X-Ray |
| 2 | High | 専用アラート、数秒〜数分で通知 | 重要SLI監視、SNS→PagerDuty即時通知 |
| 1 | Very High | 即時自動検知、自動復旧もある | ELBヘルスチェック自動排除、Lambda自動リトライ |

### 判定の指針
- 監視アラートの粒度と通知遅延
- SLI/SLOの定義とダッシュボードの整備度
- 合成モニタリング（Synthetics）の有無
- エラーバジェット運用の有無
- カスタマーサポート経由の通報ラグ

---

## RPN（Risk Priority Number）

**RPN = Severity × Occurrence × Detection**

最大 5 × 5 × 5 = 125、最小 1 × 1 × 1 = 1

### 推奨しきい値

| RPN | レベル | 推奨アクション |
|---|---|---|
| 60 以上 | **High** | 即時対応（2週間以内）、経営層にエスカレーション |
| 30〜59 | **Medium** | 次期スプリント/四半期で対応 |
| 15〜29 | **Low** | バックログに登録、余力で対応 |
| 14 以下 | **Minimal** | 記録のみ、定期レビューで再評価 |

しきい値は組織のリスク許容度に応じて調整可能。スタートアップ/POCならしきい値を緩く、金融/医療なら厳しく。

### しきい値のチューニング指針

組織ごとに補正する例：
- **リスク耐性が低い業界（金融、医療、公共）**: High = 45以上、Medium = 20〜44
- **リスク耐性が高い（スタートアップ、内部ツール）**: High = 80以上、Medium = 40〜79

---

## Severity補正ルール（人命・法令関係）

以下のいずれかに該当する障害は、RPNに関わらず **自動的に High** として扱う：

- 人命・身体に影響するシステム障害
- 個人情報漏洩・改ざんのリスク
- 金融犯罪、マネーロンダリング関連
- 法令・規制違反（GDPR、PCI DSS、HIPAA、個人情報保護法等）
- 契約SLA違反による違約金発生

---

## 判定例

### 例1: RDS Single-AZ 構成（ECサイト本番）

| 項目 | スコア | 理由 |
|---|---|---|
| Severity | 5 | 決済・注文フローが停止、売上直撃 |
| Occurrence | 2 | 年に1〜2回、AZ障害でRDSが停止する実績あり |
| Detection | 1 | CloudWatchで即検知可能 |
| **RPN** | **10** | Low |

→ 影響度は極大だが、検知と復旧が早ければRPNは中程度。Multi-AZ化（RPN 10 → 2程度）を検討。

ただしSeverityが5なので、**Severity補正ルール**で自動的にHighとして扱う選択肢もある。

### 例2: Lambda関数の環境変数にSecret直書き

| 項目 | スコア | 理由 |
|---|---|---|
| Severity | 4 | 漏洩時の影響大、法令違反リスク |
| Occurrence | 3 | コードリポジトリ経由や権限設定ミスで漏洩する事例が散見 |
| Detection | 4 | 漏洩しても即座には気付かない |
| **RPN** | **48** | Medium |

→ Secrets Manager / Parameter Store に移行 + IAM Role経由で参照。

### 例3: キャッシュ（ElastiCache Redis）が落ちた場合

| 項目 | スコア | 理由 |
|---|---|---|
| Severity | 3 | DBに直撃して過負荷 → 全体劣化だが即停止ではない |
| Occurrence | 2 | AWS側の障害、クライアントバグなどで年1回程度 |
| Detection | 2 | CacheHitRate、Redisメトリクス監視で即検知 |
| **RPN** | **12** | Low |

→ グレースフルデグラデーション（キャッシュなしでも動く）+ 再暖機戦略を検討。

---

## 複数障害モードの相互作用

複数の障害モードが**同時/連鎖発生**する可能性がある場合は、**より高いRPNで評価**する。

例: 「ピークトラフィック（過負荷）」と「AZ障害（SPOF）」が重なると、片方だけより遥かに深刻。
この場合、**組合せ障害モード**として別途RPN評価する：

| 項目 | 単独（AZ障害） | 単独（過負荷） | 組合せ |
|---|---|---|---|
| Severity | 4 | 3 | 5（最悪シナリオ） |
| Occurrence | 2 | 3 | 1（同時発生は稀） |
| Detection | 1 | 2 | 2 |
| **RPN** | 8 | 18 | **10** |

組合せは発生頻度が下がるが、影響度は跳ね上がる。

---

## 表記統一

レポート内での優先度表記：

- 🔴 **High** (RPN ≥ 60、または `escalate` により引き上げたもの)
- 🟡 **Medium** (RPN 30〜59)
- 🟢 **Low** (RPN 15〜29)
- ⚪ **Minimal** (RPN ≤ 14)

または絵文字を使わない場合: `[HIGH]` `[MED]` `[LOW]` `[MIN]`

---

## 高 RPN 障害モードの JSON 出力

障害モードの一覧を JSON にして、演習シナリオ（GameDay、カオスエンジニアリング）
の検討材料として渡せるようにする。**RPN の計算と帯の判定は
`scripts/export_failure_modes.py` が唯一の定義である。** 手計算してはならない。
このルーブリックは判断基準（Severity・Occurrence・Detection の付け方）を定義し、
算術はスクリプトが持つ。

エージェントはステップ 4 と 5 の結果を `failure-modes.json` に書く。

```json
{
  "workload": "shopping cart",
  "assessment_date": "2026-08-29",
  "user_story": "a shopper proceeds to checkout",
  "failure_modes": [
    {
      "id": "FM-01",
      "component": "RDS MySQL (single-AZ)",
      "category": "spof",
      "failure": "AZ 障害でライターが失われ、決済が止まる",
      "causes": ["AZ 障害", "インスタンス単体のハードウェア障害"],
      "impact": "注文が作成できない。カートは参照のみになる",
      "severity": 5, "occurrence": 3, "detection": 2,
      "mitigations": ["Multi-AZ 化", "メンテナンス画面への切替"],
      "detected_by": "RDS イベント + CloudWatch アラーム"
    },
    {
      "id": "FM-03",
      "component": "checkout Lambda",
      "category": "misconfiguration",
      "failure": "不良デプロイが注文を二重登録する",
      "severity": 4, "occurrence": 2, "detection": 4,
      "escalate": {"to": "High", "reason": "顧客への金銭影響と当局報告の対象"}
    }
  ]
}
```

必須は `id`、`component`、`category`、`failure`、`severity`、`occurrence`、
`detection` である。`category` は SEEMS の 5 カテゴリで、`spof` /
`excessive_load` / `excessive_latency` / `misconfiguration` / `shared_fate` の
いずれかを書く。SEEMS では S と E が 2 回出るため、キーは文字ではなくカテゴリ名を
綴る。スコア軸（R / C / T / Cor / F）は `category` から導出されるので書かない。
`causes`、`impact`、`mitigations`、`detected_by` は任意であり、書いたものはそのまま
出力に写される。スクリプトは文章を書き換えない。

`analyze_iac.py` の Markdown 出力が表示に使う名前はこのトークンと綴りが違う。
`SPOF` → `spof`、`Misconfig` → `misconfiguration` に読み替えて書くこと。表示名を
そのまま写すと `export_failure_modes.py` が検証で落ちる（許容値は列挙して返る）。

**障害モードにするのは `kind` が `finding` のものだけである。** `check` は構成から
断定できないため、ヒアリングで確定してから障害モードにする。`info` と `notes` は
問題ではないので障害モードにしない。区分の定義は
`references/iac-resource-mapping.md` の「所見の3区分」にある。

`escalate` は上の**Severity 補正ルール**を表現する手段である。RPN が低くても
人命・個人情報・金融犯罪・法令違反・SLA 違約金に該当する障害モードは
`{"to": "High", "reason": "..."}` で引き上げる。**理由は必須**であり、引き上げは
必ず説明できる状態に保たれる。引き上げは上げる方向にしか効かず、すでに High の
ものを Low に下げることはできない（その場合は `applied: false` として記録される）。

```bash
# $SKILL_DIR はこのスキルのディレクトリ
uv run --project "$SKILL_DIR/scripts" "$SKILL_DIR/scripts/export_failure_modes.py" \
  --input ./reports/raf-<yyyymmdd>/failure-modes.json \
  --output ./reports/raf-<yyyymmdd>/high-rpn-failure-modes.json
```

既定の抽出範囲は High（RPN 60 以上）と、引き上げたものである。`counts` には帯ごと
の全件数が入るので、出力が 0 件でも母数は分かる。**High が 0 件のときは
`--min-rpn 30` で Medium まで広げ、広げたことを報告に書く。** 検知が速い障害モード
は Severity が 5 でも RPN が 30 前後に収まるため（上の例1）、High だけを見ると
一覧が空になることがある。組織のリスク許容度に合わせてしきい値自体を動かす場合は
`--high-threshold` / `--medium-threshold` / `--low-threshold` を使う。使った値は
出力の `thresholds` に記録される。

出力は単体で完結したファイルであり、**これを読む下流ツールの存在を前提としない。**
現時点では人が演習シナリオの検討材料として使う。