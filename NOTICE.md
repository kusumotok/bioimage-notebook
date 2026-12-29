# 収録物とライセンス

このプロジェクトのオリジナルコード・Skill・文書は [MIT License](LICENSE) です。

- [Fiji-Macro-Bridge](https://github.com/kusumotok/Fiji-Macro-Bridge)、Fiji、ImageJ、Agy および画像生成モデルは同梱しません。NumPy、SciPy、Pillow、tifffile 等の依存パッケージはユーザー環境で導入する別配布物で、それぞれのライセンスに従います。
- `reports/` 内の過去の実験評価記録では、Broad Bioimage Benchmark Collection の公開データセット（[BBBC018v1](https://bbbc.broadinstitute.org/BBBC018): David Root / Anne Carpenter, CC BY-NC-SA 3.0、[BBBC006v1](https://bbbc.broadinstitute.org/BBBC006): Anne Carpenter, public domain dedication; 引用: [Ljosa et al., Nature Methods (2012)](https://doi.org/10.1038/nmeth.2083)）および 3DMMS 等を参照していますが、生の実験画像・正解マスク・比較図ファイル・生ログは本リポジトリに同梱していません。

## Fiji 用小型ヘルパー

`engine/LabelsToRois.java` と `engine/labels_to_rois.jar` は同じローカル変換ツールのソースと配布物です。JAR 内容は `META-INF/MANIFEST.MF` と `LabelsToRois.class` のみで、ImageJ や第三者 JAR は内包しません。実行には手元の Fiji に含まれる `ij.jar`（または `jars/ij-*.jar`）と Java が必要です。

ソースから再構築する例（POSIX シェル、JDK 11+、リポジトリルート）:

```sh
mkdir -p build/classes
javac --release 8 -cp "$IMAGEJ_JAR" -d build/classes engine/LabelsToRois.java
jar cfe build/labels_to_rois.jar LabelsToRois -C build/classes LabelsToRois.class
```

生成物の中身を確認してから `engine/labels_to_rois.jar` に置き換え、`IMAGEJ_JAR` を設定して `engine/tests` を実行してください。
