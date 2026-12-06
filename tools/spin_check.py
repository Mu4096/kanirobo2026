"""右コースと左コースで違う脚の動き（旋回と、片脚を止めて曲がる動き）を1つずつ再現する。

Pico に入っている走行プログラム（main.py）の Motor・spin・drive をそのまま使う。
脚を床から浮かせ、駆動用電源を入れてから
    .venv/Scripts/mpremote run tools/spin_check.py
各段の番号と、プログラムが各ピンに出した出力（%）を表示する。サーボは動かさない。
"""
from time import sleep_ms, ticks_diff, ticks_ms

import main

GP_NAME = {}
for (fwd, back), side in zip(main.MOTOR_PINS, ("左脚", "右脚")):
    GP_NAME[fwd] = side + "前進"
    GP_NAME[back] = side + "後退"


def run(title, action, ms):
    print("")
    print("=== " + title)
    for m in motors:
        m.set_speed(0)
    sleep_ms(1000)
    action()
    start = ticks_ms()
    peak = {}
    while ticks_diff(ticks_ms(), start) < ms:
        for m in motors:
            m.update()
            for pwm, gp in ((m.power, m.gp_power), (m.reverse, m.gp_reverse)):
                peak[gp] = max(peak.get(gp, 0), pwm.duty_u16() * 100 // 65535)
        sleep_ms(main.LOOP_MS)
    for m in motors:
        m.set_speed(0)
    print("  出力の最大: " + "  ".join("{}(GP{}) {}%".format(GP_NAME[gp], gp, peak[gp]) for gp in sorted(peak)))


motors = []
for pins, sign in zip(main.MOTOR_PINS, main.FORWARD_SIGN):
    m = main.Motor(pins, sign)
    m.gp_power, m.gp_reverse = pins
    motors.append(m)

try:
    print("3秒後に始める。脚が浮いているか確認。")
    sleep_ms(3000)
    T = main.TURN_90_MS
    run("[1] 右コースの入口の旋回：右旋回（左脚前進・右脚後退）", lambda: main.spin(motors, 1), T)
    run("[2] 左コースの入口の旋回：左旋回（左脚後退・右脚前進）", lambda: main.spin(motors, -1), T)
    run("[3] 右へ曲がる（右脚を止め、左脚だけ前進）", lambda: main.drive(motors, 1), 1500)
    run("[4] 左へ曲がる（左脚を止め、右脚だけ前進）", lambda: main.drive(motors, -1), 1500)
    run("[5] 右旋回をもう一度、長めに（2秒）", lambda: main.spin(motors, 1), 2000)
    run("[6] 直進", lambda: main.drive(motors), 1500)
    print("")
    print("終わり")
finally:
    for m in motors:
        m.set_speed(0)
