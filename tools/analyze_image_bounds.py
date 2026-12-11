"""找出每張教材圖解真正有內容的範圍，寫入 image_bounds.json。

背景：圖解是從 PDF 頁面依座標裁出來的，有些圖的邊緣殘留裁切虛線、
被切掉一半的標題色塊或隔壁圖的碎片。網站顯示時只顯示這裡算出的範圍，
不修改圖檔（授權未確認）。

做法：把非白色的像素連成一塊一塊，最大的一塊是主圖。碰到圖片邊緣的小塊
（被切掉的碎片）和細長的線（裁切虛線）丟掉，其餘留下，取聯集再留一點邊。

需要 numpy、scipy、Pillow（只有產生資料時需要，網站執行時不需要）。用法：
    uv run --with numpy --with scipy --with pillow python tools/analyze_image_bounds.py
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
WHITE = 236          # 三個色版都高於這個值視為白色背景
EDGE = 3             # 距離邊緣幾個像素內算「碰到邊緣」
PAD = 0.03           # 裁切後四周留白（佔寬或高的比例）


def bounds(path):
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)
    h, w, _ = rgb.shape
    ink = rgb.min(axis=2) < WHITE
    if ink.sum() < 50:
        return None
    total = ink.sum()
    # 先拿掉貼著邊緣、被切到的色塊（例如「常常」上方的藍色弧形）。從邊緣往內擴張
    # 「和邊緣同顏色」的區域；它可能和標題色塊相連，所以只拿掉同色的部分。
    border = np.zeros_like(ink)
    border[:EDGE, :] = border[-EDGE:, :] = True
    border[:, :EDGE] = border[:, -EDGE:] = True
    seeds_all, seed_count = ndimage.label(ink & border)
    for seed_label in range(1, seed_count + 1):
        seed = seeds_all == seed_label
        color = rgb[seed].mean(axis=0)
        similar = ink & (np.abs(rgb - color).sum(axis=2) < 60)
        region_labels, _ = ndimage.label(similar)
        hit = np.unique(region_labels[seed & similar])
        region = np.isin(region_labels, hit[hit > 0])
        if not region.any():
            continue
        rows, cols = np.where(region)
        # 貼著邊緣的薄片：垂直於那條邊的厚度不到 20%（人物被切到的身體會更厚，不會被誤刪）
        thin_band = ((rows.min() <= EDGE or rows.max() >= h - 1 - EDGE) and np.ptp(rows) < h * 0.2) or \
                    ((cols.min() <= EDGE or cols.max() >= w - 1 - EDGE) and np.ptp(cols) < w * 0.2)
        halo = ndimage.binary_dilation(region, iterations=3)
        # 標題色塊裡面有深色的字，即使貼著邊緣也要保留；被切到的碎片沒有字
        if (halo & (rgb.max(axis=2) < 110)).sum() > 30:
            continue
        if region.sum() < total * 0.1 or (thin_band and region.sum() < total * 0.25):
            ink &= ~halo  # 連同色塊邊緣的抗鋸齒細線
    removed = (rgb.min(axis=2) < WHITE) & ~ink
    grown = ndimage.binary_dilation(ink, iterations=2)
    labels, count = ndimage.label(grown)
    areas = ndimage.sum(ink, labels, index=range(1, count + 1))
    slices = ndimage.find_objects(labels)
    biggest = max(areas)
    keep = []
    kept_labels = []
    for label, (area, (ys, xs)) in enumerate(zip(areas, slices), start=1):
        bw, bh = xs.stop - xs.start, ys.stop - ys.start
        touches = xs.start <= EDGE or ys.start <= EDGE or xs.stop >= w - EDGE or ys.stop >= h - EDGE
        thin = bw < w * 0.025 or bh < h * 0.025
        if area < biggest * 0.004:
            continue                      # 雜點
        if thin and area < biggest * 0.05:
            continue                      # 裁切虛線、細線
        if touches and area < biggest * 0.12:
            continue                      # 被切到一半的碎片
        keep.append((xs.start, ys.start, xs.stop, ys.stop))
        kept_labels.append(label)
    x0 = min(k[0] for k in keep); y0 = min(k[1] for k in keep)
    x1 = max(k[2] for k in keep); y1 = max(k[3] for k in keep)
    # 四周留白，但不能把丟掉的碎片又包回來：留白只延伸到碎片之前。
    dropped = (ink & ~np.isin(labels, kept_labels)) | removed
    pad_x, pad_y = round(w * PAD), round(h * PAD)
    band_rows, band_cols = dropped[:, x0:x1], dropped[y0:y1, :]
    top = next((d for d in range(1, pad_y + 1) if y0 - d < 0 or band_rows[y0 - d].any()), pad_y + 1) - 1
    bottom = next((d for d in range(pad_y) if y1 + d >= h or band_rows[y1 + d].any()), pad_y)
    left = next((d for d in range(1, pad_x + 1) if x0 - d < 0 or band_cols[:, x0 - d].any()), pad_x + 1) - 1
    right = next((d for d in range(pad_x) if x1 + d >= w or band_cols[:, x1 + d].any()), pad_x)
    x0, y0, x1, y1 = x0 - left, y0 - top, x1 + right, y1 + bottom
    # 碎片和標題上下重疊時（例如「常常」上方的藍色弧形），上下邊緣還會露出一條碎片：
    # 只把上、下邊往內收，最多收 6% 的高度，碰到深色文字就停（不切到字）。
    text = rgb.max(axis=2) < 110
    for _ in range(round(h * 0.06)):
        moved = False
        if dropped[y0, x0:x1].any() and not text[y0, x0:x1].any():
            y0 += 1; moved = True
        if dropped[y1 - 1, x0:x1].any() and not text[y1 - 1, x0:x1].any():
            y1 -= 1; moved = True
        if not moved:
            break
    return [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)]


def main():
    results = {}
    for image in sorted((ROOT / "images").rglob("*.png")):
        found = bounds(image)
        if found and found != [0, 0, 1, 1]:
            results[image.stem] = found
    out = ROOT / "image_bounds.json"
    out.write_text(json.dumps(results, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    trimmed = [1 - (b[2] - b[0]) * (b[3] - b[1]) for b in results.values()]
    print(f"{len(results)} 張圖有裁切；平均裁掉 {sum(trimmed) / len(trimmed):.0%} 的面積")


if __name__ == "__main__":
    main()
