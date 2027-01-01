# サポートされている入力パラメータ

`fp/fp_param_registry.f90` には全 **55 件** の `CASE` が登録されています.
名前は Fortran の `/FP/` ネームリストと一致しています.

## 必須・推奨パラメータ

### 必須 (条件付き)

| 条件 | 必須パラメータ | 理由 |
|---|---|---|
| `MODELG ∈ {3, 5, 8}` | **`KNAMEQ`** (文字列) | 平衡データファイル. `set_param_str` 経由で指定 |
| `MODELG = 2` (既定) | — | 解析的トロイダル幾何. 必須なし |

### 強く推奨

`fp` は 5D グリッドを使うため, **解像度パラメータ** が結果品質を直接決めます.

| 名前 | 既定値 | 推奨上書き |
|---|---|---|
| `RR`     | 3.0 m | 装置に応じて |
| `RA`     | 1.0 m | 同上 |
| `BB`     | 3.0 T | 同上 |
| `RIP`    | 3.0 MA | 同上 |
| `NSMAX`  | 2 | 解析対象の種数 |
| `NSAMAX` | 1 | active species 数 |
| `NPMAX`  | 50  | 80–200 (解析精度に応じて) |
| `NTHMAX` | 50  | 50–100 |
| `DELT`   | 0.01 s | 高速イオン解析なら 0.0001 程度 |

### 推奨ワークフロー

```python
from fplib import Fplib

with Fplib() as fp:
    # 1. 装置パラメータ
    fp.set_params(RR=6.2, RA=2.0, BB=5.3, RIP=15.0)

    # 2. 5D グリッド解像度
    fp.set_params(NSMAX=2, NSAMAX=2, NSBMAX=2,
                  NPMAX=100, NTHMAX=50, NRMAX=20,
                  DELT=0.0005, NTMAX=50)

    # 3. (オプション) EQDSK 経由なら
    # fp.set_param("MODELG", 3)
    # fp.set_param_str("KNAMEQ", "eqdata.ITER01")

    fp.run(ntmax=10)
    state = fp.get_state()
```

---

## 1. 幾何・装置 (Geometry / device)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `RR`    | double | 3.0 | m | プラズマ大半径 |
| `RA`    | double | 1.0 | m | プラズマ小半径 |
| `RB`    | double | 1.2 | m | 壁の小半径 |
| `RKAP`  | double | 1.0 | — | elongation |
| `RDLT`  | double | 0.0 | — | triangularity |
| `BB`    | double | 3.0 | T | トロイダル磁場 |
| `RIP`   | double | 3.0 | MA | プラズマ電流 |

## 2. 5D グリッド寸法 (Phase-space dimensions)

`fp` の特徴的な部分. 計算コストはこれらの積に比例します.

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `NRMAX`  | int | 1 | 半径方向メッシュ点数 |
| `NPMAX`  | int | 50 | 運動量空間メッシュ点数 |
| `NTHMAX` | int | 50 | ピッチ角空間メッシュ点数 |
| `NTMAX`  | int | 10 | 時間ステップ数 |
| `NAVMAX` | int | 100 | バウンス平均 (衝突, 波動, バウンス積分) のポロイダル積分の分割数 |

```{note}
メモリ消費量は約 $N_R \times N_P \times N_\theta \times N_{SA} \times 80$ bytes
(プログラム内の主要配列の合計). `NPMAX=200, NTHMAX=100, NRMAX=50, NSAMAX=2` で
約 1.6 GB を要します.
```

## 3. プラズマ組成 (Plasma composition)

| 名前 | 型 | 意味 |
|---|---|---|
| `NSMAX`     | int | 全粒子種数 |
| `NSAMAX`    | int | **active species** — 分布関数を解く種の数 |
| `NSBMAX`    | int | **bulk species** — 衝突相手の種の数 |
| `NS_NSA[i]` | int[] | active 種 i が `NSMAX` のどれにマップされるか |
| `NS_NSB[i]` | int[] | bulk 種 i が `NSMAX` のどれにマップされるか |
| `PA[i]`     | double[] | 質量数 |
| `PZ[i]`     | double[] | 電荷数 |
| `PN[i]`     | double[] | 軸上初期数密度 [10²⁰ m⁻³] |
| `PNS[i]`    | double[] | 境界初期数密度 |
| `PT[i]`     | double[] | 軸上初期温度 [keV] (Maxwellian 等価) |
| `PTPR[i]`   | double[] | 平行温度 |
| `PTPP[i]`   | double[] | 垂直温度 |
| `PTS[i]`    | double[] | 境界初期温度 |
| `PMAX[i]`   | double[] | 種 i の最大運動量 (規格化単位) |

## 4. 時間発展・反復 (Time evolution / iteration)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `DELT`   | double | 0.01 | s | 時間ステップ幅 |
| `EPSFP`  | double | 1e-9 | — | 内部反復の収束判定 |
| `LMAXFP` | int    | 10   | — | 内部反復の最大数 |
| `NTSTEP_COEF` | int | 1000 | ステップ | 係数を再計算する間隔. 1 以上 |
| `NTSTEP_COLL` | int | 1000 | ステップ | そのうち衝突項の係数を再計算する間隔. 1 以上. `NTSTEP_COEF` でも再計算するステップに限る |

