"""カニロボコン走行プログラムの簡易2Dシミュレーター（PC の CPython 3.12、標準ライブラリだけ）。

kanirobo_main_01.py を改変せずに読み込み、偽の machine・time モジュールを差し込んで
run_course() をそのまま動かす。機体は左右の脚を差動二輪で近似し、センサー7個で床の白黒を読む。

使い方の例（リポジトリのルートで）:
    .venv/Scripts/python tools/sim/sim.py
    .venv/Scripts/python tools/sim/sim.py --course left
    .venv/Scripts/python tools/sim/sim.py --set TURN_90_MS=900 --set EXIT_EXTRA_MS=300
    .venv/Scripts/python tools/sim/sim.py --batch 20
詳しくは tools/sim/README.md。
"""

import argparse
import ast
import importlib.util
import math
import os
import random
import sys
import time as real_time
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import course as C  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
DEFAULT_PROGRAM = os.path.join(REPO, "kanirobo_main_01.py")

# 段階（run_course の state）ごとの軌跡の色と日本語名
STATE_STYLE = {
    "init": ("#999999", "起動（サーボ初期化）"),
    "home_pause": ("#999999", "起動の待機"),
    "outbound": ("#1e90ff", "① 往路（ライントレース）"),
    "deploy_pause": ("#ff00ff", "② 設置の待機"),
    "seek_black": ("#ff8c00", "② 全黒まで直進"),
    "reset_pause": ("#b8860b", "② サーボを戻す待機"),
    "turn_in": ("#ffd700", "② 入口の旋回"),
    "collect": ("#00c853", "② 惑星面の縁をたどる"),
    "cross_line": ("#00e5ff", "② 白線を渡る"),
    "cross_extra": ("#80deea", "② 渡った後の追加直進"),
    "exit_extra": ("#80deea", "② 曲がる前の追加直進"),
    "turn_out": ("#ff5252", "② 出口の旋回"),
    "return": ("#d500f9", "③ 帰路"),
}


class SimStop(BaseException):
    """シミュレーションを打ち切る（走行プログラムの except Exception に捕まらないよう BaseException）。"""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ---------------- 偽の machine / time ----------------

CURRENT = None   # 今動かしている World


class FakePin:
    OUT = 1
    IN = 0
    PULL_UP = 2
    PULL_DOWN = 3

    def __init__(self, ident, mode=None, value=0, **_kw):
        self.ident = ident
        self.v = value
        w = CURRENT
        if w is not None:
            w.pins[ident] = self

    def value(self, v=None):
        if v is None:
            w = CURRENT
            if w is not None and self.ident in w.sensor_index:
                return w.read_sensor(w.sensor_index[self.ident])
            return self.v
        self.v = v
        return None

    def on(self):
        self.v = 1

    def off(self):
        self.v = 0

    def toggle(self):
        self.v = 1 - self.v


class FakePWM:
    def __init__(self, pin, freq=0, duty_u16=0, **_kw):
        self.ident = pin.ident if isinstance(pin, FakePin) else pin
        self.freq_v = freq
        self.d = duty_u16
        self.ns = None
        w = CURRENT
        if w is not None:
            w.pwms[self.ident] = self

    def duty_u16(self, v=None):
        if v is None:
            return self.d
        self.d = int(v)
        return None

    def duty_ns(self, v=None):
        if v is None:
            return self.ns
        self.ns = int(v)
        w = CURRENT
        if w is not None:
            w.on_servo(self.ident, self.ns)
        return None

    def freq(self, v=None):
        if v is None:
            return self.freq_v
        self.freq_v = v
        return None

    def deinit(self):
        self.d = 0


def _ticks_ms():
    return CURRENT.t if CURRENT is not None else 0


def _ticks_add(a, b):
    return a + b


def _ticks_diff(a, b):
    return a - b


def _sleep_ms(ms):
    if CURRENT is not None:
        CURRENT.advance(int(ms))


def _sleep(s):
    _sleep_ms(int(s * 1000))


def make_fake_modules():
    machine = types.ModuleType("machine")
    machine.Pin = FakePin
    machine.PWM = FakePWM
    t = types.ModuleType("time")
    t.ticks_ms = _ticks_ms
    t.ticks_add = _ticks_add
    t.ticks_diff = _ticks_diff
    t.sleep_ms = _sleep_ms
    t.sleep = _sleep
    t.ticks_us = lambda: _ticks_ms() * 1000
    t.time = real_time.time
    return machine, t


def parse_value(text):
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text


