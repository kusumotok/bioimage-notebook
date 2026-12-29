# Bioimage Notebook

*[English README](README.md)*

**モデルの重みを再学習する代わりに、自然言語のラボノートでセグメンテーションをチューニングする。**

顕微鏡画像の「どこを、なぜ囲うか」を小さな知見カードとして育て、Antigravity（Agy / Nano Banana 3 等）で輪郭の下書きを作り、Fiji 等で確認・修正するためのツールキットです。

実験者の暗黙知（染色チャネルの意味・包含／除外基準・反例）をバージョン管理されたカードに蓄積し、プロンプト生成から画像生成レシートの照合、デコード、ImageJ ROI ZIP 変換までを一貫して扱えます。

## 仕組み

1. **知見カードを育てる**: 対象構造の定義、手掛かり（cue）、失敗例を `subskills/` 配下のカードとして管理します（最初のカードは [細胞を囲う](subskills/cell-outline/SUBSKILL.md)）。
2. **下書きを生成・デコードする**: `notebook.py` が画像の前処理・プロンプト・実行用スクリプトを準備し、生成された run フォルダ内のスクリプトが安全チェック付きで候補を元画像の画素座標系へデコードします。
3. **人が確認・確定する**: 必要に応じて ImageJ ROI ZIP に変換し、Fiji 等で目視確認・手修正したうえで解析に使います。

## 環境要件（Fiji は必須ではありません）

| やりたいこと | 必要な環境 |
| :--- | :--- |
| 前処理・プロンプト生成・デコード | Python 3.10+ |
| Agy での下書き画像生成 | Python 3.10+、Agy（実行許可が必要） |
| ImageJ ROI ZIP 出力 | Java + `ij.jar`（GUI不要） |
| 実画像読込・古典法・手動修正・計測 | Fiji / Bio-Formats 等（任意。エージェントから操作したい場合は [Fiji-Macro-Bridge](https://github.com/kusumotok/Fiji-Macro-Bridge)、実機自動連携は未検証） |

## Quickstart（画像生成なしで5分で試す）

合成図形を使って、外部サービスに接続せずにプロンプト生成までを体験できます。

```sh
python -m pip install -r requirements.txt
python examples/make_demo.py local-data/shapes
mkdir runs
python notebook.py list --index
python notebook.py xy runs/first \
  --image local-data/shapes/shapes.png \
  --channel-name "synthetic signal" \
  --target "明るい図形を一つずつ囲む。暗部は含めない。"
```

実行後、`runs/first/adaptive/PROMPT_FULL.txt` を開くと、AIに渡される指示文を確認できます。

## Agy での使い方

1. このリポジトリを Agy で開き、[SKILL.md](SKILL.md) に従うよう伝えて対象と次元を指定します。
2. 合うカードがあれば ID と版を指定し、一回限りなら `--target` を使います。繰り返し使う基準が必要なら、Agy が作業中に[新しいサブスキルを仮登録](notebook/updating.md)できます。細胞の輪郭は同梱例で、他の対象には使い回しません。
3. 画像生成を実行する場合は、対象画像と回数を明示したうえで許可してください。

具体的なコマンド例（単一チャネル、RGB合成済み、XYZCTのZ投影・独立スライス）は [RUN_IN_AGY.md](RUN_IN_AGY.md) にまとめています。

## ドキュメント

- **操作・仕様**: [Agy 操作ガイド](RUN_IN_AGY.md) / [Agent Skill 定義](SKILL.md) / [生成レシート](docs/generation-receipt.md) / [デコーダ仕様](docs/decoder.md)
- **知見カード**: [細胞を囲うカード](subskills/cell-outline/SUBSKILL.md) / [カードの更新・版管理](notebook/updating.md)
- **検証・記録**: [再現デモ手順](docs/demos.md) / [実験報告](reports/README.md) / [ローカル検証範囲](VALIDATION.md) / [変更履歴](CHANGELOG.md)

## テスト

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s engine/tests -v
```

ImageJ ROI の往復テストも実行する場合は、環境変数 `IMAGEJ_JAR` に手元の `ij.jar` のパスを指定してください（実際の画像生成APIや Fiji GUI は呼び出しません）。

## 現在のスコープと限界

- **試作段階の「下書き支援ツール」です**: 専用の細胞検出モデルや検証済みの自動計測器ではありません。定量解析に使う輪郭は必ず人が確認・修正してください。
- **対応次元**: 単一 XY、同一視野の Z 投影（`projection`）、Z/T 各平面の独立 2D マスク（`slices`）に対応しています。各 Z で同じ色が割り当てられても同一オブジェクトの 3D 追跡は意味せず、真の 3D ボリュームラベル生成は未実装です。
- **仮登録と正式採用は別**: エージェントは承認待ちなしで根拠を記録し、新しい仮カードを作り、合う仕事で明示的に選んで試せます。メモを書いただけではプロンプトに入りません。既存カードの `CURRENT` の切替や cue の正式採用は人が判断し、作成済みの run は書き換えません。

## ライセンス

- 本リポジトリのコードおよび文書は [MIT License](LICENSE) です。
- Fiji 用 ROI 変換ヘルパーのビルド手順や、過去の評価報告で参照した公開ベンチマークの出典は [NOTICE.md](NOTICE.md) を参照してください（生画像・正解マスク・第三者由来の比較図ファイルは同梱していません）。