**1000 ステップ未満の計算では係数は固定されたままです.** FP は係数 (衝突, 電場, 波動, 径方向拡散, 損失, 粒子源) を計算の準備時に
初期分布から求め, その後は `NT` が `NTSTEP_COEF` の倍数のステップでだけ再計算します (`fp/fploop.f90`). `NT` は `run()` ごとに
1 から始まります (`MODEL_DISRUPT` 1 では, 電場の係数は間隔によらず反復ごとに更新されます).
背景が分布関数に従う衝突項, すなわち `MODELC` 2 (背景の温度を更新) と 4, 7, 6, -4 (非線形) では両方を 1 にしてください.
そうしないと電子は初期分布と衝突し続けます. 重水素中の電子, `E0` 0.01, `MODELC` 4 の例 (1 ms × 40 ステップ, `NPMAX` と `NTHMAX` は
30) では, 電流密度は既定値で 1.80 MA/m², 両方を 1 にすると 3.60 MA/m² でした. 同じ条件の `MODELC` 0 では変わりませんでしたが
(1.804 MA/m²), `E0` 0.3, 10 ms × 100 ステップでは 8 % 変わりました. 両方を 1 にした計算と比べてください. 計算時間は長くなります.
反復が `EPSFP` を満たしたかどうかは `warnings()` で確認できます.

## 5. 半径領域 (Radial domain)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `R1`    | double | `fp_init` 時の 0.1 × `RR` (0.3) | — | `NRMAX` = 1 のときの半径位置 (r/a) |
| `DELR1` | double | 0.1 | — | `NRMAX` = 1 のときの半径幅 (r/a) |
| `RMIN`  | double | 0.05 | — | `NRMAX` ≠ 1 のときの最小半径 (r/a) |
| `RMAX`  | double | 0.3 | — | `NRMAX` ≠ 1 のときの最大半径 (r/a) |

## 6. 物理パラメータ (Physical parameters)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `E0`    | double | 0.0 | V/m | 軸上の誘導電場 (`MODELE` 1 かつ `MODEL_DISRUPT` が 0 でないときは中心の Dreicer 電場を単位とする) |
| `ZEFF`  | double | 1.0 | — | 実効電荷 (背景プラズマ) |

## 7. 波動加熱パワー (Wave heating)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `PABS_EC` | double | 0.0 | MW | ECRF 吸収パワー |
| `PABS_LH` | double | 0.0 | MW | LHRF 吸収パワー |
| `PABS_FW` | double | 0.0 | MW | Fast wave 吸収パワー |
| `PABS_WR` | double | 0.0 | MW | レイトレース起源 |
| `PABS_WM` | double | 0.0 | MW | フルウェーブ起源 |
| `RF_WM`   | double | 64.0 | MHz | 波動周波数. ここで設定した値を使う計算はない: `MODELW` = 4 は WM ファイルの周波数で置き換え (`fp/fpwmin.f90`), `MODELW` = 3 はこれを読まない (そこで使う周波数は設定されない. 欠陥) |

## 8. モード切替 (Mode switches)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `MODELG` | int | 2 | 幾何モデル (2: 解析, 3: TASK/EQ, 5: EQDSK) |
| `MODELE` | int | 0 | 電場の初期分布. `MODEL_DISRUPT` が 0 でないときだけ読まれる (0: 初期のオーム電流と Spitzer 電気伝導度から; 1: 一様で, `E0` に第 1 粒子種の中心の Dreicer 電場を掛けた値. このとき `E0` は Dreicer 電場を単位とする; 2: `E0 (1 - r^1.5)`; それ以外の値では電場は設定されない). `MODEL_DISRUPT` = 0 では電場は全ての面で `E0`. 電場が発展するのは `MODEL_DISRUPT` = 1 のときと, レジストリにない namelist の `MODEL_CD` を使うとき. `fp/fpinit.f90` のコメントと `fp/fpparm.f90` の出力 (0 固定, 1 予測または無矛盾, 2 は不明) はコードの動作と異なる |
| `MODELR` | int | 0 | 相対論効果 (0: なし, 1: あり) |
| `MODELS` | int | 0 | 核融合反応 (0: なし; 1: 一定の等方的高速イオン源; 2, 3, -2: 自己無撞着な反応率) |
| `MODELD` | int | 0 | 径方向輸送 (0: なし, 1: あり) |
| `MODELC[i]` | int | 0 | 粒子種 i の衝突モデル (添字が必要) |
| `MODELW[i]` | int | 0 | 粒子種 i の波動モデル (添字が必要) |

## 9. 物理サブモジュール切替 (`MODEL_*`)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `MODEL_NBI`     | int | 0 | NBI 粒子源 |
| `MODEL_WAVE`    | int | 0 | 波動駆動 (LH, FW 等) |
| `MODEL_DISRUPT` | int | 0 | disruption (ランナウェイ) モード |
| `MODEL_BS`      | int | 0 | bootstrap 電流の寄与 |
| `MODEL_LOSS`    | int | 0 | 損失プロセス |
| `MODEL_SYNCH`   | int | 0 | シンクロトロン放射 |
| `MODEL_FOW`     | int | 0 | finite-orbit-width 効果 |

## 10. 文字列パラメータ (`set_param_str` 経由)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `KNAMEQ` | CHARACTER(80) | (`pl_init` から継承) | 平衡データファイル名 |

```python
fp.set_param_str("KNAMEQ", "eqdata.ITER01")
```