def load_program(path, overrides):
    """走行プログラムを偽モジュールで import し、設定値を上書きする。"""
    machine, fake_time = make_fake_modules()
    saved = {k: sys.modules.get(k) for k in ("machine", "time")}
    sys.modules["machine"] = machine
    sys.modules["time"] = fake_time
    try:
        spec = importlib.util.spec_from_file_location("kanirobo_prog", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        # 標準ライブラリが本物の time を使えるように戻す（プログラム側は import 時に関数を取り込み済み）
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    for name, value in overrides.items():
        if not hasattr(mod, name):
            raise SystemExit("--set: プログラムに %s という設定値がありません" % name)
        setattr(mod, name, value)
    if overrides:
        fix_defaults(mod, path, overrides)
    return mod


def fix_defaults(mod, path, overrides):
    """関数の既定引数に焼き込まれた設定値（drive の inner=STEER_INNER_PERCENT など）も上書きする。"""
    with open(path, encoding="utf-8-sig") as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        fn = getattr(mod, node.name, None)
        if fn is None or not hasattr(fn, "__defaults__"):
            continue
        if fn.__defaults__ and node.args.defaults:
            vals = list(fn.__defaults__)
            for i, d in enumerate(node.args.defaults):
                if isinstance(d, ast.Name) and d.id in overrides:
                    vals[i] = overrides[d.id]
            fn.__defaults__ = tuple(vals)
        if fn.__kwdefaults__:
            for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults):
                if isinstance(d, ast.Name) and d.id in overrides:
                    fn.__kwdefaults__[a.arg] = overrides[d.id]


# ---------------- 機体モデルと世界 ----------------

class Params:
    """機体・コース・スタートの条件。"""

    def __init__(self, **kw):
        self.vmax = 8.0           # デューティ100%での脚の前進速度 (cm/s)
        self.stall = 0.6          # これ未満のデューティでは脚が止まる
        self.tread = "auto"       # 左右の脚の間隔 (cm)。"auto" は TURN_90_MS で90°回るように決める
        self.turn_error = 0.0     # 旋回の誤差 (%)。正なら回りすぎる
        self.sensor_ahead = 12.0  # 回転中心からセンサー列までの前方距離 (cm)
        self.sensor_pitch = 3.2   # センサーの間隔 (cm)
        self.lr_bias = 0.0        # 右の脚が左より速い割合 (%)
        self.speed_noise = 0.0    # 左右の脚の速さのばらつき（標準偏差 %、走行ごとに1回決める）
        self.heading_noise = 0.0  # 向きのふらつき（度/√秒）
        self.seed = 1
        self.course = "right"
        self.start_line = "outer"
        self.start_dx = 0.0       # スタートの横ずれ (cm、+x＝右が正)
        self.start_y = 10.0       # スタートの機体中心の y (cm)
        self.start_angle = 0.0    # 向きのずれ（度、時計回り＝右向きが正）
        self.blue = "black"       # 青帯をセンサーがどう読むか
        self.background = "white"  # 背景の絵をセンサーがどう読むか
        self.time_limit = 180.0   # 打ち切り (s)
        self.stop_at_home = True  # 新潟駅ゾーンに戻ったら止める
        self.trace = 0.0          # この秒数ごとに位置とセンサーをログに出す（0で出さない）
        self.offfield_margin = 30.0
        for k, v in kw.items():
            if not hasattr(self, k):
                raise KeyError(k)
            setattr(self, k, v)

    def copy(self, **kw):
        p = Params()
        p.__dict__.update(self.__dict__)
        for k, v in kw.items():
            setattr(p, k, v)
        return p


def duty_to_factor(d, stall):
    """デューティ（0〜1）を最高速度に対する割合に直す。"""
    if d < stall:
        return 0.0
    return min(1.0, (d - stall) / (1.0 - stall))


