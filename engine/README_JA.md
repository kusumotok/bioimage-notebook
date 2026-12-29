> **旧v0.1.5の操作記録。** 現行の入口は [上位README](../README.md)。この文書の examples/BBBC… は元の配布ZIP内のパスで、データを除いたGit版には存在しません。[合成デモ・実データの扱い](../docs/demos.md)を使用してください。旧版の対象・投影既定より、上位Skillの対象指定を優先します。

# Agy × Fiji 輪郭下書き試用版 v0.1.5

**まずこのZIPをAgyで展開して、README_JA.md と GEMINI.md を読ませてください。** 
最初の fiji-lab-seg スターターの試作派生版です。古典法→Geminiの目による難所選択→内蔵画像生成、2層の知見ノート、人の最終レビューという考え方を引き継ぎ、座標・ROI取り違え防止のため交換／復元／ROI化を書き直しました。元スターターやFiji-Macro-Bridgeは変更しません。サンプルは公開BBBC018とBBBC006の実Z9枚・投影＋Z参照（DNAのみ）。正解・actinは含めていません。

## v0.1.5 標準：Z投影を描画対象に、Zモンタージュを文脈用に別に渡す

**投影画像に1枚だけのXYマスクを描かせる。Zモンタージュは同じ視野の別の焦点深度を理解するための参照で、描画対象ではない。** 9タイル分に出力解像度を割っていた旧方式を、投影対象1枚にまとめます。各CのZ最大値投影→固定LUT→C色コンポジット。Zの順序、T、チャネル名・色、表示LUT、各入力のハッシュを記録。1回のrunは必ず1つのTだけ、Z方向の同一XY・位置合わせ済みを人が確認します。

公開BBBC006でそのまま試す（ZIPルート）:

    python examples/BBBC006_projection_demo/prepare_demo.py demo_run
    cd demo_run
    # Agyで TASK_PROJECTION.txt を読む。対象と参照の承認した1回だけ。
    # 実際に返ったファイルを指定:
    python adaptive.py scan . /path/to/actual-mask.jpg
    # 全枠、原寸XYのpreviewを確認。枠なしなら merge に直行。
    python adaptive.py select . --approve r01 r02
    # 各IDの primary_projection.png と必要に応じ対応する reference_Z_montage.png、PROMPT_CROP.txt を使って各1回
    python adaptive.py decode-crop . r01 /path/to/actual-r01.jpg
    python adaptive.py decode-crop . r02 /path/to/actual-r02.png
    python adaptive.py merge .

実画像例（選んだチャネル・Z/Tを実物に合わせる）:

    python xyzct.py my_stack.ome.tif --primary-channel 1 --channel-map "1:DNA:#0000FF" --marker-channel 2 --channel-map "2:pH3:#00FF00" --extra-channel 3 --channel-map "3:actin:#FF0000" --z 1-15 --t 2 --tile 512 --out my_export
    python projection_adaptive.py my_export my_run --t 2 --z 1-15 --reference-z 1,4,7,10,15 --same-fov
    cd my_run

