"""カニロボコン自律走行。Pico互換機 / MicroPython / TC78H653FTG。"""
from machine import PWM, Pin
from time import sleep_ms, ticks_add, ticks_diff, ticks_ms

# 読み順：main() が端子を準備し、run_course() が走行段階を選び、drive() が左右の車輪に指令を出す。
# ---- 実機に合わせる設定 ----
COURSE = "right"                # "right" または "left"。設置区間を鏡写しにする。
TURN_90_MS = 700                # 左右・入口・出口に共通の90度旋回時間（ミリ秒）

# 添付例のMotor(第1入力, 第2入力)。左はA、右はB。
MOTOR_PINS = ((1, 0), (2, 3))
MOTOR_MODE = "in"               # 添付例の2入力PWM。MODEがHigh固定なら "phase"
FORWARD_SIGN = (1, 1)           # 左、右の順。逆に回る側を-1にする
MOTOR_HZ = 20000
MIN_DUTY = 60                   # 速度指令が正のときの最低デューティ (%)
DRIVE_PERCENT = 80              # 直進時の速度指令
STEER_INNER_PERCENT = 0         # 端のセンサーが白を見たときの内輪の速度指令。0で内輪を止めて強く曲がる
SPIN_PERCENT = 50               # その場旋回で左右輪へ逆向きに与える速度指令
START_KICK_MS = 100             # 止まった状態や逆転から動き出すとき、この時間だけ100%を出す。0で無効
# リンク機構の脚は、クランクの重い角度で弱い出力だと止まる。実デューティがこの値 (%) 未満の指令は、
# 100%と停止を PULSE_PERIOD_MS 周期で繰り返す断続運転にし、平均の速さを指令に合わせる。0で無効
SLOW_PULSE_DUTY = 90
PULSE_PERIOD_MS = 200
# 実際に出す最大のデューティ (%)。一押し・断続運転の「全力」もこの値になる。
# 脚のリンク機構を壊さないよう100%より下げる。下げすぎると重い角度で脚が止まる（80%では止まった）。
MAX_DUTY = 90

# 車体の左端から右端。基板の物理ピン番号ではなくGP番号を指定する。
SENSOR_PINS = (9, 10, 11, 12, 13, 14, 15)
WHITE_LEVEL = (0, 0, 0, 0, 0, 0, 0)  # 白で検知（Low）を仮定。白でHighなら1。
# 中央5個による内輪の速度指令の最大引き下げ幅（ポイント）。白線は3〜4個にまたがり、ずれの値が薄まるので、
# DRIVE_PERCENT の2倍にして、ずれが半分を超えたら内輪を止める。脚で歩くので弱い差ではほとんど曲がらない。
AUX_TRIM_PERCENT = 160
# 白線のすぐ外（黒15cmの外）は背景の絵で、明るい色を端のセンサーが白と読むことがある。
INNER_FIRST = True              # 中央5個が白を見ているときは端より中央5個で曲がる。Falseで端を優先（以前の動き）
# 惑星面と判定するのに要る白の個数（7個中）。両端の白に加えてこの数を求める。
# 端が背景に掛かっても、黒帯15cmを挟むので白は3個ほどまで。惑星面中央の青帯を黒と読んでも4個は残る想定。
PLANET_MIN_WHITE = 4
# 片側だけ白線に乗って斜めに惑星面に入ると、片方の端が惑星面の周りの黒に残る。
# 白線は3〜4個分の幅なので、白がこの個数以上なら両端に関係なく惑星面とみなす。
PLANET_ANY_WHITE = 5
PLANET_CONFIRM_MS = 100         # 惑星面の条件がこの時間続いたら②に入る
# 惑星面の縁をたどって帰りの走路に入るとき、縁と合流する白線をこの本数目で曲がる。
# 1本目は走路の外側の白線。旋回の中心（脚の間）はセンサーより約12cm後ろにあるので、
# 1本目で曲がると機体が白線の外側に入る。2本目（内側の白線）が見えた瞬間に曲がると、
# 機体の中心は2本の白線の間の黒（内側の白線から約12cm手前）にある。
EXIT_LINE_COUNT = 2
# 曲がる白線を見つけてから旋回するまでに直進する時間（ミリ秒）。0ですぐ旋回
EXIT_EXTRA_MS = 0
# 帰りは2本の白線の間の黒を走る。白線が見えたら、その側から離れるように曲がる。
# 白が端だけなら内輪をこの速度指令に落とし、内側まで来たら STEER_INNER_PERCENT（止める）にする
RETURN_SOFT_PERCENT = 40