class World:
    def __init__(self, mod, params):
        self.k = mod
        self.p = params
        self.t = 0
        self.pins = {}
        self.pwms = {}
        self.sensor_index = {}
        self.rng = random.Random(params.seed)
        self.x = self.y = self.th = 0.0
        self.gain = (1.0, 1.0)
        self.tread = 10.0
        self.state = "init"
        self.events = []
        self.traj = []
        self.servo_angle = {}
        self.deployed = False
        self.flags = {}
        self.result = {}
        self.limit_ms = int(params.time_limit * 1000)

    # --- 時間を進める ---
    def advance(self, ms):
        st = self.current_state()
        if st != self.state:
            self.log("段階 %s → %s（%s）" % (self.state, st, STATE_STYLE.get(st, ("", st))[1]), sensors=True)
            self.state = st
            self.traj.append((self.t, self.x, self.y, self.th, st))
        remain = ms
        while remain > 0:
            dt = min(remain, 10)
            self.integrate(dt)
            self.t += dt
            remain -= dt
            self.check()
            tr = int(self.p.trace * 1000)
            if tr and self.t % tr == 0:
                self.log("（経過）段階 %s" % self.state, sensors=True)
        if self.t >= self.limit_ms:
            raise SimStop("時間切れ（%.0f 秒で打ち切り）" % (self.limit_ms / 1000))

    def current_state(self):
        f = sys._getframe(1)
        while f is not None:
            if f.f_code.co_name == "run_course" and f.f_globals is self.k.__dict__:
                return f.f_locals.get("state", "init")
            f = f.f_back
        return self.state

    # --- モーター ---
    def wheel_duty(self, i):
        """左(0)・右(1)の脚の符号付きデューティ（機体の前進が正、0〜1）。"""
        k = self.k
        first, second = k.MOTOR_PINS[i]
        sign = k.FORWARD_SIGN[i]
        pa = self.pwms.get(first)
        a = pa.d / 65535 if pa else 0.0
        if k.MOTOR_MODE == "in":
            pb = self.pwms.get(second)
            b = pb.d / 65535 if pb else 0.0
            return (a - b) * sign
        ph = self.pins.get(second)
        direction = 1 if (ph is not None and ph.v) else -1
        return a * direction * sign

    def wheel_speeds(self):
        out = []
        for i in (0, 1):
            d = self.wheel_duty(i)
            v = self.p.vmax * duty_to_factor(abs(d), self.p.stall) * self.gain[i]
            out.append(math.copysign(v, d) if d else 0.0)
        return out

    def integrate(self, dt_ms):
        vl, vr = self.wheel_speeds()
        dt = dt_ms / 1000.0
        v = (vl + vr) / 2
        w = (vr - vl) / self.tread * (1 + self.p.turn_error / 100.0)
        if self.p.heading_noise:
            w += math.radians(self.rng.gauss(0, self.p.heading_noise)) / math.sqrt(dt)
        if abs(w) < 1e-9:
            self.x += v * dt * math.cos(self.th)
            self.y += v * dt * math.sin(self.th)
        else:
            th2 = self.th + w * dt
            r = v / w
            self.x += r * (math.sin(th2) - math.sin(self.th))
            self.y -= r * (math.cos(th2) - math.cos(self.th))
            self.th = th2
        if self.traj:
            _, px, py, pth, _ = self.traj[-1]
            if math.hypot(self.x - px, self.y - py) > 0.5 or abs(self.th - pth) > math.radians(5):
                self.traj.append((self.t + dt_ms, self.x, self.y, self.th, self.state))
        else:
            self.traj.append((self.t, self.x, self.y, self.th, self.state))

    # --- センサー ---
    def sensor_points(self):
        p = self.p
        fx, fy = math.cos(self.th), math.sin(self.th)
        lx, ly = -fy, fx
        n = len(self.k.SENSOR_PINS)
        cx = self.x + p.sensor_ahead * fx
        cy = self.y + p.sensor_ahead * fy
        mid = (n - 1) / 2
        # 左端（0番）が機体の左側
        return [(cx + (mid - i) * p.sensor_pitch * lx, cy + (mid - i) * p.sensor_pitch * ly) for i in range(n)]

    def is_white(self, x, y):
        c = C.floor_color(x, y)
        if c == C.WHITE:
            return True
        if c == C.BLACK:
            return False
        if c == C.BLUE:
            return self.p.blue == "white"
        return self.p.background == "white"

    def read_sensor(self, i):
        x, y = self.sensor_points()[i]
        level = self.k.WHITE_LEVEL[i]
        return level if self.is_white(x, y) else 1 - level

    def sensor_text(self):
        return "".join("白" if self.is_white(x, y) else "黒" for x, y in self.sensor_points())

    # --- サーボ ---
    def on_servo(self, pin, ns):
        k = self.k
        if pin not in k.SERVO_PINS:
            return
        i = k.SERVO_PINS.index(pin)
        us = ns / 1000.0
        angle = (us - k.SERVO_MIN_US[i]) * 180.0 / (k.SERVO_MAX_US[i] - k.SERVO_MIN_US[i])
        self.servo_angle[i] = angle
        self.log("サーボ GP%d → %.0f°" % (pin, angle))
        deployed = any(abs(a - k.SERVO_HOME[j]) > 10 for j, a in self.servo_angle.items())
        if deployed and not self.deployed:
            in_space = self.y >= C.SPACE_BOTTOM
            planet = C.in_planet(self.x, self.y)
            self.result.setdefault("drop", (self.t, self.x, self.y, in_space, planet))
            self.log("★ たまごを落とす（設置）：%s、惑星面%s" % (
                "宇宙ゾーン内" if in_space else "宇宙ゾーンの外（%s）" % C.zone_name(self.y),
                "の上" if planet else "の外"))
        self.deployed = deployed

    # --- 判定 ---
    def check(self):
        f = self.flags
        x, y = self.x, self.y
        if y > C.STATION_TOP and "leave_station" not in f:
            f["leave_station"] = self.t
            self.log("新潟駅ゾーンを出た")
        if y > C.BANDAI_TOP and "pass_bandai" not in f:
            f["pass_bandai"] = self.t
            self.log("万代橋ゾーンを抜けた")
        if y >= C.SPACE_BOTTOM and "space" not in f:
            f["space"] = self.t
            self.log("宇宙ゾーンに入った")
        if C.in_planet(x, y) and "planet" not in f:
            f["planet"] = self.t
            self.log("惑星面に入った（機体中心）")
        bg = C.floor_color(x, y) == C.BACKGROUND
        if bg != f.get("on_bg", False):
            f["on_bg"] = bg
            if bg:
                f.setdefault("bg_first", (self.t, x, y))
                f["bg_count"] = f.get("bg_count", 0) + 1
                self.log("機体中心がコースの外（背景）に出た")
            else:
                self.log("機体中心が走行エリアに戻った")
        if bg:
            f["bg_ms"] = f.get("bg_ms", 0) + 10
        if "space" in f and y <= C.STATION_TOP and 0 <= x <= C.SIZE and "home" not in f:
            f["home"] = self.t
            self.log("◎ 新潟駅ゾーンに戻った")
            if self.p.stop_at_home:
                raise SimStop("新潟駅ゾーンに戻ったので終了")
        m = self.p.offfield_margin
        if not (-m <= x <= C.SIZE + m and -m <= y <= C.SIZE + m):
            raise SimStop("コースから %.0f cm 以上離れたので終了" % m)

    def log(self, text, sensors=False):
        s = "%7.2fs  (%6.1f, %6.1f) 向き%4.0f°  %-6s %s" % (
            self.t / 1000, self.x, self.y, heading_deg(self.th), C.zone_name(self.y)[:6], text)
        if sensors:
            s += "  センサー[%s]" % self.sensor_text()
        self.events.append(s)