- 同じTのZ最大値投影は各C別。表示LUTは同一CのZ/T間で固定した単調な変換なので、先にLUTを適用した原寸8bitビューの最大値は、元のraw最大値を同じLUTで表示したものと等価。定量にはrawを使用。C混色は表示のみで、同じ色が同じ深度の共局在とは限らない。
- Image 1 = input/primary_projection.png（正方形パディング、原寸XYの対応を記録）、Image 2 = input/reference_Z_montage.png（独立した参照）。全景出力はImage 1と同じ1枚のマスク、参照のタイル配置は出力しない。原寸のC別投影・参照ZのC別画像も保存。
- Agyの候補呼出しは generate_image の ImagePaths に primary、reference の順の2ファイル。複数画像を実際に受け付け、順序を保つかは**未検証**。1画像しか使えない場合は投影1枚のみの制約を説明し、明示承認後に進める。参照を主画像に貼り付けたり、無断で追加生成しない。1回上限＋承認した0–3 crop、計最大4回。実モデル名は報告されない限り不明。
- 深度が違えば見え方や合焦像も違う。同じ細胞が複数Zに見える・投影上の別細胞重なりの可能性を踏まえて、参照から位置関係を判断する。マスクは投影XY上の仮説であり、各Zの同一輪郭、3D細胞や実Z位置、正解を意味しない。
- マゼンタ系の塗りつぶしは細胞ラベルに使わない具体的な色見本をプロンプトに追加。マゼンタ枠は今の投影画角で有効ピクセルが不足する場合だけ。曖昧な予約色、枠の崩れ、padding内の大量描画は停止。枠なしと解釈して黙って消さない。マスクの位置・面積や領域の連続性は人の確認必須。
- cropは同じ原寸投影XY（paddingなし）＋同じ範囲の参照Zモンタージュを作る。再生成にも参照Zを付けるかは任意・承認済みのみ。高解像度化してもZ方向の重なり、染色不足・未観測の情報は解決しない。
- 結果：adaptive/result/draft_labels.tif、draft_overlay.png、unresolved.png、qc.json。**Z割り当ては禁止。** 2D投影画像を別ウィンドウで開く候補ROIに限り、未解決画素ゼロかつ人の確認後の明示指定：python roi_export.py . --kind adaptive --projection-xy --fiji /path/to/Fiji.app 。元hyperstackへのZ位置付けに使わない。
- 単独の代表Zや個別Z/Tマスクが必要なら、下記の従来ルートを別に選択する。投影マスクを物理スライスへコピーしない。

**Agyへの貼り付け例（公開デモ）**：v0.1.5の公開BBBC006投影デモを prepare_demo.py で準備し、primary_projection.png と reference_Z_montage.png を順に使って内蔵画像生成1回だけを許可する。TASK_PROJECTION.txt を守り、投影XYマスク1枚＋必要な拡大枠のみ生成。複数入力を使えないなら生成前に教えて。raw、全枠と原寸座標を見せたら止める。追加生成はまだ許可しない。

## 旧・個別Z/T出力：Cをコンポジット、Z/Tをモンタージュにする（v0.1.4）

**1タイル＝1つのZ/T平面。そのタイルの中で選択したCを同じXYにRGBコンポジット。** Z投影・T投影はしません。同じCは全選択Z/Tで同じ表示強度LUTを使用し、色の混合は表示だけです。元のチャネル別原寸8bitビューも保持。DNAは青、指定した参考マーカーは緑が初期値。色・名前を変更可能、追加Cは必ず明示します。C番号だけで生物学的意味を推測しません。

例：DNA=C1、pH3=C2、actin=C3を使う場合（実物のチャネル名を確認し、必要なものだけ指定）。

    python xyzct.py my_stack.ome.tif --primary-channel 1 --channel-map "1:DNA:#0000FF" --marker-channel 2 --channel-map "2:pH3:#00FF00" --extra-channel 3 --channel-map "3:actin:#FF0000" --z 1-5 --t 1-2 --tile 512 --page-planes 6 --out review_stack
    python stack_adaptive.py prepare review_stack stack_run --page 1 --overview-size 2048
    cd stack_run
    # Agyで TASK_STACK.txt を読む。承認した overview.png の全景生成1回だけ。
    python stack_adaptive.py scan . /path/to/actual-full-mask.png
    # previewとplanで各候補の Z/T、原寸XY、複数枠を確認。承認したIDだけ:
    python stack_adaptive.py select . --approve r01 r02
    # 選択したcropだけ composite.png + PROMPT_CROP.txt で各1回
    python stack_adaptive.py decode-crop . r01 /path/to/actual-crop1.jpg
    python stack_adaptive.py decode-crop . r02 /path/to/actual-crop2.png
    python stack_adaptive.py merge .
    # 枠なしなら scan → merge だけで追加生成ゼロ