SERVO_PINS = (6, 7, 8)          # 各設定の順番もGP6、GP7、GP8
SERVO_PAUSE_MS = 1500           # 3台への指令後、車輪を停止する時間
SERVO_HOME_GAP_MS = 200         # 初期位置へ戻すときの各サーボの始動間隔
SERVO_HOME = (90, 90, 90)
SERVO_RIGHT_DELTA = (90, -90, 90)  # 設置時の移動角。左コースは符号反転
SERVO_MIN_US = (600, 600, 600)  # 各サーボの0度パルス幅（要実測）
SERVO_MAX_US = (2400, 2400, 2400)  # 各サーボの180度パルス幅（要実測）
SERVO_HZ = 50                   # サーボPWM周波数
LOOP_MS = 10                    # センサー確認周期
# 異常判定で止まると以降の得点が取れないので、脚で歩く遅さを見込んで試合時間（3分）に合わせて長めにする
OUTBOUND_TIMEOUT_MS = 150000    # 惑星面に到達しない異常判定。0で無効
BLACK_TIMEOUT_MS = 30000        # 設置開始後に全7個が黒に到達しない異常判定。0で無効
NORMAL_LED_MS = 1000            # 通常時のLED切替間隔
FAULT_LED_MS = 500              # 異常時のLED切替間隔


# サーボ指令。起動時は初期角、設置時は初期角にコース別の移動量を加えた角度を使う。
def set_servos(motors, servos, deployed, mirror):
    # サーボを動かす前に左右の車輪出力を切る。
    for motor in motors:
        motor.set_speed(0)

    for i, servo in enumerate(servos):
        angle = SERVO_HOME[i] + (mirror * SERVO_RIGHT_DELTA[i] if deployed else 0)
        
        if not 0 <= angle <= 180:
            raise ValueError("Servo target outside 0..180")
        
        # 角度をサーボごとのパルス幅に換算し、µsからnsに直して出力する。到着待ちはしない。
        pulse_us = SERVO_MIN_US[i] + (SERVO_MAX_US[i] - SERVO_MIN_US[i]) * angle // 180
        servo.duty_ns(pulse_us * 1000)

        # 初期角に戻すときは現在角度を推測せず、各軸に初期角を1回だけ指令する。
        # 始動をずらし、3台が同時に動き出す際の電源・機構への負荷を抑える。
        if not deployed and i + 1 < len(servos):
            sleep_ms(SERVO_HOME_GAP_MS)


class Motor:
    def __init__(self, pins, sign):
        first, second = pins
        self.sign = sign
        self.power = PWM(Pin(first), freq=MOTOR_HZ, duty_u16=0)
        if MOTOR_MODE == "in":
            self.reverse = PWM(Pin(second), freq=MOTOR_HZ, duty_u16=0)
            self.phase = None
        else:
            self.reverse = None
            self.phase = Pin(second, Pin.OUT, value=int(sign == 1))
        self.speed = 0              # 直前の速度指令
        self.kick_until = None      # 動き出しの一押しを終える時刻。一押し中でなければNone

    def set_speed(self, speed):
        # 止まった状態から動き出すときと、回る向きが変わるときは、
        # 静止摩擦に負けないよう START_KICK_MS だけ100%を出す。速さを変えるだけなら出さない。
        moving = abs(speed) >= 1
        was_moving = abs(self.speed) >= 1
        if not moving:
            self.kick_until = None
        elif START_KICK_MS and (not was_moving or (speed > 0) != (self.speed > 0)):
            self.kick_until = ticks_add(ticks_ms(), START_KICK_MS)
        self.speed = speed
        self.apply()

    def update(self):
        # 一押しの終了と断続運転の切り替えを時刻に合わせて反映する。走行ループで毎回呼ぶ。
        if abs(self.speed) >= 1:
            self.apply()

    def apply(self):
        speed = self.speed
        signed = speed * self.sign
        full = MAX_DUTY * 65535 // 100
        duty = speed_to_pwm(abs(speed))
        now = ticks_ms()
        if duty and self.kick_until is not None:
            if ticks_diff(self.kick_until, now) > 0:
                duty = full
            else:
                self.kick_until = None
        if duty and self.kick_until is None and duty < SLOW_PULSE_DUTY * 65535 // 100 and duty < full:
            # 断続運転：周期のうち (duty / 上限) の割合だけ上限で回し、残りは停止。
            # 平均の出力を指令に合わせる。左右の輪で周期の位置を揃える。
            on_ms = PULSE_PERIOD_MS * duty // full
            duty = full if now % PULSE_PERIOD_MS < on_ms else 0
        duty = min(duty, full)
        if self.phase is not None:
            direction = int(signed > 0)
            if duty and self.phase.value() != direction:
                self.power.duty_u16(0)
                self.phase.value(direction)
            self.power.duty_u16(duty)
        elif signed < 0:
            self.power.duty_u16(0)
            self.reverse.duty_u16(duty)
        else:
            self.reverse.duty_u16(0)
            self.power.duty_u16(duty)