def heading_deg(th):
    """コース上の向き（北＝上を0°、時計回り）。"""
    return (90 - math.degrees(th)) % 360


# ---------------- 実行 ----------------

def calibrate_tread(mod, params):
    """その場旋回（SPIN_PERCENT、一押し・断続運転込み）で TURN_90_MS の間に90°回る脚の間隔を求める。"""
    global CURRENT
    w = World(mod, params)
    CURRENT = w
    try:
        motors = [mod.Motor(p, s) for p, s in zip(mod.MOTOR_PINS, mod.FORWARD_SIGN)]
        mod.spin(motors, 1)
        dist = [0.0, 0.0]
        loop = max(1, int(mod.LOOP_MS))
        while w.t < mod.TURN_90_MS:
            for m in motors:
                m.update()
            for i in (0, 1):
                d = w.wheel_duty(i)
                dist[i] += params.vmax * duty_to_factor(abs(d), params.stall) * loop / 1000
            w.t += loop
        avg = (dist[0] + dist[1]) / 2
    finally:
        CURRENT = None
    if avg <= 0:
        return None, avg
    return 4 * avg / math.pi, avg


def run_once(program, overrides, params, verbose=False):
    global CURRENT
    mod = load_program(program, overrides)
    p = params
    if p.tread == "auto":
        tread, arc = calibrate_tread(mod, p)
        if tread is None:
            raise SystemExit("その場旋回で脚が回りません（SPIN_PERCENT と --stall を確認）。--tread で間隔を指定してください")
        tread_note = "自動（その場旋回 %d ms で片脚 %.2f cm 進む → 間隔 %.2f cm）" % (mod.TURN_90_MS, arc, tread)
    else:
        tread = float(p.tread)
        tread_note = "指定 %.1f cm" % tread
    w = World(mod, p)
    w.tread = tread
    rng = w.rng
    g = p.speed_noise / 100.0
    gl = 1 + rng.gauss(0, g) if g else 1.0
    gr = 1 + rng.gauss(0, g) if g else 1.0
    gr *= 1 + p.lr_bias / 100.0
    w.gain = (gl, gr)
    w.x = C.start_x(p.course, p.start_line) + p.start_dx
    w.y = p.start_y
    w.th = math.radians(90 - p.start_angle)
    CURRENT = w
    motors, servos, sensors = [], [], []
    stop_reason = None
    error = None
    wall0 = real_time.perf_counter()
    try:
        led = FakePin("LED", FakePin.OUT, value=1)
        for pins, sign in zip(mod.MOTOR_PINS, mod.FORWARD_SIGN):
            motors.append(mod.Motor(pins, sign))
        sensors = [FakePin(pn, FakePin.IN) for pn in mod.SENSOR_PINS]
        w.sensor_index = {pn: i for i, pn in enumerate(mod.SENSOR_PINS)}
        for pn in mod.SERVO_PINS:
            servos.append(FakePWM(FakePin(pn), freq=mod.SERVO_HZ, duty_u16=0))
        w.log("スタート：%sコース、%s、機体中心 (%.1f, %.1f)" % (
            "右" if p.course == "right" else "左",
            {"outer": "外側の白線をまたぐ", "inner": "内側の白線をまたぐ", "center": "2本の白線の間"}[p.start_line],
            w.x, w.y), sensors=True)
        mod.run_course(motors, servos, sensors, led)
        stop_reason = "run_course が戻った"
    except SimStop as e:
        stop_reason = e.reason
    except RuntimeError as e:
        error = str(e)
        stop_reason = "異常停止（RuntimeError: %s）" % e
        w.result["fault"] = (w.t, w.x, w.y, str(e))
        w.log("× 異常停止：RuntimeError: %s" % e, sensors=True)
    except Exception as e:  # noqa: BLE001  プログラム側の想定外の例外も結果として記録する
        error = "%s: %s" % (type(e).__name__, e)
        stop_reason = "例外（%s）" % error
        w.result["fault"] = (w.t, w.x, w.y, error)
        w.log("× 例外：%s" % error, sensors=True)
    finally:
        CURRENT = None
    w.traj.append((w.t, w.x, w.y, w.th, w.state))
    w.log("終了：%s" % stop_reason, sensors=False)
    f = w.flags
    res = {
        "stop_reason": stop_reason,
        "error": error,
        "t_end": w.t,
        "end": (w.x, w.y, heading_deg(w.th)),
        "final_state": w.state,
        "flags": f,
        "drop": w.result.get("drop"),
        "fault": w.result.get("fault"),
        "tread": tread,
        "tread_note": tread_note,
        "gain": w.gain,
        "wall": real_time.perf_counter() - wall0,
        "success": "home" in f,
        "start": (C.start_x(p.course, p.start_line) + p.start_dx, p.start_y, p.start_angle),
    }
    res["stage"] = stage_text(res)
    res["score"] = estimate_score(res)
    return w, res