- --channel-map "1:DNA:#0000FF" のように変更可能。--extra-channel で追加したCはマップ必須。旧C別グレースケールの並べ方なら --montage-mode separate（従来の平面選択ルート）。
- stack_adaptive.py prepare は選択した1ページ（最大9平面）だけの正方形overviewを出力。生成では**同じタイル配置にマスクと拡大要求枠**を描く。枠は原寸XYに戻す。ガター・ラベル・隣のZ/Tをまたぐ枠、曖昧な予約色を検出したら停止。ページごとに独立（1＋最大3回）、勝手に全ページを生成しない。
- full/route_preview.png と full/<plane_id>_route_preview.png は全景と原寸の座標を示す。cropは原寸の個別チャネルと同じ固定LUT・色のコンポジット。周囲halo、元Z/T、XYを明記し、別タイルを生成座標に混ぜない。原寸個別チャネルcropも別に保存。
- result/t0001_z0003/draft_labels.tif など各平面の候補を対応する元画像と照合。異なるZ/Tを同じXY ROIに混ぜない。枠が覆った画素は unresolved.png に保持。ROI出力は平面指定かつ解消済みのみ：python roi_export.py . --kind stack-adaptive --plane-id t0001_z0003 --fiji /path/to/Fiji.app 。目視確認必須。3D/時間連結、蛍光定量、トラッキングは未実装。
- 元のXY単独NB、従来のC別の候補比較も以下の手順で利用可能。コンポジットNBの品質は未検証。

**Agyへの貼り付け例**：このフォルダの v0.1.4 を使い、指定スタック・チャネル名・Z/Tでコンポジットモンタージュを局所準備して。まず全ページを表示し、私が選んだ1ページだけTASK_STACK.txtに従って画像生成1回。マスクと全枠のZ/T＋原寸座標を見せたら止めて。追加生成は枠ごとに承認したものだけ。

## 単一XYの標準：全景NBマスク＋拡大要求枠を同じ1枚に出す

**古典法の出来ではなく、今の画角のNBで十分かをNB自身が判断。** 細胞インスタンスは通常の色、黒は背景、マゼンタだけは「原画像で拡大再推定する価値がある」場所を囲む中抜き正方形（0～3個）専用です。染色情報自体がないことを理由に枠を出す必要はありません。枠なしなら合計1回。枠があれば全景出力＋元画像上の全枠を先に見て、指定した枠だけ追加1回ずつ。最大1段、最大合計4回。下記のPythonプログラムは推論APIに接続しません。

**Agyへそのまま貼れる初回の依頼（公開デモのみ）：**
> このフォルダの v0.1.4 の標準手順で、examples/BBBC018_demo の DNA.png と marker.png（pH3）だけを使って adaptive_demo を新規準備し、内蔵画像生成を1回だけ許可するので全景マスクを作って。既存マスクや正解は生成に渡さないで。TASK_ADAPTIVE.txt に従い、返った原本・検出した全枠・元画像上の座標を見せてそこで停止して。枠があっても追加生成はまだしないで。

