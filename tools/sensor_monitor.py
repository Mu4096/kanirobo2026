"""白黒センサー7個の読みを表示し続ける。モーターとサーボは動かさない。

使い方：PC につないで
    .venv/Scripts/mpremote run tools/sensor_monitor.py
白い紙や白線の上に、センサーを1個ずつ順に載せていく。Ctrl+C で止まる。
読みが変わったときだけ1行表示する。「□」は白、「■」は黒と判定したもの。
左から順に GP9〜GP15。走行プログラムは GP9 が左端、GP15 が右端の前提で動く。
"""
from machine import Pin
from time import sleep_ms

SENSOR_PINS = (9, 10, 11, 12, 13, 14, 15)       # kanirobo_main_01.py と同じ
WHITE_LEVEL = (0, 0, 0, 0, 0, 0, 0)             # kanirobo_main_01.py と同じ

sensors = [Pin(p, Pin.IN) for p in SENSOR_PINS]
print("      " + " ".join("GP{:<2}".format(p) for p in SENSOR_PINS))
last = None
while True:
    raw = tuple(s.value() for s in sensors)
    if raw != last:
        marks = ("  □ " if v == w else "  ■ " for v, w in zip(raw, WHITE_LEVEL))
        print("判定 " + " ".join(marks) + "   生の値 " + str(list(raw)))
        last = raw
    sleep_ms(50)
