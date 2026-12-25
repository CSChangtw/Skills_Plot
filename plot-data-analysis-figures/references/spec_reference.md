# 指令與規格檔參數

## 目錄
一、子指令｜二、圖面參數｜三、子圖參數｜四、組圖規格檔｜五、輸出檔｜六、常用修改對照

## 一、子指令

| 指令 | 用途 |
|------|------|
| `inspect 檔案 [--goal compare]` | 盤點欄位並推薦圖型。goal：compare、trend、relation、distribution、composition、model、agreement、paired、effect、matrix、mixture、response、probability、priority |
| `candidates 檔案 --types box,strip,raincloud --x … --y … -o cand` | 同一資料畫多張候選圖 |
| `plot 檔案 --type box … -o fig1` | 單圖 |
| `compose spec.json -o fig1 [--palette calm]` | 組圖或依規格重畫；命令列的圖面參數優先於規格檔 |
| `palettes`、`colors 參考圖.png` | 配色預覽、由圖片取主色 |
| `sample 資料夾` | 產生 11 份模擬資料練習 |
| `types`、`journals` | 列出圖型、期刊尺寸 |

檔案格式：CSV（UTF-8、Big5 自動判斷）、TSV、XLSX（`--sheet`）、JSON。每列一筆觀測值的「長格式」最通用。欄名含空格或括號時加引號。

## 二、圖面參數（spec 最外層；命令列把底線改為連字號）

| 鍵 | 值 | 預設 |
|------|------|------|
| `journal` | nature、science、cell、elsevier、report | elsevier |
| `column` | single、onehalf、double | 單圖 single，組圖 double |
| `width_mm`、`height_mm` | 數字 | 依欄寬；高為寬的 0.75 |
| `palette` | okabe、calm、journal、mono，或色碼清單 | okabe |
| `color_map` | {"對照組": "#0072B2"} | 依出現順序 |
| `font_size`、`line_width` | pt | 依期刊、1.2 |
| `legend` | bottom、top、right、none | bottom |
| `box`、`ticks` | true、in／out | 開放式、out |
| `lang` | zh、en（自動文字的語言） | zh |
| `layout` | 子圖代號二維陣列，「.」為空格 | 每列兩張 |
| `width_ratios`、`height_ratios` | 數列 | 等分 |
| `font_file`（`--font`） | 字型檔路徑 | 自動偵測 |

## 三、子圖參數

| 鍵 | 說明 |
|------|------|
| `type`、`data`、`x`、`y`、`group`、`size`、`subject`、`low`、`high`、`label` | 欄位對應，依圖型 |
| `where` | 篩選，例：`` `齡期 (天)` == 28 ``；會列入待確認 |
| `order`、`group_order` | 類別順序，逗號分隔 |
| `error` | sd、sem、ci95、none（bar、line） |
| `error_col` | 資料已彙整成「每組一列平均值」時的誤差欄（bar、line）；須同時填 `interval_label` |
| `test`、`pairs` | welch、mannwhitney；配對圖用 paired_t、wilcoxon；pairs 例 `A:B,A:C`，未填則各組對第一組 |
| `fit` | linear、quadratic |
| `title`、`xlabel`、`ylabel`、`xlim`、`ylim`、`xlog`、`ylog` | 軸與標題 |
| `hline`、`refs` | 水平參考線；forest 與 hist 的垂直參考線 |
| `values`、`digits` | 標數值、小數位 |
| `percent`、`sort`、`hatch`、`direct`、`color`、`color_by_x` | 百分比、排序、網紋、線尾標名、單一顏色、依橫軸分色 |
| `center`、`zscore`、`cmap`、`full`、`method` | 熱圖與相關矩陣 |
| `tolerance`、`loadings`、`bins`、`normal`、`fc`、`alpha`、`top` | parity、pca、hist／density2d、volcano |
| `horizontal`、`threshold`、`top`、`tick_step`（pareto） | 橫式長條、累積門檻（預設 80）、保留前幾名、數值軸刻度間隔（預設自動） |
| `z`、`zlabel`、`zlim`、`elev`、`azim`、`persp` | 三維圖高度欄、軸名、範圍、仰角（預設 24）、方位角（預設 −58）、改用透視投影 |
| `value`、`fill`、`fit`、`levels` | 以顏色表示的數值欄、三角圖整面填色、quadratic 模型、等高線層數 |
| `guide`、`label`、`normalize`、`corner_labels` | 三角圖引導線對象、名稱欄、換算為百分比、三軸名稱 |
| `floor`、`stems`、`ellipsoid` | 底部等高線；三維散佈垂線或曲面殘差線；95% 橢球 |
| `cumulative`、`refs`、`fit`（dist3d） | 累積機率；門檻值（一個）；normal、lognormal，未填為核密度 |
| `interval_label` | 區間或誤差種類，例「95% 信賴區間」；forest 與 `error_col` 必填 |
| `legend`（命令列 `--inside-legend`） | 圖內圖例位置，例 upper_left |
| `compare` | 同名子圖視為比較組，檢查縱軸是否一致 |
| `same_scale` | 確認雷達圖各軸同尺度 |

## 四、組圖規格檔

```json
{
  "journal": "nature", "column": "double", "height_mm": 120,
  "layout": [["a", "a", "b"], ["c", "d", "e"]],
  "height_ratios": [1.2, 1],
  "color_map": {"對照組": "#0072B2", "飛灰20%": "#D55E00", "爐石40%": "#56B4E9"},
  "panels": [
    {"id": "a", "type": "line", "data": "strength.csv", "x": "齡期 (天)", "y": "抗壓強度 (MPa)", "group": "配比", "error": "ci95", "title": "強度發展"},
    {"id": "b", "type": "scatter", "data": "mix.csv", "x": "水膠比", "y": "28天強度 (MPa)", "fit": "linear", "xlabel": "水膠比 (–)"},
    {"id": "c", "type": "bar", "data": "strength.csv", "x": "配比", "y": "抗壓強度 (MPa)", "where": "`齡期 (天)` == 28", "color_by_x": true},
    {"id": "d", "type": "box", "data": "slump.csv", "x": "供料廠", "y": "坍度 (mm)", "color": "#7A7A7A"},
    {"id": "e", "type": "corr", "data": "mix.csv", "y": ["水膠比", "坍度 (mm)", "28天強度 (MPa)"]}
  ]
}
```

`data` 路徑相對於規格檔所在資料夾。子圖 d 指定單一灰色，因為「供料廠」與「配比」是不同類別，沿用同一組顏色會讓讀者誤以為有關。

## 五、輸出檔

| 檔案 | 內容 |
|------|------|
| `fig1.pdf`、`fig1.svg`、`fig1.png` | 圖檔（`--formats pdf,tif --dpi 1000` 可改） |
| `fig1_report.json` | 檢核結果、統計數值、圖說草稿 |
| `fig1_spec.json` | 規格檔，改鍵值後 `compose` 重畫 |
| `fig1_repro.py` | 重現腳本，執行後記憶體中留有 matplotlib `fig` 物件 |

## 六、常用修改對照

| 使用者說 | 改哪裡 |
|------|------|
| 圖例移到右邊 | `legend: right` |
| 字大一點 | `font_size` +0.5～1，不超過期刊上限 |
| 改成黑白 | `palette: mono` |
| 誤差改標準誤 | `error: sem`，並提醒圖說同步更改 |
| 凸顯 A 組 | `color_map` 給 A 重點色，其餘 #B0B0B0 |
| 圖太擠 | 先加高 `height_mm`，再改 double，最後才拆圖；不先縮小字 |