手で行う場合、ZIPのルートで：
```sh
python adaptive.py prepare adaptive_demo --dna examples/BBBC018_demo/DNA.png --marker examples/BBBC018_demo/marker.png --marker-description "pH3 mitotic marker" --context-file examples/BBBC018_demo/context.txt
cd adaptive_demo
# ここから Agy に TASK_ADAPTIVE.txt を渡す（承認済みの全景1回だけ）
# 実際に返ったファイルを指定:
python adaptive.py scan . /path/to/actual-full-mask.jpg
# 枠なしなら:
python adaptive.py merge .
# 枠があればまず raw.* と adaptive/full/route_preview.png を確認。次は選んだIDだけ（例）:
python adaptive.py select . --approve r01 r02
# Agyに TASK_ZOOM.txt を渡し、選択した各IDの PROMPT_CROP.txt と原画像チャネルだけで1回ずつ生成
python adaptive.py decode-crop . r01 /path/to/actual-first-crop.jpg
python adaptive.py decode-crop . r02 /path/to/actual-second-crop.png
python adaptive.py merge .
```
- 入力は選択済みXYの32～4096px/軸。初回の全景入力はデフォルト最大1024px（`--overview-size 2048` まで）。cropはこれを拡大補間するのではなく保持した原寸DNA/markerから切り出す。入力強度はチャンネルごとに8bitプレビュー化。撮像時に存在しない空間情報は増えない。既存XYZCTの `draft.py prepare ... --stack-manifest ...` を使ったrunでは、続けて `python adaptive.py init RUN`。こちらの従来runは元の上限2048px/軸。全景コンテキストは原画像側に保ち、再生成には生物学的条件・全景に対する位置と周囲のhaloを渡す。他の全景画像を紛らわしいターゲットとして混ぜない。
- 座標は元画像XY（左上0、右と下は含まない）。複数の独立枠をr01、r02…と取り出す。枠の線幅や軽い縦横比差を吸収して位置をおおまかな正方形に補正する。プレビューでマゼンタが検出枠、黄が差し替え候補core、水色が文脈を含めたcrop範囲。実際の画像生成モデル名は報告されなければ不明と記録。
- 予約色を使った細胞、形が崩れた枠、重なって分離不能な枠、枠数過多、paddingにはみ出す枠は推測で消さずに停止（`review_required`）。枠が全く描かれなかった事と見落としは区別できないので、元出力も確認する。
- 枠線が覆った画素の本来の細胞IDは復元できない。ラベルから枠を除き、必ず `unresolved.png` に残す（背景と同一視しない）。元のrawは不変。選んでいない枠・生成失敗はNB全景案とその未解決フラグを保持。選択cropは枠と余白を含み、境界をまたぐ物体とその競合を保護して、内部の安全な細胞グループだけ置き換える。疑わしい接合や消失はQCへ。枠外の全景を古典候補で埋めない。
- 結果は `adaptive/result/draft_labels.tif`、重ね合わせ、`unresolved.png`、`qc.json`。未解決画素のあるままの自動ROI ZIP化は止める。すべて人が確認する下書き。再現性比較や旧ハイブリッドを希望したときだけ以下を使用。`merge` は一つの版につき一度。失敗/未選択で `merge` した後は上書きせず別runで再検討。

## 既存の比較・再生モードをAgyに頼むなら

> この試用版の GEMINI.md を読んで。まず examples/BBBC018_demo を使い、既存生成マスクで復元とROI化を試して。新規画像生成はせず、Fijiで編集可能な候補ROIを出して。次に私が指定した画像で XYZCT のモンタージュを見て、古典法の候補を評価し、難しい領域だけ提案して。

本番の画像生成はAgy内蔵の image-generator を使用（Nano Banana経路が報告される場合のみそのモデル名を記録）。Gemini APIキーやVertexの追加課金は不要。Agyの契約枠を消費するので、画像生成する前に対象と呼び出し回数を確認。外部検索はデフォルト禁止、必要なら人が許可（検索結果から倍率を勝手に推測しない）。

### 1. 環境
Python 3.10+ と NumPy、SciPy、Pillow、tifffile。既に導入済みなら不要。ユーザーが許可した環境で:
```sh
python -m pip install -r requirements.txt
```
Fijiの既存 `ij.jar`（通常 Fiji.app/jars/ij-*.jar）とJavaは、ROI変換を使うときに必要です。JARはこのZIPに同梱せず、ユーザーが指定した既存Fijiのものを使用。変換器には作成したJavaソースとclass version 52の小さなJARを同梱。Java 21＋ImageJ 1.54pで確認、Java 8互換ターゲットですがJava 8実行は未検証です。Javaがない場合はFiji内のインポートマクロまたは既存label-to-ROI機能を利用。

