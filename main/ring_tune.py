"""
リング(多重円)認識の閾値を調整するための道具
ring_recognizer.py の判定に使う値を表示し、結果を描いた画像を保存する。

  - 的の候補ごとに、面積・縦横比・楕円との一致度・外側の白の割合と、的とみなさなかった理由
    (楕円の形でない候補は、扇形の的として調べた値 = 弧の見えている割合・向きの変化・内側の埋まり方も出す)
  - 的が見つかったら、リングごとの色・信頼度・不明の割合・補正後の色(RGB)・基準色までの距離
  - --expect で正解の色を渡すと、実物から測った基準色(PALETTE)の候補を出す
  - --stream を付けると、ブラウザで映像を見ながら調べられる(左: 認識結果、右: 白とみなした部分)

使い方(ラズパイで、main/ フォルダの中で実行する)
  ~/myenv/bin/python ring_tune.py --camera 0 --stream       # カメラ0 の映像をブラウザで見ながら調べる
                                                            #   → Windows のブラウザで http://192.168.50.2:5000
  ~/myenv/bin/python ring_tune.py --camera 0                # 画面なしで調べる(ring_tune.jpg に1秒ごとに保存)
  ~/myenv/bin/python ring_tune.py --image 画像.jpg          # 静止画で調べる(--stream も使える)
  ~/myenv/bin/python ring_tune.py --camera 0 --stream --expect red,red,red,yellow,yellow
        # 内側から順にリングの正解の色を渡し、基準色を測る(的をカメラの前に置いたまま動かす)

  文字の結果はターミナルに1秒ごとに出す。Ctrl+C で終了。
  カメラを使うときは、自動実行を止めておくこと(カメラの取り合いになる)。YOLO は使わない。
"""
import argparse
import logging
import sys
import threading
import time

import cv2
import numpy as np

import ring_recognizer as rr

OUT = "ring_tune.jpg"
STREAM_PORT = 5000
PRINT_SEC = 1.0  # ターミナルに結果を出す間隔
COLOR_NAMES = {"green": "緑", "red": "赤", "black": "黒", "yellow": "黄", "cyan": "水色", "unknown": "不明"}

# 候補を外した理由の、映像に書く短い言葉(画像には日本語を書けないため)
REASON_LABELS = (("小さい", "small"), ("大きすぎる", "too big"), ("細長い", "aspect"),
                 ("楕円の形でない", "not ellipse"), ("外側が白くない", "no white margin"))


# ---------------- 調べる ----------------
def examine(rgb):
    """的を探してリングの色を読む。結果と、候補ごとの値(debug)、採用した候補を返す"""
    debug = []
    res = rr.analyze(rgb, debug=debug)
    ok = [c for c in debug if c["reason"] is None]
    best = max(ok, key=lambda c: c["score"]) if ok else None
    area_min = rr.min_area(*rgb.shape[:2])
    shown = [c for c in sorted(debug, key=lambda c: -c["area"]) if c["area"] >= area_min / 2][:12]
    return res, shown, best


def verdict(c, best):
    """候補の判定(日本語、映像用の短い言葉、線の色 BGR)"""
    if c is best:
        return "→ 的として採用", "TARGET", (0, 255, 0)
    if c["reason"] is None:
        return "→ 的の条件は満たすが、ほかの候補の方が的らしい", "ok(2nd)", (0, 255, 255)
    label = next((en for ja, en in REASON_LABELS if c["reason"].startswith(ja)), "x")
    return f"→ 的ではない: {c['reason']}", label, (0, 0, 255)