def estimate_score(res):
    f = res["flags"]
    s = 0
    s += "leave_station" in f
    s += "pass_bandai" in f
    s += "space" in f
    d = res["drop"]
    s += bool(d and d[3])
    s += "home" in f
    return int(s)


def stage_text(res):
    f = res["flags"]
    d = res["drop"]
    if "home" in f:
        return "新潟駅ゾーンに戻った（完走）"
    if res["final_state"] == "return":
        return "③ 帰路の途中"
    if res["final_state"] in ("collect", "cross_line", "cross_extra", "exit_extra", "turn_out", "turn_in", "reset_pause"):
        return "② 回収・帰りの走路への移動の途中（%s）" % res["final_state"]
    if d:
        return "たまごを落とした後（%s）" % res["final_state"]
    if "space" in f:
        return "宇宙ゾーンに入ったが設置していない"
    if "pass_bandai" in f:
        return "万代橋ゾーンを抜けた"
    if "leave_station" in f:
        return "新潟駅ゾーンを出た"
    return "新潟駅ゾーンから出ていない"


def summary_lines(res, params, overrides):
    f = res["flags"]
    p = params
    L = []
    L.append("条件：%sコース、スタート=%s、横ずれ %+.1f cm、向き %+.1f°、vmax %.1f cm/s、止まるデューティ %.2f" % (
        "右" if p.course == "right" else "左", p.start_line, p.start_dx, p.start_angle, p.vmax, p.stall))
    L.append("      脚の間隔 %s、旋回誤差 %+.1f%%、脚の速さ係数 左 %.3f 右 %.3f、青帯=%s、背景=%s、種 %d" % (
        res["tread_note"], p.turn_error, res["gain"][0], res["gain"][1],
        "黒" if p.blue == "black" else "白", "白" if p.background == "white" else "黒", p.seed))
    if overrides:
        L.append("      設定の上書き：" + ", ".join("%s=%r" % kv for kv in overrides.items()))
    L.append("終了理由：%s（%.2f 秒、最後の段階 %s）" % (res["stop_reason"], res["t_end"] / 1000, res["final_state"]))
    d = res["drop"]
    if d:
        L.append("たまご：%.2f 秒に (%.1f, %.1f) で設置。%s、惑星面%s" % (
            d[0] / 1000, d[1], d[2], "宇宙ゾーン内" if d[3] else "宇宙ゾーンの外", "の上" if d[4] else "の外"))
    else:
        L.append("たまご：設置していない")
    L.append("惑星面に入った（機体中心）：%s" % ("はい（%.2f 秒）" % (f["planet"] / 1000) if "planet" in f else "いいえ"))
    if "bg_first" in f:
        t, x, y = f["bg_first"]
        L.append("コース外（背景）に機体中心が出た：はい（%d 回、合計 %.1f 秒。最初は %.2f 秒に (%.1f, %.1f)）" % (
            f.get("bg_count", 0), f.get("bg_ms", 0) / 1000, t / 1000, x, y))
    else:
        L.append("コース外（背景）に機体中心が出た：いいえ")
    if res["fault"]:
        t, x, y, msg = res["fault"]
        L.append("異常停止：あり（%.2f 秒、(%.1f, %.1f)、%s）" % (t / 1000, x, y, msg))
    else:
        L.append("異常停止：なし")
    L.append("終了位置：(%.1f, %.1f) 向き %.0f°（%s）" % (res["end"][0], res["end"][1], res["end"][2],
                                                  C.zone_name(res["end"][1])))
    L.append("到達：%s、得点の目安 %d 点（レアメタルを除く）" % (res["stage"], res["score"]))
    L.append("完走（新潟駅ゾーンに戻った）：%s" % (
        "できた（%.2f 秒）" % (f["home"] / 1000) if res["success"] else "できなかった"))
    return L


# ---------------- SVG ----------------

