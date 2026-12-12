"""
リング(多重円)認識の閾値を調整するための道具
ring_recognizer.py の判定に使う値を表示し、結果を描いた画像を保存する。

  - 的の候補ごとに、面積・縦横比・楕円との一致度・外側の白の割合と、的とみなさなかった理由
  - 的が見つかったら、リングごとの色・信頼度・不明の割合・補正後の色(RGB)・基準色までの距離
  - --expect で正解の色を渡すと、実物から測った基準色(PALETTE)の候補を出す

使い方(ラズパイで、main/ フォルダの中で実行する)
  ~/myenv/bin/python ring_tune.py --image 画像.jpg          # 静止画で調べる
  ~/myenv/bin/python ring_tune.py --camera 0                # カメラ0 で調べる(Ctrl+C で終了)
  ~/myenv/bin/python ring_tune.py --camera 0 --expect red,red,red,yellow,yellow
        # 内側から順にリングの正解の色を渡し、基準色を測る(的をカメラの前に置いたまま動かす)

  結果の画像は ring_tune.jpg に保存する(VS Code で開けば見られる。カメラのときは1秒ごとに上書き)。
  カメラを使うときは、自動実行を止めておくこと(カメラの取り合いになる)。YOLO は使わない。
"""
import argparse
import sys
import time

import cv2
import numpy as np

import ring_recognizer as rr

OUT = "ring_tune.jpg"
COLOR_NAMES = {"green": "緑", "red": "赤", "black": "黒", "yellow": "黄", "cyan": "水色", "unknown": "不明"}


def report(rgb, bgr, expect=None, measured=None):
    """1枚の画像を調べて表示し、描いた画像を返す"""
    debug = []
    res = rr.analyze(rgb, debug=debug)
    img = bgr.copy()

    ok = [c for c in debug if c["reason"] is None]
    best = max(ok, key=lambda c: c["score"]) if ok else None
    shown = [c for c in sorted(debug, key=lambda c: -c["area"]) if c["area"] >= rr.MIN_AREA / 2][:12]
    print(f"--- 的の候補 {len(debug)} 個(面積の大きい順に最大12個。MIN_AREA の半分より小さいものは省略)")
    for c in shown:
        vals = [f"面積 {c['area']:6.0f}"]
        if "aspect" in c:
            vals.append(f"縦横比 {c['aspect']:4.2f}")
            vals.append(f"楕円との一致 {c['ratio']:4.2f}")
        if "margin" in c:
            vals.append(f"外側の白 {c['margin']:4.2f}")
        if c is best:
            verdict, col = "→ 的として採用", (0, 255, 0)
        elif c["reason"] is None:
            verdict, col = "→ 的の条件は満たすが、ほかの候補の方が的らしい", (0, 255, 255)
        else:
            verdict, col = f"→ 的ではない: {c['reason']}", (0, 0, 255)
        print("  " + "  ".join(vals) + "  " + verdict)
        cv2.drawContours(img, [c["contour"]], -1, col, 1)

    if res is None:
        print("結果: 的が見つかりません")
    else:
        (cx, cy), (w, h), ang = res["ellipse"]
        wr = res["white"]
        print(f"--- 的: 中心 ({cx:.0f}, {cy:.0f})  大きさ {w:.0f}x{h:.0f}px  "
              f"白の基準 RGB({wr[0]:.0f}, {wr[1]:.0f}, {wr[2]:.0f})  色のばらつき {res['spread']:.1f}")
        print(f"  リング  色      信頼度  不明の割合  補正後の色 RGB        基準色までの距離"
              f"(UNKNOWN_DIST={rr.UNKNOWN_DIST}, MIN_CONF={rr.MIN_CONF})")
        for k in range(rr.N_RINGS):
            r, g, b = res["ring_rgb"][k]
            name = res["colors"][k]
            label = f"{k + 1}" + ("(内)" if k == 0 else "(外)" if k == rr.N_RINGS - 1 else "    ")
            print(f"  {label}  {COLOR_NAMES.get(name, name):4s}  {res['conf'][k]:5.2f}   "
                  f"{res['unknown_frac'][k]:5.2f}       ({r:3.0f}, {g:3.0f}, {b:3.0f})       {res['dist'][k]:5.1f}")
        print(f"結果: {rr.result_text(res)}   リングとみなす(文字を読まない): {rr.is_ring(res)}")
        rr.draw(img, res)

        if expect is not None and measured is not None:
            for k, name in enumerate(expect):
                measured.setdefault(name, []).append(res["ring_rgb"][k])
            n = len(measured[expect[0]]) // expect.count(expect[0])  # 測ったフレーム数
            print(f"--- 基準色の候補(これまでの {n} フレームの中央値)。ring_recognizer.py の PALETTE に書き写す")
            for name, vals in measured.items():
                r, g, b = np.median(np.array(vals), axis=0)
                now = rr.PALETTE.get(name)
                print(f'    "{name}": ({r:.0f}, {g:.0f}, {b:.0f}),   # 今の値 {now}')
    return img


def run_image(path, expect):
    bgr = cv2.imread(path)
    if bgr is None:
        sys.exit(f"画像を読めません: {path}")
    img = report(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), bgr, expect, {} if expect else None)
    cv2.imwrite(OUT, img)
    print(f"結果の画像を保存しました: {OUT}")


def run_camera(num, expect):
    import camera  # カメラを使うときだけ読み込む
    cam = camera.get_cam(num)
    camera.start_all({"tune": cam})  # main.py と同じく、露出とホワイトバランスを固定する
    measured = {} if expect else None
    print("開始しました。Ctrl+C で終了します")
    try:
        while True:
            bgr = camera.shot(cam, f"カメラ{num}")
            print(f"\n===== {time.strftime('%H:%M:%S')}")
            img = report(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), bgr, expect, measured)
            cv2.imwrite(OUT, img)
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        camera.stop_all({"tune": cam})
        print(f"終了しました(最後の画像: {OUT})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="リング認識の閾値を調整するための道具")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--image", help="静止画で調べる")
    src.add_argument("--camera", type=int, help="このカメラ番号で調べる(0 = 左、1 = 右)")
    ap.add_argument("--expect", help="リングの正解の色を内側から順にカンマ区切りで(例: red,red,red,yellow,yellow)。"
                    "基準色(PALETTE)の候補を測る")
    a = ap.parse_args()
    expect = None
    if a.expect:
        expect = [s.strip() for s in a.expect.split(",")]
        bad = [s for s in expect if s not in rr.PALETTE]
        if len(expect) != rr.N_RINGS or bad:
            sys.exit(f"--expect には {rr.N_RINGS} 個の色を {', '.join(rr.PALETTE)} から選んで書く"
                     + (f"(知らない色: {', '.join(bad)})" if bad else ""))
    if a.image:
        run_image(a.image, expect)
    else:
        run_camera(a.camera, expect)
