"""找出每支教學影片「手語示範者完整出現」的時間，寫入 video_timing.json。

背景：影片是從整單元的長影片依秒數剪出來的。277 支裡有 272 支開頭 0.3–3.4 秒
示範者還沒出現，接著才淡入。循環播放或重播時，示範者會消失再出現，看起來像在閃。
網站播放時改從這裡算出的 start 開始，不修改影片檔（授權未確認）。

做法：取影片右半邊（示範者的位置）的平均亮度。背景是淺綠色，示範者穿深色衣服，
所以示範者在畫面上時亮度較低。從開頭往後找到亮度降到「示範者在場」水準的第一格。

需要 ffmpeg。用法（在專案根目錄）：
    python tools/analyze_video_timing.py
"""
import json
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FPS = 30
MIN_GAP = 4          # 空場與有人時的亮度差小於這個值，視為整支都有示範者
PRESENT = 0.15       # 開頭：亮度回到「有人」水準的 15% 以內，視為已完整出現
FADE_OUT = 0.08      # 結尾：亮度開始往空場上升（淡出）就停止，門檻較嚴格
MIN_EMPTY_FRAMES = 3  # 空場或淡出少於 3 格（0.1 秒）不處理


def right_half_brightness(video):
    command = [
        "ffmpeg", "-v", "error", "-i", str(video),
        "-vf", "crop=iw/2:ih:iw/2:0,scale=64:36,signalstats,"
               "metadata=print:key=lavfi.signalstats.YAVG:file=-",
        "-f", "null", "-",
    ]
    output = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    return [float(line.split("=", 1)[1]) for line in output.splitlines() if "YAVG=" in line]


def timing(values):
    median = statistics.median(values)
    gap = max(values) - median
    if gap < MIN_GAP:
        return None
    present = median + gap * PRESENT
    first = next((i for i, v in enumerate(values) if v <= present), 0)
    fading = median + gap * FADE_OUT
    last = next((len(values) - 1 - i for i, v in enumerate(reversed(values)) if v <= fading), len(values) - 1)
    result = {}
    if first >= MIN_EMPTY_FRAMES:
        result["start"] = round(first / FPS, 2)
    if len(values) - 1 - last >= MIN_EMPTY_FRAMES:
        result["end"] = round((last + 1) / FPS, 2)
    return result or None


def main():
    results = {}
    for video in sorted((ROOT / "videos").rglob("*.mp4")):
        found = timing(right_half_brightness(video))
        if found:
            results[video.stem] = found
    out = ROOT / "video_timing.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    starts = [item["start"] for item in results.values() if "start" in item]
    print(f"{len(results)} 支影片需要調整；開頭空場 {len(starts)} 支，"
          f"中位數 {statistics.median(starts):.2f} 秒，最長 {max(starts):.2f} 秒")


if __name__ == "__main__":
    main()