def spin(motors, turn):
    # 右折は左輪前進・右輪後退。左折はその逆。両輪の指令の大きさを揃える。
    motors[0].set_speed(turn * SPIN_PERCENT)
    motors[1].set_speed(-turn * SPIN_PERCENT)


def drive(motors, turn=0, inner=STEER_INNER_PERCENT):
    # turnは車体から見て左=-1、直進=0、右=1。ライン補正では内輪を減速。
    left = inner if turn == -1 else DRIVE_PERCENT
    right = inner if turn == 1 else DRIVE_PERCENT
    
    for motor, speed in zip(motors, (left, right)):
        motor.set_speed(speed)


def speed_to_pwm(speed):
    if speed < 1:
        return 0
    return (MIN_DUTY * 100 + (100 - MIN_DUTY) * speed) * 65535 // 10000


def follow_line(motors, white):
    inner = white[1:-1]
    count = sum(inner)

    # 両端の色が異なれば白側へ強く曲がる。ただし INNER_FIRST のときは、中央5個が白線を
    # 見ている限りそちらを信じる（白線の外の背景を端が白と読んで、線から離れていくのを防ぐ）。
    if white[0] != white[-1] and not (INNER_FIRST and count):
        drive(motors, 1 if white[-1] else -1)
        return

    # 内側5個の白の中心（左=-2、中央=0、右=2）を求める。
    # 中心からのずれに応じて内輪を減速。白がない場合や左右対称なら直進。
    offset = sum((i - 2) * detected for i, detected in enumerate(inner))
    if offset:
        trim = AUX_TRIM_PERCENT * abs(offset) // (2 * count)
        drive(motors, 1 if offset > 0 else -1, max(0, DRIVE_PERCENT - trim))
    else:
        drive(motors)


def keep_between(motors, white):
    # 帰り：2本の白線の間の黒を走る。白が見えた側から離れる。
    # 2本の線の間は60cmあり、センサーの列（約20cm）の両側に同時に白が見えることはない。
    # 両側に白が見えたら（線をまたいでいるなど）直進して様子を見る。
    left_white = any(white[:3])
    right_white = any(white[4:])
    if left_white == right_white:
        drive(motors)
        return
    if left_white:
        # 左に白線：右へ曲がる。白が左端より内側まで来ていたら内輪（右）を止める
        drive(motors, 1, STEER_INNER_PERCENT if (white[1] or white[2]) else RETURN_SOFT_PERCENT)
    else:
        drive(motors, -1, STEER_INNER_PERCENT if (white[4] or white[5]) else RETURN_SOFT_PERCENT)


