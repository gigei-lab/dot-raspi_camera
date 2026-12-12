"""
リング(色)認識と文字認識の結果を英小文字にして、UART でメインマイコンへ返す

  文字  : Ω,Φ,Ψ → o,p,y                     (letter_recognizer.py)
  リング: 色の価値の総和が 2,1,0 → h,s,u   (ring_recognizer.py)
  何もない → n

カメラ2台(左右)をラズパイにつなぎ、両方をラズパイで認識する(CAMERAS)。
メインマイコンとは UART 1本でつなぎ、メインマイコンが合図('A')を送ってきたら
左右の最新の結果をまとめて2文字 [左, 右] で返す(例: "hn" = 左 h、右 何もない)。
使っていないカメラの位置には '-' を入れる。
認識は合図と関係なく回し続け、合図には待たずに答える。
リングと認識したフレームでは文字を読まない(リングを文字と見間違えないように。ring_recognizer.is_ring)。
リングと言い切れなくても色の付いた的が見えていれば、的の上の文字の検出は捨てる(ring_recognizer.is_target)。
文字の枠の中に色が多い検出も捨てる(文字は白い紙に黒。letter_recognizer.MAX_COLOR_FRAC)。
誤認識で値が揺れないよう、
新しい結果(何もない も含む)が STABLE_FRAMES フレーム続いたときだけ、返す文字を切り替える。
カメラの映像が止まったら(camera.CAPTURE_TIMEOUT_SEC 秒届かなければ)終了する。
固まったまま「何もない」を返し続けないようにするため(自動実行なら systemd が3秒後にやり直す)。
メインマイコン側のプログラム: stamp/src/raspi_camera.cpp (PlatformIO。返す文字を変えたら両方直すこと)

使い方(OpenCV などは ~/myenv に入れてあるので、その python で実行する)
  ~/myenv/bin/python main.py              # 通常
  ~/myenv/bin/python main.py --stream     # ブラウザで映像確認 http://192.168.50.2:5000
  ~/myenv/bin/python main.py --nouart     # メインマイコンをつながずに試す(結果を表示するだけ)
リングの閾値の調整: ring_tune.py (仕様書.md の 2章「リング認識の調整」)

電源を入れたら自動で実行する設定: autostart/install.sh (README.md を参照)
"""
import argparse
import glob
import logging
import os
import signal
import sys
import threading
import time

import cv2
import numpy as np
from gpiozero import LED

import camera
import ring_recognizer
from letter_recognizer import LetterRecognizer

logger = logging.getLogger("main")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    datefmt="%H:%M:%S")

# 使うカメラ。1台だけで試すときは、使わない方をコメントアウトする
#   camera_num: Picamera2 のカメラ番号(どちらが左右になるかは実機で確認すること)
# 2026-12-13: ラズパイを外部電源にしたので、2台に戻した(電源が弱いときは右をコメントアウトする)
CAMERAS = {
    "left": {"camera_num": 0},
    "right": {"camera_num": 1},
}
REPLY_ORDER = ("left", "right")  # メインマイコンに返す順番

UART_PORT = "/dev/ttyAMA0"  # メインマイコンとつなぐシリアルポート
REQUEST = "A"               # メインマイコンから送られてくる合図の文字

NOTHING = "n"       # 何も見えていないときに返す文字
UNUSED = "-"        # 使っていないカメラの位置に入れる文字
STABLE_FRAMES = 3   # 新しい結果がこのフレーム数続いたら、返す文字を切り替える
LED_PIN = 17        # どれかのカメラが何か見つけている間、点灯する
STREAM_PORT = 5000
CLEANUP_TIMEOUT_SEC = 5.0  # 終了時の後片付けを待つ最大時間(止まったカメラは stop() から戻らないことがある)
SPEED_LOG_SEC = 60         # 認識の速さをログに出す間隔