def draw_robot(cv, x, y, th, p, color, sensors=None):
    fx, fy = math.cos(th), math.sin(th)
    lx, ly = -fy, fx
    # 機体の外形の目安（25cm 角の箱、回転中心は箱の中央より少し後ろとする）
    pts = []
    for a, b in ((-8, 12.5), (17, 12.5), (17, -12.5), (-8, -12.5)):
        pts.append((x + a * fx + b * lx, y + a * fy + b * ly))
    cv.polygon(pts, "none", 'stroke="%s" stroke-width="1.2" stroke-dasharray="3,2"' % color)
    if sensors:
        for sx, sy in sensors:
            px, py = cv.px(sx, sy)
            cv.add('<circle cx="%.1f" cy="%.1f" r="1.6" fill="%s"/>' % (px, py, color))


def marker(cv, x, y, kind, color, label=None):
    px, py = cv.px(x, y)
    if kind == "star":
        cv.add('<circle cx="%.1f" cy="%.1f" r="7" fill="%s" stroke="#000" stroke-width="1.2"/>' % (px, py, color))
    elif kind == "x":
        cv.add('<path d="M%.1f %.1fl12 12m0 -12l-12 12" stroke="%s" stroke-width="3.5"/>'
               % (px - 6, py - 6, color))
    elif kind == "square":
        cv.add('<rect x="%.1f" y="%.1f" width="10" height="10" fill="%s" stroke="#000"/>' % (px - 5, py - 5, color))
    elif kind == "tri":
        cv.add('<path d="M%.1f %.1fl6 10h-12z" fill="%s" stroke="#000"/>' % (px, py - 6, color))
    if label:
        cv.add('<text x="%.1f" y="%.1f" font-size="11" font-family="sans-serif" fill="#000" stroke="#fff" '
               'stroke-width="3" paint-order="stroke">%s</text>' % (px + 9, py - 6, C.esc(label)))


def traj_by_state(traj):
    segs = []
    for t, x, y, th, st in traj:
        if segs and segs[-1][0] == st:
            segs[-1][1].append((x, y))
        else:
            if segs:
                segs[-1][1].append((x, y))   # つなぎ目を切らない
            segs.append([st, [(x, y)]])
    return segs


def write_run_svg(path, w, res, params, lines):
    cv = C.SvgCanvas()
    C.draw_course(cv)
    for st, pts in traj_by_state(w.traj):
        cv.polyline(pts, STATE_STYLE.get(st, ("#888", st))[0], 2.2)
    sx, sy, _ = res["start"]
    marker(cv, sx, sy, "tri", "#fff", "スタート")
    d = res["drop"]
    if d:
        marker(cv, d[1], d[2], "star", "#ff00ff", "設置 %.1fs" % (d[0] / 1000))
    if res["fault"]:
        marker(cv, res["fault"][1], res["fault"][2], "x", "#ff1744", "異常停止")
    ex, ey, _ = res["end"]
    draw_robot(cv, ex, ey, w.th, params, "#ff1744", w.sensor_points())
    marker(cv, ex, ey, "square", "#ffeb3b", "終了 %.1fs" % (res["t_end"] / 1000))
    # 凡例と結果
    x0 = cv.m * 2 + C.SIZE * cv.s
    y = cv.m
    cv.text(x0, y, "段階（run_course の state）", size=13, raw=True, extra='font-weight="bold"')
    used = {st for _, _, _, _, st in w.traj}
    for st, (col, name) in STATE_STYLE.items():
        if st not in used:
            continue
        y += 18
        cv.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="5"/>'
               % (x0, y - 4, x0 + 24, y - 4, col))
        cv.text(x0 + 30, y, "%s %s" % (st, name), size=11, raw=True)
    y += 26
    cv.text(x0, y, "結果", size=13, raw=True, extra='font-weight="bold"')
    for line in lines:
        for chunk in wrap(line, 26):
            y += 15
            cv.text(x0, y, chunk, size=10, raw=True)
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(cv.svg())


def wrap(s, n):
    out = []
    while len(s) > n:
        out.append(s[:n])
        s = "  " + s[n:]
    out.append(s)
    return out


def write_batch_svg(path, runs, title_lines):
    cv = C.SvgCanvas()
    C.draw_course(cv)
    for w, res, _p in runs:
        col = "#00e676" if res["success"] else "#ff1744"
        cv.polyline([(x, y) for _, x, y, _, _ in w.traj], col, 1.2, 'stroke-opacity="0.75"')
    for w, res, _p in runs:
        d = res["drop"]
        if d:
            px, py = cv.px(d[1], d[2])
            cv.add('<circle cx="%.1f" cy="%.1f" r="3" fill="#ff00ff" stroke="#000" stroke-width="0.6"/>' % (px, py))
        if res["fault"]:
            marker(cv, res["fault"][1], res["fault"][2], "x", "#ff1744")
        ex, ey, _ = res["end"]
        px, py = cv.px(ex, ey)
        cv.add('<rect x="%.1f" y="%.1f" width="5" height="5" fill="#ffeb3b" stroke="#000" stroke-width="0.6"/>'
               % (px - 2.5, py - 2.5))
    x0 = cv.m * 2 + C.SIZE * cv.s
    y = cv.m
    cv.text(x0, y, "バッチ結果（緑＝完走、赤＝失敗）", size=13, raw=True, extra='font-weight="bold"')
    y += 6
    for line in title_lines:
        for chunk in wrap(line, 26):
            y += 15
            cv.text(x0, y, chunk, size=10, raw=True)
    y += 20
    cv.text(x0, y, "● 設置位置  ■ 終了位置  × 異常停止", size=10, raw=True)
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(cv.svg())


