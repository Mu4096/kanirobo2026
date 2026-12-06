"""モーターが回らない原因を切り分けるテスト。Pico 上で実行する。

使い方：車輪を床から浮かせ、駆動用電源を入れてから
    .venv/Scripts/mpremote run tools/motor_test.py
シェルに表示される番号ごとに、左右の車輪が回ったかどうかを記録する。Ctrl+C で止まる。

ピン・方式は kanirobo_main_01.py の設定と合わせる。サーボは動かさない。
"""
from machine import PWM, Pin
from time import sleep_ms

MOTOR_PINS = ((1, 0), (2, 3))   # 左、右。kanirobo_main_01.py と同じ
MOTOR_MODE = "in"               # kanirobo_main_01.py と同じ
FORWARD_SIGN = (1, 1)           # kanirobo_main_01.py と同じ
MOTOR_HZ = 20000

RAMP_STEPS = (30, 40, 50, 60, 70, 80, 90, 100)  # 1輪ずつ上げていくデューティ (%)
STEP_MS = 800                   # 各デューティを保つ時間
RUN_MS = 1500                   # 両輪テストで回す時間
REST_MS = 1000                  # テストの間の停止時間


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


step_no = 0


def step(title):
    global step_no
    step_no += 1
    print("[{}] {}".format(step_no, title))


def stop_all(motors, ms=REST_MS):
    for m in motors:
        m.off()
    sleep_ms(ms)


def run():
    left, right = motors = [RawMotor(p, s) for p, s in zip(MOTOR_PINS, FORWARD_SIGN)]
    names = ("左", "右")
    try:
        print("3秒後に開始。車輪が浮いているか確認。")
        sleep_ms(3000)

        # A. 1輪ずつ、低いデューティから上げる。回り始めたデューティを記録する。
        for motor, name in zip(motors, names):
            for duty in RAMP_STEPS:
                step("{}輪 前進 {}%".format(name, duty))
                motor.set_duty(duty)
                sleep_ms(STEP_MS)
            stop_all(motors)
            # B. 逆転できるか。旋回で片輪を逆転させるため、ここで回らなければ MOTOR_MODE か配線を疑う。
            step("{}輪 後退 90%".format(name))
            motor.set_duty(-90)
            sleep_ms(RUN_MS)
            stop_all(motors)

        # C. 両輪を止まった状態から一気に出す（走行プログラムの直進と同じ出し方）。
        #    1輪ずつなら回るのにここで回らなければ、電源の電圧低下を疑う。
        for duty in (80, 92):
            step("両輪 前進 {}%（いきなり）".format(duty))
            for m in motors:
                m.set_duty(duty)
            sleep_ms(RUN_MS)
            stop_all(motors)

        # D. 両輪を少しずつ上げる。C で回らずここで回るなら、動き出しの電流で電圧が下がっている。
        step("両輪 前進 0→92%（0.5秒かけて上げる）")
        for duty in range(0, 93, 4):
            for m in motors:
                m.set_duty(duty)
            sleep_ms(20)
        sleep_ms(RUN_MS)
        stop_all(motors)

        # E. その場旋回（走行プログラムの右旋回と同じ向きと強さ）。
        step("その場旋回 左前進・右後退 80%")
        left.set_duty(80)
        right.set_duty(-80)
        sleep_ms(RUN_MS)
        stop_all(motors, 0)

        print("終了")
    finally:
        for m in motors:
            m.deinit()


run()
