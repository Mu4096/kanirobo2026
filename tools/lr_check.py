"""プログラム上の「左・右」と実機の左右が合っているかを確かめる。Pico 上で実行する。

使い方：脚を床から浮かせ、駆動用電源を入れてから
    .venv/Scripts/mpremote run tools/lr_check.py
左右は「機体の後ろから、進む向きを見たとき」の左右。サーボは動かさない。Ctrl+C で止まる。

1. プログラム上の「左の脚」（MOTOR_PINS の1組目）だけを前に1.5秒回す。実際にどちらの脚が動いたか見る。
2. プログラム上の「右の脚」（2組目）だけを同じように回す。
3. センサーの読みを20秒間表示する。実機の左端のセンサーだけを白に載せ、表示のどの列が白になるか見る。
"""
from machine import PWM, Pin
from time import sleep_ms, ticks_diff, ticks_ms

# kanirobo_main_01.py と同じ設定
MOTOR_PINS = ((1, 0), (2, 3))
FORWARD_SIGN = (1, 1)
MOTOR_HZ = 20000
SENSOR_PINS = (9, 10, 11, 12, 13, 14, 15)
WHITE_LEVEL = (0, 0, 0, 0, 0, 0, 0)
DUTY = 90 * 65535 // 100


def run_motor(pins, sign, name):
    forward, backward = pins if sign == 1 else (pins[1], pins[0])
    a = PWM(Pin(forward), freq=MOTOR_HZ, duty_u16=0)
    b = PWM(Pin(backward), freq=MOTOR_HZ, duty_u16=0)
    try:
        print("プログラム上の「{}の脚」（GP{}/GP{}）を前に回す".format(name, pins[0], pins[1]))
        a.duty_u16(DUTY)
        sleep_ms(1500)
    finally:
        a.duty_u16(0)
        b.duty_u16(0)
        a.deinit()
        b.deinit()


print("3秒後に始める。脚が浮いているか確認。")
sleep_ms(3000)
run_motor(MOTOR_PINS[0], FORWARD_SIGN[0], "左")
print("→ 実際に動いたのは、後ろから見て左右どちらの脚か覚えておく")
sleep_ms(2000)
run_motor(MOTOR_PINS[1], FORWARD_SIGN[1], "右")
print("→ 実際に動いたのは、後ろから見て左右どちらの脚か覚えておく")
sleep_ms(1000)

print("")
print("センサーを20秒表示する。実機の左端（後ろから見て左）のセンサーだけを白に載せる。")
print("      " + " ".join("GP{:<2}".format(p) for p in SENSOR_PINS))
print("      （プログラム上は左端 ← → 右端）")
sensors = [Pin(p, Pin.IN) for p in SENSOR_PINS]
last = None
start = ticks_ms()
while ticks_diff(ticks_ms(), start) < 20000:
    raw = tuple(s.value() for s in sensors)
    if raw != last:
        print("判定 " + " ".join("  □ " if v == w else "  ■ " for v, w in zip(raw, WHITE_LEVEL)))
        last = raw
    sleep_ms(50)
print("終わり")