def run_course(motors, servos, sensors, led):
    # 右コースは+1、左は-1。設置区間の曲がる向きとサーボの移動方向に使う。
    mirror = 1 if COURSE == "right" else -1
    set_servos(motors, servos, False, mirror)
    state = "home_pause"

    # enteredは現在の走行段階に入った時刻、led_changedは直前にLEDを切り替えた時刻。
    entered = led_changed = ticks_ms()
    planet_since = None             # 惑星面の条件を満たし始めた時刻。満たしていなければNone
    lines_seen = 0                  # 回収中に縁と合流する白線を何本見たか

    while True:
        now = ticks_ms()
        elapsed = ticks_diff(now, entered)

        if ticks_diff(now, led_changed) >= NORMAL_LED_MS:
            led.value(1 - led.value())
            led_changed = now

        # 動き出しの一押しは、旋回中など指令を出し直さない段階でもここで終わらせる。
        for motor in motors:
            motor.update()

        # サーボ待機中もLEDを更新し、待機後にその時点のセンサー値で走行を再開する。
        if state in ("home_pause", "deploy_pause", "reset_pause"):
            if elapsed < SERVO_PAUSE_MS:
                sleep_ms(LOOP_MS)
                continue
            if state == "home_pause":
                state = "outbound"
            elif state == "reset_pause":
                spin(motors, mirror)
                state = "turn_in"
            else:
                state = "seek_black"
                drive(motors)
            entered = now
            elapsed = 0

        # 7個を左から順に読み、①の終了には両端、②の全黒・全白判定には全7個を使う。
        white = tuple(sensor.value() == level for sensor, level in zip(sensors, WHITE_LEVEL))
        left, right = white[0], white[-1]

        # ① 往路：白線に沿って進む。両端と合わせて PLANET_MIN_WHITE 個以上が白の状態が
        # PLANET_CONFIRM_MS 続いたら惑星面に着いたとみなして②に入る。
        # 白線（センサー3〜4個分）と背景の明るい色が同時に端に掛かっただけでは入らない。
        if state == "outbound":
            count = sum(white)
            if (left and right and count >= PLANET_MIN_WHITE) or count >= PLANET_ANY_WHITE:
                if planet_since is None:
                    planet_since = now
            else:
                planet_since = None
            if planet_since is not None and ticks_diff(now, planet_since) >= PLANET_CONFIRM_MS:
                set_servos(motors, servos, True, mirror)
                state, entered = "deploy_pause", ticks_ms()
            elif OUTBOUND_TIMEOUT_MS and elapsed >= OUTBOUND_TIMEOUT_MS:
                raise RuntimeError("Both-white marker timed out")
            else:
                follow_line(motors, white)
        
        # ② 直進を続け、7個すべてが黒になったら停止して初期角に戻し、待機後に入口を旋回する。
        elif state == "seek_black":
            if not any(white):
                set_servos(motors, servos, False, mirror)
                state, entered = "reset_pause", ticks_ms()
            elif BLACK_TIMEOUT_MS and elapsed >= BLACK_TIMEOUT_MS:
                raise RuntimeError("All-black marker timed out")

        elif state == "turn_in" and elapsed >= TURN_90_MS:
            state = "collect"

        # 入口旋回の終了直後から惑星面の縁を追う。右コースは左側が黒（惑星面の外）、右側が白（惑星面）。
        # 左コースでは逆にする。
        black_side = white[:3] if mirror == 1 else white[4:]
        # 縁をたどるのは中央の両隣の2個だけ。端まで使うと、外へふくらんだとき端が背景の明るい色を
        # 白と読んで、さらに外へ曲がってしまう（惑星面の左右の端は曲がりがきつい）。
        black_edge = white[2] if mirror == 1 else white[4]
        white_edge = white[4] if mirror == 1 else white[2]

        if state == "collect":
            if all(black_side):
                # 黒い側の3個がすべて白：縁と合流する白線に差しかかった。
                lines_seen += 1
                drive(motors)
                if lines_seen >= EXIT_LINE_COUNT:
                    state, entered = "exit_extra", now
                else:
                    # 帰りの走路の外側の白線。渡り切るまでまっすぐ進み、また縁をたどる。
                    state, entered = "cross_line", now
            elif black_edge:
                drive(motors, -mirror)      # 惑星面に入りすぎ：外（黒い側）へ
            elif not white_edge:
                drive(motors, mirror)       # 外に出すぎ：惑星面（白い側）へ
            else:
                drive(motors)

        # 黒い側の3個が黒に戻ったら白線を渡り切った。縁たどりに戻る。
        elif state == "cross_line":
            if not any(black_side):
                state, entered = "collect", now
        # 曲がる白線を見つけたら EXIT_EXTRA_MS 進んでから帰りの向きへ旋回する。
        elif state == "exit_extra" and elapsed >= EXIT_EXTRA_MS:
            spin(motors, -mirror)
            state, entered = "turn_out", now

        elif state == "turn_out" and elapsed >= TURN_90_MS:
            state = "return"

        # ③ 帰路は2本の白線の間の黒を、白線から離れるように走る。
        if state == "return":
            keep_between(motors, white)
        sleep_ms(LOOP_MS)


# 起動処理。車輪出力を0にして方向を設定し、左右のセンサーとサーボを準備してから走行を開始する。
def main():
    try:
        led = Pin("LED", Pin.OUT, value=1)
    except (ValueError, TypeError):
        led = Pin(25, Pin.OUT, value=1)
    motors = []
    servos = []
    try:
        if MOTOR_MODE not in ("in", "phase"):
            raise ValueError("Check MOTOR_MODE")
        for pins, sign in zip(MOTOR_PINS, FORWARD_SIGN):
            motors.append(Motor(pins, sign))
        if COURSE not in ("right", "left"):
            raise ValueError("Check COURSE")
        sensors = [Pin(p, Pin.IN) for p in SENSOR_PINS]
        for p in SERVO_PINS:
            servos.append(PWM(Pin(p), freq=SERVO_HZ, duty_u16=0))
        run_course(motors, servos, sensors, led)
    
    
    
    # 走行中や初期化中の例外（マーカー待ちの時間超過など）はThonnyのシェルに表示する。
    except Exception as error:
        print("走行異常:", error)
    finally:  # タイムアウト、設定エラー、Thonnyからの中断時に車輪を止める
        for motor in motors:
            motor.set_speed(0)
        for servo in servos:
            servo.deinit()
    while True:
        led.value(1 - led.value())
        # 異常停止後はこの間隔でLEDを切り替え、走行は再開しない。
        sleep_ms(FAULT_LED_MS)


if __name__ == "__main__":
    main()
 