### 2. まず既存マスクでオフライン再生
```sh
python draft.py prepare demo_run --dna examples/BBBC018_demo/DNA.png --marker examples/BBBC018_demo/marker.png --marker-description "pH3 mitotic marker" --context-file examples/BBBC018_demo/context.txt
python draft.py decode demo_run examples/BBBC018_demo/raw_mask.jpg
python roi_export.py demo_run --fiji /path/to/Fiji.app
```
結果: demo_run/generated/draft_labels.tif, draft_overlay.png, qc.json, draft_rois.zip。Fijiで元と同じXYの画像を開き、ROI Manager > More > Open からZIPを開く。候補は別ZIPに保存。既存ROIを消さない。
サンプル画像は本実験の視野1。87 ROIへ変換しImageJの読み戻しで全画素一致を検証済み。新規モデル実行はゼロ。

### 3. XYZCTのモンタージュから選ぶ（従来C別・単独平面ルート）
```sh
python xyzct.py my_stack.ome.tif --primary-channel 1 --channel-map "1:DNA:#0000FF" --marker-channel 2 --all-channels --montage-mode separate --t 1-2 --z 1-5 --out review_stack
python draft.py prepare run_01 --stack-manifest review_stack/manifest.json --plane-id t0001_z0003 --marker-description "pH3 mitotic marker"
```
- `review_stack/montage_*.png` は従来C別モードでは全体確認用、各面は原寸PNGで保存しC/Z/TとSHA256を照合。
- C/Z/TはFijiと同じ1始まり。XYは左上0始まり。処理対象をAgyが選んだ後、元のXY画像だけを渡す。モンタージュそのものからマスクを作らない。
- 異なるZ/Tのラベル番号を同一細胞と扱わない。3D、時系列追跡、体積定量は未実装。
- 生成の入力は現状、核チャネル1と任意の参考チャネル1。追加Cはモンタージュ上で確認できる。入力の染色意味は明示。
- 32–2048px/軸のXY平面を処理。長方形は中心に黒パディングして正確に元XYへ戻す（拡大縮小や変形の補正はしない）。モデル自身の座標ズレは人が確認。より大きな画像はFijiで明示的な座標を持つタイルを用意し試す。現版は巨大画像の自動タイル全体結合なし。
- 詳細: docs/XYZCT.md。Fijiから安全にエクスポートする参考マクロは macros/（実機Bridge未実行）。元ファイルは上書きしない。

### 4. 全面生成か難所だけか
`draft.py prepare` は軽量なOtsu＋相対距離拡張の候補を作る。既存Cellpose等から整数ラベルがあるなら `--baseline-labels my_labels.tif` を追加すると置換（背景0、同じXY、ROI IDは新規採番）。 
出力: baseline.tif, baseline_preview.png, router_grid.png。Agyは `router_grid.png` で原寸座標を確認。Geminiは形状や密度から「どこが怪しいか」を提案し、生成後の比較も任意で行う。未承認の領域を勝手に画像生成しない。

準備したrunフォルダに移動してAgyから:
```sh
cd run_01
agy -p "$(cat TASK_HYBRID.txt)" --model gemini-4-neon-high --effort high --new-project
# 全面を試す場合は TASK_FULL.txt
```
PowerShellなら `agy -p (Get-Content -Raw TASK_HYBRID.txt) --model gemini-4-neon-high --effort high --new-project`。CLI引数は以前のAgy 1.6.4実行ログに基づく。Agy実機のバージョンと利用可能なモデルは環境で確認する。dangerously-skip-permissionsは不要。
ユーザーが難所を承認したら Agy が `routes.json` を用意し:
```sh
python draft.py prepare-crops . routes.json
# crops/r01 などの各フォルダで1回ずつ image-generator 呼び出し
python draft.py decode crops/r01 /actual/returned/mask.jpg
 # 任意の比較: python review.py prepare . （TASK_REVIEW.txt の指示を参照）
python draft.py merge .
python roi_export.py . --kind hybrid --fiji /path/to/Fiji.app
```
各routeは x,y,size,halo,reason。最大3領域で、core重複不可・合計面積60%以内。haloを付けて周囲を見せる。境界に触れる候補、保持する古典候補との競合、対応不明なグループは差し替えを見送る。古典法で未検出だった新規候補は人要確認。生成失敗は古典候補がそのまま残る。v0.1.1では既存候補があるグループについて、合計面積比0.75–1.6を外れるか古典マスクの60%未満しか覆わない場合も自動差し替えを保留する。これは安全側の暫定レビュー基準で、正解を保証するものではない。過膨張や過分割を正しく修正する場合も保留され得るので、crop側の代替マスクを人が確認できる。すべて候補ラベルとして、決め打ち採用しない。QCに差し替え、未変更、保留の記録。新規生成をせずにテスト可能。Gemini実判定・実際の生成はv0.1ユーザー環境で実行済み。v0.1.1の安全条件はユーザー提供の既存生成結果で再合成確認済み。v0.1.2のGemini比較助言の実行は未検証。

