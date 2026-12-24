# 三角圖、等高線圖與三維圖

本檔方法為本技能延伸，非六項來源工具之原文。

## 一、先判斷需不需要三維

| 使用者的目的 | 建議 | 原因 |
|------|------|------|
| 讀出某條件下的數值、找最佳區 | `contour` | 平面圖可直接讀坐標 |
| 說明曲面有峰、谷、鞍 | `surface` 並列 `contour` | 形狀直觀，但背面被遮 |
| 看三變數是否分群 | `scatter3d`；群集再看 `pca` | 單一視角會讓不同深度的點重疊 |
| 比較多條曲線的演變 | `waterfall3d`；讀值用 `line`、`heatmap` | 前方遮後方 |
| 兩類別 × 一數值 | `heatmap --values`；堅持 3D 才用 `bar3d` | 柱體互相遮擋 |
| 三成分占比 | `ternary` | 三欄合計固定，實際只有兩個自由度，不需三維 |

使用者明說要 3D 時照畫，不反覆勸阻；只附一句限制與可並列的二維圖。

## 二、三角圖 `ternary`

**坐標約定**：`y` 依序為上、左下、右下三成分。

| 成分 | 頂點 | 刻度位置 | 引導線走向 |
|------|------|------|------|
| 第 1 欄 | 上 | 左邊，向上遞增 | 水平線到左邊 |
| 第 2 欄 | 左下 | 底邊，向左遞增 | 平行右邊的線到底邊 |
| 第 3 欄 | 右下 | 右邊，向下遞增 | 平行左邊的線到右邊 |

| 要呈現什麼 | 參數 |
|------|------|
| 各類配比落點 | `--group 系列` |
| 第四個數值（點著色） | `--value "強度 (MPa)"` |
| 第四個數值（整面填色） | `--value … --fill`，線性內插；加 `--fit quadratic` 改用 Scheffé 二次混合模型 |
| 填色上再分類 | `--value … --fill --group …` |
| 指出某一點的三軸坐標 | `--label 編號 --guide T32`，或 `--guide 5`（第 5 列） |
| 原始為 kg/m³ 等用量 | `--normalize`，換算為占三者合計的百分比 |

Scheffé 模型：Y = Σβᵢxᵢ + Σβᵢⱼxᵢxⱼ，共 6 個係數，至少 7 個配比；x 以 0–1 計。只有兩成分變化、第三成分幾乎固定時，三角圖會擠在一條線上，改用 `scatter`。

## 三、等高線 `contour` 與曲面 `surface`

- 欄位：`x`、`y`、`z`；不要求規則格點。至少 4 個不共線的位置。
- `--fit linear`：迴歸平面 z = b₀ + b₁u + b₂v；`surface` 加 `--stems` 以橘線畫出殘差。
- 不加 `fit`：以量測點三角網線性內插，峰值必在量測點上。
- `--fit quadratic`：z = b₀ + b₁u + b₂v + b₃u² + b₄uv + b₅v²，u、v 為標準化後的 x、y；標準化參數、係數、R²、調整 R²、RMSE 寫入報告。至少 7 個位置。
- 只畫在量測點凸包內，空白處代表沒有資料。
- `contour --values` 標等高線數值；`surface --floor` 在底部加等高線。
- 尋找最佳配比時，說明「模型預測最佳值」須以確認試驗驗證。

## 四、三維散佈、主成分、瀑布、長條

| type | 欄位 | 要點 |
|------|------|------|
| `scatter3d` | `x`、`y`、`z`；`group` 或 `value` 擇一；`size` 選用 | `--ellipsoid` 畫各組 95% 橢球；`--stems` 加垂線，幫助判斷點在底面的位置 |
| `pca3d` | `y`＝三欄以上；`group` | 三軸附解釋量 |
| `waterfall3d` | `x`、`y`＝深度軸（數值或類別）、`z` | 同位置多筆取平均；資料皆為正時底面為 0，溫度等可用 `--zlim 20,62` 並於圖說註明 |
| `bar3d` | `x`、`y` 類別、`z` ≥0 | 高度從 0 起；負值改 `heatmap --center 0` |

視角：`--elev 24 --azim -58`。被擋住時先試 azim −130、−40、35，再試 elev 35。同一組圖中要比較的三維圖須用同一視角與同一 `zlim`。

## 五、範例

```
dataplot.run('plot ternary.csv --type ternary --y 水泥,飛灰,爐石粉 --group 系列 --label 編號 --guide T32 -o t1')
dataplot.run('plot ternary.csv --type ternary --y 水泥,飛灰,爐石粉 --value "28天強度 (MPa)" --fill --fit quadratic -o t2')
dataplot.run('plot response.csv --type contour --x 水膠比 --y "砂率 (%)" --z "坍流度 (mm)" --fit quadratic --values -o c1')
dataplot.run('plot response.csv --type surface --x 水膠比 --y "砂率 (%)" --z "坍流度 (mm)" --fit quadratic --floor -o s1')
dataplot.run('plot temperature.csv --type waterfall3d --x "時間 (h)" --y "深度 (m)" --z "溫度 (°C)" --zlim 20,62 -o w1')
```

資料由 `sample` 指令產生，為模擬資料。
