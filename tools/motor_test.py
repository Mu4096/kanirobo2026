"""モーターが回らない原因を切り分けるテスト。Pico 上で実行する。サーボは動かさない。

PC につないだまま試す：車輪を浮かせ、駆動用電源を入れてから
    .venv/Scripts/mpremote run tools/motor_test.py
PC から抜いて試す：このファイルを Pico に main.py として書き込み、USB を抜いて機体の電源を入れる。
    段階は内蔵 LED の点滅回数で知らせる（1=左輪 2=右輪 3=両輪いきなり 4=両輪少しずつ 5=旋回）。
    終わると LED が点きっぱなしになる。経過は Pico の motor_test_log.txt に残る。
    ログに「終了」があると次の起動では走らない（PC につなぎ直したときに再び回らないように）。
    もう一度試すときはログを消す。

ピン・方式は kanirobo_main_01.py の設定と合わせる。
"""
import machine
from machine import PWM, Pin
from time import sleep_ms, ticks_diff, ticks_ms

MOTOR_PINS = ((1, 0), (2, 3))   # 左、右。kanirobo_main_01.py と同じ
MOTOR_MODE = "in"               # kanirobo_main_01.py と同じ
FORWARD_SIGN = (1, 1)           # kanirobo_main_01.py と同じ
MOTOR_HZ = 20000

START_DELAY_MS = 5000           # 電源を入れてから回し始めるまで
RAMP_STEPS = (30, 40, 50, 60, 70, 80, 90, 100)  # 1輪ずつ上げていくデューティ (%)
STEP_MS = 800                   # 各デューティを保つ時間
RUN_MS = 1500                   # 両輪テストで回す時間
REST_MS = 1000                  # テストの間の停止時間
LOG_FILE = "motor_test_log.txt"

try:
    led = Pin("LED", Pin.OUT, value=0)
except (ValueError, TypeError):
    led = Pin(25, Pin.OUT, value=0)
started = ticks_ms()


def log(text):
    # シェルに出し、ログファイルにも追記する。電源が落ちても残るよう毎回閉じる。
    line = "{:6.1f}s {}".format(ticks_diff(ticks_ms(), started) / 1000, text)
    print(line)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def already_finished():
    try:
        with open(LOG_FILE) as f:
            return "終了" in f.read()
    except OSError:
        return False


def blink(times, on_ms=250, off_ms=250):
    for _ in range(times):
        led.value(1)
        sleep_ms(on_ms)
        led.value(0)
        sleep_ms(off_ms)


class RawMotor:
    """デューティ (%) をそのまま出す。速度指令の換算はしない。"""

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

    def set_duty(self, percent):
        # percent が負なら逆転。kanirobo_main_01.py の Motor.set_speed と同じ出し方をする。
        signed = percent * self.sign
        duty = abs(percent) * 65535 // 100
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

    def off(self):
        self.power.duty_u16(0)
        if self.reverse is not None:
            self.reverse.duty_u16(0)

    def deinit(self):
        self.off()
        self.power.deinit()
        if self.reverse is not None:
            self.reverse.deinit()


def section(number, title):
    # 段階の番号を LED の点滅回数で知らせてから始める。
    log("== {} {}".format(number, title))
    sleep_ms(500)
    blink(number)
    sleep_ms(500)


def stop_all(motors, ms=REST_MS):
    for m in motors:
        m.off()
    sleep_ms(ms)


def run():
    left, right = motors = [RawMotor(p, s) for p, s in zip(MOTOR_PINS, FORWARD_SIGN)]
    try:
        log("開始待ち。車輪が浮いているか確認。")
        sleep_ms(START_DELAY_MS)

        # 1, 2. 1輪ずつ、低いデューティから上げる。LED が短く光るたびに1段上がる。
        #       何回目の光で回り始めたかを記録する（1回目=30%、8回目=100%）。
        for number, motor, name in ((1, left, "左"), (2, right, "右")):
            section(number, "{}輪".format(name))
            for duty in RAMP_STEPS:
                log("{}輪 前進 {}%".format(name, duty))
                motor.set_duty(duty)
                led.value(1)
                sleep_ms(100)
                led.value(0)
                sleep_ms(STEP_MS - 100)
            stop_all(motors)
            # 逆転できるか。旋回で片輪を逆転させるため、ここで回らなければ MOTOR_MODE か配線を疑う。
            log("{}輪 後退 90%".format(name))
            led.value(1)
            motor.set_duty(-90)
            sleep_ms(RUN_MS)
            led.value(0)
            stop_all(motors)

        # 3. 両輪を止まった状態から一気に出す（走行プログラムの直進と同じ出し方）。
        #    1輪ずつなら回るのにここで回らなければ、電源の電圧低下を疑う。
        section(3, "両輪いきなり")
        for duty in (80, 92):
            log("両輪 前進 {}%（いきなり）".format(duty))
            led.value(1)
            for m in motors:
                m.set_duty(duty)
            sleep_ms(RUN_MS)
            led.value(0)
            stop_all(motors)

        # 4. 両輪を少しずつ上げる。3 で回らずここで回るなら、動き出しの電流で電圧が下がっている。
        section(4, "両輪少しずつ")
        log("両輪 前進 0→92%（0.5秒かけて上げる）")
        led.value(1)
        for duty in range(0, 93, 4):
            for m in motors:
                m.set_duty(duty)
            sleep_ms(20)
        sleep_ms(RUN_MS)
        led.value(0)
        stop_all(motors)

        # 5. その場旋回（走行プログラムの右旋回と同じ向きと強さ）。
        section(5, "旋回")
        log("その場旋回 左前進・右後退 80%")
        led.value(1)
        left.set_duty(80)
        right.set_duty(-80)
        sleep_ms(RUN_MS)
        led.value(0)
        stop_all(motors, 0)

        log("終了")
    finally:
        for m in motors:
            m.deinit()


if already_finished():
    print("前回の試験は終わっている。もう一度試すときは", LOG_FILE, "を消す。")
else:
    # 途中で Pico が再起動した場合、ログに「起動」が何度も並ぶ（電源の電圧低下の目安）。
    log("起動 reset_cause={}".format(machine.reset_cause()))
    run()
    led.value(1)  # 終わったら点きっぱなし