### 4b. Geminiの比較助言（任意、画像生成の追加なし）
```sh
python review.py prepare .
# Agyに TASK_REVIEW.txt の内容を渡す
# Geminiが advice_template.json を advice.json にコピーして記入
python review.py validate . visual_review/advice.json
```
全視野のDNA・古典候補と、各cropの元画像・参考チャネル・古典候補・NB候補を同一位置で比較。面積比、個数、重なり、既存合成の保留理由は判断材料であって正解ではない。周囲の古典法と違うだけでNBを退けない。差が軽微なら再現性のある古典法、明らかな過小/過大推定や分割・結合ミスならNB寄り、全体の古典法に系統誤差がありそうなら別候補で古典法のパラメータ見直しを提案。判別不能な輪郭や真の形態変異は不確実なまま残す。領域単位の助言であり、各細胞の勝敗を機械的に決める段階ではない。助言JSONはラベル変更や合成承認に使わず、既存のv0.1.1安全合成も独立に保持する。

### 5. ROIと知見
`roi_export.py` はImageJ本体の閾値選択→ROI符号化→読み戻し→ラベル画素比較を行う。plane_idからZ/Tを格納（--c 0が全C表示、必要なら特定C）。ROIのC/Z/Tが未指定なら0。切り出し候補には記録されたXYオフセットを付与。誤った位置や画素の不一致で保存を中止。
最初のスターターの2層知見を `knowledge/biological_prior.md`（一般的・撮影条件）と `knowledge/lab_tradition.md`（ラボ固有ルール）へ。DRAFTはモデルへ確定知識として与えない。人が確認した関係する記載だけを `context_used.txt` として指定。修正・判定はreview_log.csvで保持。自動測定、タグの自動確定、学習ノートの自動書き換えは入れていない。
FijiのROI Managerを使う際は既存ROIが空の状態など、別セッションで候補を検討。ラベル変換マクロは2D用の代替。ROIを元のhyperstackに適用するGUI操作は未検証。

## テスト範囲
```sh
python -m unittest discover -s tests -v
```
合成XYZCT・OME-TIFF、原寸チャネルと座標、矩形パディング、マスク復元、ルーティング座標、欠測時の古典保持、重なり・境界ガード、既存BBBC018画像の復元とROIの読み戻しを確認。Agy本体の画像生成はv0.1のユーザー環境で成功。v0.1.1新プロンプトの生成、Fiji GUI・Fiji Macro Bridge実機は未確認。これは研究用の手修正候補で、評価済み定量や診断用途ではない。

例の結果をすぐ見たい場合は examples/BBBC018_demo/DNA.png と replayed_rois.zip を直接Fijiに開けます（87候補、2D用位置未指定）。このファイルは試運転専用。新しい生成の入力には含めないでください。
追加のImageJ変換テストは `IMAGEJ_JAR=/path/to/ij.jar python -m unittest discover -s tests -v`（Windowsでは環境変数を適切に設定）。