# ---------------- コマンドライン ----------------

def build_parser():
    ap = argparse.ArgumentParser(description="カニロボコン走行プログラムの簡易2Dシミュレーター")
    ap.add_argument("program", nargs="?", default=DEFAULT_PROGRAM, help="走行プログラムのパス（既定：kanirobo_main_01.py）")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="プログラムの設定値を上書きする（何度でも）。例 --set TURN_90_MS=900")
    ap.add_argument("--course", choices=("right", "left"), help="コース。COURSE も合わせて書き換える")
    ap.add_argument("--time", type=float, default=180.0, help="打ち切り時間 (s)。既定 180（試合時間）")
    ap.add_argument("--vmax", type=float, default=8.0, help="デューティ100%%での前進速度 cm/s（既定 8、仮の値）")
    ap.add_argument("--stall", type=float, default=0.6, help="脚が止まるデューティ（0〜1、既定 0.6）")
    ap.add_argument("--tread", default="auto", help="左右の脚の間隔 cm。auto で TURN_90_MS に90°回る値（既定）")
    ap.add_argument("--turn-error", type=float, default=0.0, help="旋回の誤差 %%（正で回りすぎ）")
    ap.add_argument("--sensor-ahead", type=float, default=12.0, help="回転中心からセンサー列までの距離 cm")
    ap.add_argument("--sensor-pitch", type=float, default=3.2, help="センサーの間隔 cm")
    ap.add_argument("--lr-bias", type=float, default=0.0, help="右の脚が左より速い割合 %%（負なら左が速い）")
    ap.add_argument("--speed-noise", type=float, default=0.0, help="左右の脚の速さのばらつき（標準偏差 %%）")
    ap.add_argument("--heading-noise", type=float, default=0.0, help="向きのふらつき（度/√秒）")
    ap.add_argument("--seed", type=int, default=1, help="乱数の種")
    ap.add_argument("--start-line", choices=("outer", "inner", "center"), default="outer",
                    help="スタートでまたぐ白線：outer（外側、既定）/ inner（内側）/ center（2本の間）")
    ap.add_argument("--start-dx", type=float, default=0.0, help="スタートの横ずれ cm（右が正）")
    ap.add_argument("--start-y", type=float, default=10.0, help="スタートの機体中心の y cm（既定 10）")
    ap.add_argument("--start-angle", type=float, default=0.0, help="スタートの向きのずれ 度（右回りが正）")
    ap.add_argument("--blue", choices=("black", "white"), default="black", help="青帯の読み（既定 黒）")
    ap.add_argument("--background", choices=("white", "black"), default="white", help="背景の読み（既定 白）")
    ap.add_argument("--no-stop-at-home", action="store_true", help="新潟駅ゾーンに戻っても止めない")
    ap.add_argument("--batch", type=int, default=0, help="条件を変えて N 回走らせ成功率を出す")
    ap.add_argument("--batch-dx", type=float, default=3.0, help="バッチ：横ずれの幅 ±cm（既定 3）")
    ap.add_argument("--batch-angle", type=float, default=5.0, help="バッチ：向きのずれの幅 ±度（既定 5）")
    ap.add_argument("--batch-vmax", type=float, default=25.0, help="バッチ：vmax のばらつき ±%%（既定 25）")
    ap.add_argument("--batch-turn-error", type=float, default=15.0, help="バッチ：旋回誤差の幅 ±%%（既定 15）")
    ap.add_argument("--batch-speed-noise", type=float, default=5.0, help="バッチ：左右の速さのばらつき %%（既定 5）")
    ap.add_argument("--out", default=os.path.join(HERE, "out"), help="出力先フォルダ（既定 tools/sim/out）")
    ap.add_argument("--name", default=None, help="出力ファイル名の頭（既定 sim_<コース> / batch_<コース>）")
    ap.add_argument("--trace", type=float, default=0.0, help="この秒数ごとに位置とセンサーをログに出す")
    ap.add_argument("--quiet", action="store_true", help="時系列ログを画面に出さない")
    return ap


