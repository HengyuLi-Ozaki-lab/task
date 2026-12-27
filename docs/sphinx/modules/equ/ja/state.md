# 状態

`Equ.get_state()` は `EquState` を返す. C 構造体 `equ_state_t` (`equ/equ_api.h`) を有効な
大きさで切り出したもの. `to_dict()` は大文字のキーを返す.

| フィールド | 意味 |
|---|---|
| `nr`, `nz`, `nv`, `nsu` | R, Z の格子点数, 磁気面の数, 境界の点数 |
| `mode` | run の mode (0 または 1) |
| `fct_steps`, `fct_converged`, `erreq` | 最後の FCT ループ: ステップ数, `EEQMAX` を満たしたか, 誤差 |
| `raxis`, `zaxis`, `psi_axis` | 磁気軸 [m], 軸上の磁束 |
| `xpoint_status`, `rsep`, `zsep`, `psi_sep` | X 点: 正なら見つかった. それ以外は理由 (下記). 位置 [m]. セパラトリクスの磁束 |
| `ip`, `ip_target`, `rbt` | 計算された電流 [MA], `TCUR` [MA], R B_t [T m] |
| `beta_t`, `beta_s`, `beta_j`, `li` | トロイダルベータ [%], beta* [%], beta_J, li |
| `q_axis`, `q_surf`, `q95`, `qqj` | 軸上, 表面, 95 % の q, q_J |
| `rmaj`, `rpla`, `elip`, `trig`, `el95`, `volume` | 結果の形状と体積 |
| `cvac` | コイル群 0..18 の電流 |
| `rg`, `zg` | 格子 [m] |
| `profiles` | 磁気面上 (1 = 軸): `psi`, `psit`, `pressure` [Pa], `q`, `f` (R B_t), `vol`, `rminor`, `rcentre`, `kappa`, `delta` |
| `rsu`, `zsu` | プラズマ境界 (閉じていない多角形) |
| `warnings` | 失敗ではないが結果について run が知らせること, 文のリスト (下記) |

`get_psi_rz()` は ψ(R, Z) を `[i_r, i_z]` の numpy 配列で返す.

## 知っておくこと

- **FCT ループは収束するとは限らない.** `equ/example` の二つの例題では, 最後の FCT ループは
  `EEQMAX` = 1e-3 に対し `erreq` 0.2 から 0.6 で `IEQMAX` に達して終わる. プログラムはこれを
  失敗としない. ライブラリも同じ. `fct_converged` を見ること.
- **圧力の単位.** 状態の `pressure` は Pa. `write_geqdsk` がそのまま使う EQU の G-EQDSK 書き出し
  は `pres` と `pprime` を MPa で書く.
- **`ip` と `ip_target` は異なる.** `ip` は計算された平衡の電流 (プログラムは `tcur` と表示する).
  QUEST の mode 1 は目標 0.30 MA に対し 0.31 MA になる.
- **`warnings`** (`Equ.warnings()`, `equ_last_warning`, `to_dict()` の `WARNINGS`). 失敗しなかった
  run でも, 入力が表すものとは別のプラズマを求めていることがある. 次のときに知らせる: `ISEP` が X 点を
  求めているのに見つからない. `ip` が `TCUR` から 2 % を超えて外れる (FCT ループが保つのは安全係数と
  磁束で, 電流ではない). `NSUMAX` が追跡した境界の点数より大きい (境界上のプラズマ電流の和を誤る).
  `IADMAX` が 2 以上で `EADMAX` > 0 (`EADMAX` を満たした回が追跡されない), または当てはめが `EADMAX` を
  満たさない. `fct_converged` = 0 はここでは繰り返さない.
- **X 点が見つからないときの `xpoint_status`:** -1 と -2 は探索が R 方向に領域を出た, -3 は Z 方向に出た,
  -4 は上限の 101 行で止まった, -5 と -6 は見つけた点の磁束が領域内で軸の行を横切らない, -7 はその上の
  `DSEP` の位置に磁気面がない, -8 は探索の始点 (軸から領域の半高さの 1/5) が X 点より外にある.
  -1, -2, -3, -7 の境界は `ISEP` = 0 のもの, -4 と -8 の境界は探索した最後または最初の行で決まり,
  その上の `DSEP` の位置に磁気面がなければ `ISEP` = 0 のものになる. どちらかは `warnings` が示す.
  `rsep` と `zsep` は 0.
