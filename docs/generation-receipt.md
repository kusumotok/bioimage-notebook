# 返却画像を取り違えないための簡易レシート

同じ画像サイズでも別の視野の出力やr01/r02の取り違えは起きる。そこで新しいNotebook runのscan/decode-cropは原則レシート付き。Pythonが自動生成を呼ぶわけではない。

1. 実行前に該当runを開き `python adaptive.py receipt-spec .`（平面モンタージュの場合 `stack_adaptive.py`）のJSONを別ファイルに保存する。クロップは選択後に `receipt-spec . --route r01`。runごとのrequest UUIDとSHAで同じ入力の別試行も区別する。版・フィルタも実行開始時に固定し、途中変更は拒否する。
2. 実際のAgy呼出しを確認する。**実際に使った**画像の順とそれらのファイルSHA-256、送った文面のUTF-8 SHA-256、返却直後の生PNG/JPEGのSHA-256、ツールと呼出しログの参照、開示されたモデルID（なければnull）・日時・ステータスを保存。別の画像や生成後の再エンコード物で代用しない。
3. JSONの `request` は1で保存した事前仕様そのもの。 `observed` は2の観測を入力する。以下は**形式説明用のプレースホルダー**で、実際の呼出し記録なしに埋めてはいけない：

```json
{
  "schema": "nb-generation-receipt-v1",
  "request": {
    "route": "full",
    "decoder": {"version": "component-local-v4", "filter": "none", "order": "raw-rgb-decode-then-nearest-integer-ids", "minseed_raw_pixels": 8, "max_raw_side": 4096, "max_raw_pixels": 16777216},
    "request_sha256": "<事前JSON>",
    "prompt_sha256": "<事前JSON>",
    "inputs": [{"path": "input/DNA.png", "sha256": "<事前JSON>"}]
  },
  "observed": {
    "status": "success",
    "ordered_input_sha256": ["<実際の順番で観測した入力SHA>"],
    "prompt_sha256": "<実際に送った文面SHA>",
    "raw_sha256": "<返った生バイトSHA>",
    "tool": "<実際のツール>",
    "call_log_ref": "<実際の呼び出しを照合できる記録>",
    "model_id": null
  }
}
```

4. `python adaptive.py scan . raw.jpg --receipt generation_receipt.json`。同様に承認クロップは `python adaptive.py decode-crop . r01 crop.jpg --receipt crop_r01_receipt.json`。stackの場合は同名subcommandをstack_adaptive.pyで実行。失敗・不明・不一致なら停止。別々のクロップから完全に同じ生バイトが返った場合も取り違えを疑い停止し、手動確認する。
5. 生画像しかない意図的な過去結果の再生は `--allow-unverified` で明示し、未検証の来歴としてQCに残す。古い engine/ のlegacy直接経路も未検証扱い。旧実行フォルダはその時のコピー済みスクリプトを保存し、混在させない。

これは**自己申告のログとローカル状態の照合**であり、画像生成サービスの電子署名・実際のモデル認証・セマンティクス・画素位置の正しさを保証しない。モデルの実ログが得られない場合は検証済みと名乗らない。生出力やログをGitに含めない。