# ---------------- ターミナルへの表示 ----------------
def print_report(res, shown, best):
    print(f"--- 的の候補(面積の大きい順に最大12個。MIN_AREA の半分より小さいものは省略)")
    for c in shown:
        vals = [f"面積 {c['area']:6.0f}"]
        if "aspect" in c:
            vals.append(f"縦横比 {c['aspect']:4.2f}")
            vals.append(f"楕円との一致 {c['ratio']:4.2f}")
            vals.append(f"外周に沿う {c['on_ell']:4.2f}")
        if "cover" in c:  # 扇形の的として調べたとき
            vals.append(f"[扇形] 弧 {c['cover']:4.2f} 向き {c['turn']:4.2f}"
                        + (f" 内側 {c['fill']:4.2f}" if "fill" in c else ""))
        if "margin" in c:
            vals.append(f"外側の白 {c['margin']:4.2f}")
        print("  " + "  ".join(vals) + "  " + verdict(c, best)[0])

    if res is None:
        print("結果: 的が見つかりません")
        return
    (cx, cy), (w, h), ang = res["ellipse"]
    wr = res["white"]
    shape = "全体" if res["cover"] >= 1 else f"扇形(外周の {res['cover']:.0%} が見える)"
    print(f"--- 的({shape}): 中心 ({cx:.0f}, {cy:.0f})  大きさ {w:.0f}x{h:.0f}px  "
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


def measure(res, expect, measured, show):
    """--expect: リングごとの補正後の色を貯め、基準色の候補(中央値)を出す"""
    if res is None:
        return
    for k, name in enumerate(expect):
        measured.setdefault(name, []).append(res["ring_rgb"][k])
    if not show:
        return
    n = len(measured[expect[0]]) // expect.count(expect[0])  # 測ったフレーム数
    print(f"--- 基準色の候補(これまでの {n} フレームの中央値)。ring_recognizer.py の PALETTE に書き写す")
    for name, vals in measured.items():
        r, g, b = np.median(np.array(vals), axis=0)
        print(f'    "{name}": ({r:.0f}, {g:.0f}, {b:.0f}),   # 今の値 {rr.PALETTE.get(name)}')


# ---------------- 映像に描く ----------------
def put(img, text, org, color=(255, 255, 255), scale=0.5):
    """背景を黒く塗った文字"""
    rr.put_text(img, text, org, color, scale)


def render(rgb, bgr, res, shown, best):
    """左: 認識結果(候補の輪郭・サンプル点・リングごとの値)、右: 白とみなした部分"""
    left = bgr.copy()
    right = cv2.cvtColor(rr.white_mask(rgb) * 255, cv2.COLOR_GRAY2BGR)
    for c in shown:
        _, label, col = verdict(c, best)
        for img in (left, right):
            cv2.drawContours(img, [c["contour"]], -1, col, 2 if c is best else 1)
        x, y, _, _ = cv2.boundingRect(c["contour"])
        put(right, label, (x, max(y - 4, 12)), col, 0.45)

    if res is None:
        put(left, "no target", (8, 24), (0, 0, 255), 0.6)
    else:
        rr.draw(left, res)  # 上に「色の並び・総和・送信する文字」
        y = 48
        for k in range(rr.N_RINGS):
            name = res["colors"][k]
            # 文字の色はリングの色(黒は縁取りと区別できないので明るい灰色、不明は灰色)
            col = (200, 200, 200) if name == "black" else rr.DRAW_BGR.get(name, (128, 128, 128))
            put(left, f"ring{k + 1}: {name[:4]:4s} conf {res['conf'][k]:.2f}  "
                f"unk {res['unknown_frac'][k]:.2f}  dist {res['dist'][k]:4.1f}", (8, y), col, 0.45)
            y += 18
        shape = "" if res["cover"] >= 1 else f"  partial(arc {res['cover']:.2f})"
        put(left, f"is_ring={rr.is_ring(res)}  spread {res['spread']:.1f}{shape}", (8, y), (255, 255, 255), 0.45)
    put(left, "result", (8, left.shape[0] - 10))
    l_thr, c_max = rr.white_thresholds(cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0])
    put(right, f"white mask (L>{l_thr:.0f}, chroma<{c_max:.1f})", (8, right.shape[0] - 10))
    return np.hstack([left, right])


# ---------------- ブラウザ配信(--stream のときのみ) ----------------
latest_jpeg = None
jpeg_lock = threading.Lock()


def publish(img):
    global latest_jpeg
    ok, buf = cv2.imencode(".jpg", img)
    if ok:
        with jpeg_lock:
            latest_jpeg = buf.tobytes()


def start_stream_server(port):
    from flask import Flask, Response

    app = Flask(__name__)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    @app.route("/")
    def index():
        return '<img src="/stream" style="max-width:100%">'

    def generate():
        sent = None
        while True:
            with jpeg_lock:
                jpeg = latest_jpeg
            if jpeg is not None and jpeg is not sent:  # 新しい画像のときだけ送る
                sent = jpeg
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            time.sleep(0.05)

    @app.route("/stream")
    def stream():
        return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")

    threading.Thread(target=lambda: app.run(host="0.0.0.0", port=port, threaded=True),
                     daemon=True).start()
    print(f"ブラウザで見る: http://192.168.50.2:{port}  (Ctrl+C で終了)")


# ---------------- 実行部 ----------------
def run_image(path, expect, stream, port):
    bgr = cv2.imread(path)
    if bgr is None:
        sys.exit(f"画像を読めません: {path}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    res, shown, best = examine(rgb)
    print_report(res, shown, best)
    if expect:
        measure(res, expect, {}, show=True)
    view = render(rgb, bgr, res, shown, best)
    cv2.imwrite(OUT, view)
    print(f"結果の画像を保存しました: {OUT}")
    if stream:
        publish(view)
        start_stream_server(port)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


def run_camera(num, expect, stream, port):
    import camera  # カメラを使うときだけ読み込む
    cam = camera.get_cam(num)
    camera.start_all({"tune": cam})  # main.py と同じく、露出とホワイトバランスを固定する
    if stream:
        start_stream_server(port)
    measured = {} if expect else None
    print("開始しました。Ctrl+C で終了します")
    last_print = 0.0
    try:
        while True:
            bgr = camera.shot(cam, f"カメラ{num}")
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            res, shown, best = examine(rgb)
            now = time.monotonic()
            show = now - last_print >= PRINT_SEC
            if show:
                last_print = now
                print(f"\n===== {time.strftime('%H:%M:%S')}")
                print_report(res, shown, best)
            if expect:
                measure(res, expect, measured, show)
            if stream or show:
                view = render(rgb, bgr, res, shown, best)
                if stream:
                    publish(view)
                if show:
                    cv2.imwrite(OUT, view)
            if not stream:
                time.sleep(PRINT_SEC)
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
    ap.add_argument("--stream", action="store_true",
                    help=f"ブラウザで映像を見ながら調べる(http://192.168.50.2:{STREAM_PORT})")
    ap.add_argument("--port", type=int, default=STREAM_PORT, help="--stream のポート番号")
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
        run_image(a.image, expect, a.stream, a.port)
    else:
        run_camera(a.camera, expect, a.stream, a.port)