# 省電力: YOLO と OpenCV が使う CPU のコア数(None = 全コア)
# 電源が弱いと、YOLO の負荷で電圧不足になりラズパイが落ちる。そのときは 1 や 2 にして負荷を下げる。
# 1コアだと認識はカメラ1台あたり毎秒約1.5回に下がる(2026-12 実測)。
# ただし 5V 5A でない電源では、1コアでもカメラ2台で落ちた(2026-12 実測)ので、まず電源を直すこと
# 2026-12-13: 外部電源でも、YOLO が動く瞬間に電圧不足になったので 1 にした
# (CPU 1.5GHz と合わせて。2コアにしても認識の速さは同じだった)
CPU_THREADS = 1
# 省電力: カメラ1台あたりの認識回数の上限(回/秒。None = 上限なし)
# 認識の間に休みを入れて、電源が回復する時間をつくる。左右のカメラは交互に、等しい間隔で認識する。
# 例: 1.0 なら左右とも毎秒1回まで(0.5秒ごとに左右どちらかを認識)。
# 返す文字が切り替わるまで STABLE_FRAMES 回かかるので、1.0 だと約3秒遅れる
MAX_RATE = None
# 電圧不足の見張り: ラズパイが電圧不足を知らせたら、認識を UNDERVOLT_PAUSE_SEC 秒休み、
# その後の認識の間隔を2倍にする(最大 UNDERVOLT_MAX_INTERVAL 秒)。負荷をすぐ下げて、電源ごと落ちるのを防ぐ。
# 電圧不足のまま認識を続けると、数秒でラズパイが落ちる(2026-12 実測)
# 電圧不足が UNDERVOLT_RECOVER_SEC 秒出なければ、間隔を半分にして少しずつ元の速さ(MAX_RATE)に戻す。
# MAX_RATE が None のときは、最初に遅くする間隔を UNDERVOLT_FIRST_INTERVAL 秒にする。
# 2026-12-13: 外部電源では電圧不足が出ても落ちず、3秒休み・1秒間隔・30秒で戻す だと遅くなりすぎたので軽くした
UNDERVOLT_PAUSE_SEC = 1.0
UNDERVOLT_FIRST_INTERVAL = 0.3
UNDERVOLT_MAX_INTERVAL = 4.0
UNDERVOLT_RECOVER_SEC = 10.0


class SideState:
    """1台のカメラの最新の結果。認識ループが更新し、UART の受信スレッドが読む"""

    def __init__(self):
        self._lock = threading.Lock()
        self._candidate = None
        self._count = 0
        self._reply = NOTHING

    def update(self, letter_code, ring_code):
        """このフレームの結果を入れる。返す文字が変わったら新しい文字を返す"""
        code = letter_code or ring_code  # リングと認識したフレームでは letter_code は None
        if code == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = code, 1
        # 新しい結果(何もない も含む)が STABLE_FRAMES 続くまでは、前の結果を返し続ける
        if self._count < STABLE_FRAMES:
            return None
        reply = code or NOTHING
        with self._lock:
            changed = reply != self._reply
            self._reply = reply
        return reply if changed else None

    def reply(self):
        with self._lock:
            return self._reply


class UndervoltWatch:
    """ラズパイの電圧不足の知らせ(hwmon rpi_volt の in0_lcrit_alarm)を読む。見つからなければ何もしない"""

    def __init__(self):
        self.path = None
        for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
            try:
                with open(f"{d}/name") as f:
                    if f.read().strip() == "rpi_volt":
                        self.path = f"{d}/in0_lcrit_alarm"
                        break
            except OSError:
                pass
        if self.path is None:
            logger.warning("電圧不足の知らせを読めないので、見張りはしません")

    def now(self):
        """今、電圧不足なら True"""
        if self.path is None:
            return False
        try:
            with open(self.path) as f:
                return f.read().strip() == "1"
        except OSError:
            return False


# ---------------- ブラウザ配信(--stream のときのみ) ----------------
latest_jpeg = None
jpeg_lock = threading.Lock()


def start_stream_server():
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
            if jpeg is not None and jpeg is not sent:  # 新しい画像のときだけ送る(通信と CPU の節約)
                sent = jpeg
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            time.sleep(0.03)

    @app.route("/stream")
    def stream():
        return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")

    threading.Thread(target=lambda: app.run(host="0.0.0.0", port=STREAM_PORT, threaded=True),
                     daemon=True).start()
    logger.info(f"Stream: http://192.168.50.2:{STREAM_PORT}")