def main(argv=None):
    # Git Bash などへ出すときも文字化けしないよう UTF-8 で出す（端末に直接出すときはそのまま）
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    overrides = {}
    for item in args.set:
        if "=" not in item:
            raise SystemExit("--set は NAME=VALUE の形で指定してください: %s" % item)
        name, value = item.split("=", 1)
        overrides[name.strip()] = parse_value(value.strip())
    if args.course:
        overrides["COURSE"] = args.course
    course = overrides.get("COURSE")
    if course is None:
        course = load_program(args.program, {}).COURSE
    if course not in ("right", "left"):
        raise SystemExit("COURSE は right か left にしてください")
    tread = args.tread if args.tread == "auto" else float(args.tread)
    params = Params(vmax=args.vmax, stall=args.stall, tread=tread, turn_error=args.turn_error,
                    sensor_ahead=args.sensor_ahead, sensor_pitch=args.sensor_pitch, lr_bias=args.lr_bias,
                    speed_noise=args.speed_noise, heading_noise=args.heading_noise, seed=args.seed,
                    course=course, start_line=args.start_line, start_dx=args.start_dx, start_y=args.start_y,
                    start_angle=args.start_angle, blue=args.blue, background=args.background,
                    time_limit=args.time, trace=args.trace, stop_at_home=not args.no_stop_at_home)
    os.makedirs(args.out, exist_ok=True)
    if args.batch:
        return run_batch(args, overrides, params)
    name = args.name or "sim_%s" % course
    w, res = run_once(args.program, overrides, params)
    lines = summary_lines(res, params, overrides)
    log_path = os.path.join(args.out, name + ".log")
    svg_path = os.path.join(args.out, name + ".svg")
    with open(log_path, "w", encoding="utf-8") as fp:
        fp.write("# 走行プログラム: %s\n" % os.path.abspath(args.program))
        fp.write("# 時刻  機体中心(x, y) cm  向き（上=0°、時計回り）  ゾーン  出来事\n")
        fp.write("\n".join(w.events) + "\n\n")
        fp.write("\n".join(lines) + "\n")
    write_run_svg(svg_path, w, res, params, lines)
    if not args.quiet:
        print("\n".join(w.events))
        print()
    print("\n".join(lines))
    print("ログ: %s\nSVG: %s" % (log_path, svg_path))
    return 0


def run_batch(args, overrides, base):
    rng = random.Random(args.seed)
    runs = []
    rows = []
    for i in range(args.batch):
        p = base.copy(
            seed=args.seed + i,
            start_dx=base.start_dx + rng.uniform(-args.batch_dx, args.batch_dx),
            start_angle=base.start_angle + rng.uniform(-args.batch_angle, args.batch_angle),
            vmax=base.vmax * (1 + rng.uniform(-args.batch_vmax, args.batch_vmax) / 100),
            turn_error=base.turn_error + rng.uniform(-args.batch_turn_error, args.batch_turn_error),
            speed_noise=args.batch_speed_noise if base.speed_noise == 0 else base.speed_noise,
        )
        w, res = run_once(args.program, overrides, p)
        runs.append((w, res, p))
        d = res["drop"]
        rows.append("%3d  種%-4d 横%+5.1f 向き%+5.1f° vmax%5.2f 旋回%+5.1f%% 左右%.3f/%.3f | %s | %s | 設置%s | %s" % (
            i + 1, p.seed, p.start_dx, p.start_angle, p.vmax, p.turn_error, res["gain"][0], res["gain"][1],
            "完走" if res["success"] else "失敗", res["stage"],
            ("宇宙内" if d[3] else "宇宙外") if d else "なし", res["stop_reason"]))
        if not args.quiet:
            print(rows[-1])
    n = len(runs)
    ok = sum(1 for _, r, _ in runs if r["success"])
    stages = {}
    for _, r, _ in runs:
        stages[r["stage"]] = stages.get(r["stage"], 0) + 1
    head = [
        "%sコース、%d 回中 %d 回完走（%.0f%%）" % ("右" if base.course == "right" else "左", n, ok, 100.0 * ok / n),
        "条件：横ずれ ±%.1f cm、向き ±%.1f°、vmax %.1f ±%.0f%%、旋回誤差 ±%.0f%%、左右のばらつき %.1f%%" % (
            args.batch_dx, args.batch_angle, base.vmax, args.batch_vmax, args.batch_turn_error,
            args.batch_speed_noise if base.speed_noise == 0 else base.speed_noise),
        "たまごを宇宙ゾーン内で設置：%d 回" % sum(1 for _, r, _ in runs if r["drop"] and r["drop"][3]),
        "異常停止：%d 回、背景に出た：%d 回" % (sum(1 for _, r, _ in runs if r["fault"]),
                                     sum(1 for _, r, _ in runs if "bg_first" in r["flags"])),
        "得点の目安の平均：%.2f 点" % (sum(r["score"] for _, r, _ in runs) / n),
    ]
    if overrides:
        head.append("設定の上書き：" + ", ".join("%s=%r" % kv for kv in overrides.items()))
    head.append("到達した段階の内訳：")
    for k, v in sorted(stages.items(), key=lambda kv: -kv[1]):
        head.append("  %s：%d 回" % (k, v))
    name = args.name or "batch_%s" % base.course
    log_path = os.path.join(args.out, name + ".log")
    svg_path = os.path.join(args.out, name + ".svg")
    with open(log_path, "w", encoding="utf-8") as fp:
        fp.write("\n".join(rows) + "\n\n" + "\n".join(head) + "\n")
    write_batch_svg(svg_path, runs, head)
    print()
    print("\n".join(head))
    print("ログ: %s\nSVG: %s" % (log_path, svg_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