def annotate(side, bgr, letter_result, ring_res, reply):
    """確認用の画像: YOLO の検出枠 + リングのサンプル点 + カメラ名と返す文字
    (リングと認識して文字を読まなかったときは letter_result が None)"""
    img = bgr.copy() if letter_result is None else letter_result.plot()
    if ring_res is not None:
        ring_recognizer.draw(img, ring_res)
    cv2.putText(img, f"{side}  reply={reply}", (8, img.shape[0] - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    return img


def close_all(cams, responder, led):
    """カメラ・UART・LED を閉じる。CLEANUP_TIMEOUT_SEC 秒で終わらなければ False を返す
    (止まったカメラは stop() から戻らないことがあり、待ち続けると終了できなくなるため)"""
    def work():
        # 確実に閉じられるものを先に閉じる
        if responder is not None:
            responder.close()
        led.close()
        camera.stop_all(cams)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(CLEANUP_TIMEOUT_SEC)
    return not t.is_alive()


# ---------------- メイン ----------------
def main():
    global latest_jpeg
    ap = argparse.ArgumentParser()
    ap.add_argument("--stream", action="store_true", help="ブラウザで映像を確認する")
    ap.add_argument("--nouart", action="store_true", help="UART を使わず、結果を表示するだけ")
    args = ap.parse_args()

    # 自動実行(systemd)を止めたときも、カメラ・UART・LED を閉じてから終わる(下の except SystemExit)
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))

    states = {side: SideState() for side in CAMERAS}

    def combined_reply():
        """メインマイコンに返す2文字 [左, 右]"""
        return "".join(states[s].reply() if s in states else UNUSED for s in REPLY_ORDER)

    responder = None
    if not args.nouart:
        from uart import UartResponder
        responder = UartResponder(UART_PORT, REQUEST, combined_reply)
        logger.info(f"{UART_PORT} で合図 '{REQUEST}' を待ちます(返す順: {', '.join(REPLY_ORDER)})")

    if CPU_THREADS is not None:
        import torch
        torch.set_num_threads(CPU_THREADS)
        torch.set_num_interop_threads(CPU_THREADS)
        cv2.setNumThreads(CPU_THREADS)
        logger.info(f"省電力: CPU を {CPU_THREADS} コアだけ使います")

    led = LED(LED_PIN)
    letter = LetterRecognizer()
    cams = {side: camera.get_cam(cfg["camera_num"]) for side, cfg in CAMERAS.items()}
    if args.stream:
        start_stream_server()

    # 電力のピークが重ならないよう、YOLO の最初の重い1回をカメラを動かす前に済ませる
    letter.warmup((camera.SIZE[1], camera.SIZE[0], 3))
    camera.start_all(cams)
    logger.info("開始しました。Ctrl+C で終了します")
    exit_code = 0
    # 1台を認識するごとに空ける最小の間隔(左右を交互に、等しい間隔で認識する)
    shot_interval = None if MAX_RATE is None else 1.0 / (MAX_RATE * len(cams))
    if MAX_RATE is not None:
        logger.info(f"省電力: カメラ1台あたり 毎秒 {MAX_RATE} 回までに抑えます")
    undervolt = UndervoltWatch()
    base_interval = shot_interval      # 電圧不足のあと、ここまで速さを戻す
    interval_changed = time.monotonic()  # 最後に電圧不足で遅くした・速さを戻した時刻
    loops, speed_t0 = 0, time.monotonic()
    try:
        while True:
            if undervolt.now():  # 電圧不足: 負荷を止めて休み、その後はゆっくり認識する
                shot_interval = (UNDERVOLT_FIRST_INTERVAL if shot_interval is None
                                 else min(UNDERVOLT_MAX_INTERVAL, 2 * shot_interval))
                logger.warning(f"電圧不足です。{UNDERVOLT_PAUSE_SEC:.0f} 秒休み、その後は "
                               f"{shot_interval:.1f} 秒ごとに認識します(電源を確認してください)")
                time.sleep(UNDERVOLT_PAUSE_SEC)
                interval_changed = time.monotonic()
                loops, speed_t0 = 0, time.monotonic()
                continue
            if (shot_interval != base_interval
                    and time.monotonic() - interval_changed >= UNDERVOLT_RECOVER_SEC):
                # しばらく電圧不足が出ていないので、間隔を半分にして少しずつ元の速さに戻す
                shot_interval /= 2
                if shot_interval < (base_interval or UNDERVOLT_FIRST_INTERVAL) * 0.99:
                    shot_interval = base_interval
                interval_changed = time.monotonic()
                logger.info("電圧不足が出ていないので速さを戻します: "
                            + ("元の速さ" if shot_interval == base_interval
                               else f"{shot_interval:.1f} 秒ごとに認識"))

            loops += 1
            elapsed = time.monotonic() - speed_t0
            if elapsed >= SPEED_LOG_SEC:
                logger.info(f"認識の速さ: カメラ1台あたり 毎秒 {(loops - 1) / elapsed:.1f} 回")
                loops, speed_t0 = 1, time.monotonic()

            views = []
            for side, cam in cams.items():
                shot_t0 = time.monotonic()
                bgr = camera.shot(cam, side)

                # リング(色)の認識
                ring_res = ring_recognizer.analyze(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                ring_code = None if ring_res is None else ring_res["code"]

                # 文字の認識。リングと認識したフレームでは読まない(リングを文字と見間違えないように)。
                # リングと言い切れなくても色の付いた的が見えていれば、的の上の文字の検出は捨てる
                if ring_recognizer.is_ring(ring_res):
                    letter_code, letter_name, letter_conf, letter_result = None, None, 0.0, None
                else:
                    ignore = None
                    if ring_recognizer.is_target(ring_res):
                        ignore = lambda x, y: ring_recognizer.in_target(ring_res, x, y)
                    letter_code, letter_name, letter_conf, letter_result = letter.analyze(bgr, ignore)

                if ring_res is not None:
                    logger.info(f"[{side}] ring  : {ring_recognizer.result_text(ring_res)}")
                if letter_code is not None:
                    logger.info(f"[{side}] letter: {letter_name}[{letter_conf * 100:.1f}%]"
                                f" -> {letter_code}")
                if letter_result is not None:
                    for name, conf, why in letter.rejected:  # 文字ではないとして捨てた検出
                        logger.info(f"[{side}] letter: {name}[{conf * 100:.1f}%] は使わない({why})")

                changed = states[side].update(letter_code, ring_code)
                if changed is not None:
                    logger.info(f"[{side}] 返す文字: '{changed}'  (メインマイコンへ: '{combined_reply()}')")

                if args.stream:
                    views.append(annotate(side, bgr, letter_result, ring_res, states[side].reply()))

                if shot_interval is not None:  # 省電力: 次の認識まで休む
                    rest = shot_interval - (time.monotonic() - shot_t0)
                    if rest > 0:
                        time.sleep(rest)

            led.value = any(s.reply() != NOTHING for s in states.values())

            if args.stream:
                ok, buf = cv2.imencode(".jpg", np.hstack(views))
                if ok:
                    with jpeg_lock:
                        latest_jpeg = buf.tobytes()
    except (KeyboardInterrupt, SystemExit):  # Ctrl+C、または自動実行を止めた(SIGTERM)
        pass
    except camera.CameraCaptureException as e:
        logger.error(f"{e}。終了します")
        exit_code = 1
    except Exception:
        logger.exception("予期しないエラーで終了します")
        exit_code = 1

    if not close_all(cams, responder, led):
        logger.warning(f"後片付けが {CLEANUP_TIMEOUT_SEC:.0f} 秒で終わらないので、打ち切って終了します")
        logging.shutdown()
        os._exit(exit_code)  # 止まったカメラのスレッドが残っていても、すぐに終わる
    logger.info("終了しました")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
