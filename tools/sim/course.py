"""越後本ズワイガニロボコンのコース（床の色）と SVG での描画。

座標は cm。原点はコースの左下、x は右向き、y は上向き（スタート側が y=0、惑星面が上）。
寸法はルールブックの図面（image(11).jpg）の画素を読み取って作った。
"""


SIZE = 360.0

# 床の色
WHITE = "white"
BLACK = "black"
BLUE = "blue"          # 惑星面の中央の青い縦帯
BACKGROUND = "background"  # 走行エリアの外の背景の絵

# ゾーン（y の範囲）。図面の左の寸法 60・130・20・210・120 から。
ZONES = (
    ("新潟駅ゾーン", 0.0, 60.0),
    ("万代橋ゾーン", 60.0, 130.0),
    ("万代橋ロード", 130.0, 150.0),
    ("古町ゾーン", 150.0, 240.0),
    ("宇宙ゾーン", 240.0, 360.0),
)
STATION_TOP = 60.0
BANDAI_TOP = 130.0
SPACE_BOTTOM = 240.0

# 惑星面：幅160・高さ80の白い楕円。上端から15cm下。中央に幅10cmの青帯。
PLANET_CX = 180.0
PLANET_CY = SIZE - 15.0 - 40.0   # 305
PLANET_A = 80.0
PLANET_B = 40.0
BLUE_HALF = 5.0
# 惑星面の周りの黒（左右15cm・上15cm）。図面に合わせた楕円で近似する。
RIM_A = 95.0
RIM_B = 58.0

# 右コースの境界の x 座標（y ごと）。図面の水平断面を読み取った値（線が斜めの所は幅が広く見える）。
# (y, 内側の黒の端, 内側の白線の左, 右, 外側の白線の左, 右, 外側の黒の端)
# 下端はルールブックの寸法「黒15・白10・黒60・白10・黒15」（x=250〜360）に合わせた。
# 左コースはこれを x → 360−x で鏡写しにする。
RIGHT_TABLE = (
    (0, 250, 265, 275, 335, 345, 360),
    (10, 252, 267, 277, 335, 345, 360),
    (20, 254, 268, 278, 335, 345, 360),
    (30, 255, 269, 279, 334, 344, 359),
    (40, 256, 270, 280, 333, 343, 357),
    (50, 256, 270, 280, 331, 341, 355),
    (60, 255, 270, 280, 329, 339, 353),
    (70, 252, 268, 278, 326, 336, 351),
    (80, 246, 264, 275, 323, 333, 348),
    (90, 237, 256, 268, 319, 329, 344),
    (100, 226, 247, 260, 313, 325, 339),
    (110, 215, 237, 250, 306, 318, 335),
    (120, 203, 225, 239, 295, 309, 327),
    (130, 193, 213, 227, 283, 298, 317),
    (140, 186, 203, 216, 269, 284, 307),
    (150, 182, 196, 207, 255, 270, 293),
    (160, 182, 193, 203, 247, 259, 279),
    (170, 182, 192, 201, 241, 252, 267),
    (180, 182, 191, 201, 238, 247, 262),
    (200, 182, 192, 202, 238, 247, 261),
    (220, 182, 196, 205, 238, 248, 264),
    (240, 182, 197, 206, 240, 250, 265),
    (260, 182, 196, 205, 239, 249, 264),
    (270, 182, 196, 205, 237, 247, 261),
    (300, 182, 196, 205, 237, 247, 261),
)
TRACK_TOP = 300.0


def right_edges(y):
    """右コースの y での6つの境界 x を返す（表を直線補間）。範囲外なら None。"""
    t = RIGHT_TABLE
    if y < t[0][0] or y > t[-1][0]:
        return None
    for a, b in zip(t, t[1:]):
        if a[0] <= y <= b[0]:
            r = (y - a[0]) / (b[0] - a[0])
            return tuple(a[i] + (b[i] - a[i]) * r for i in range(1, 7))
    return None


def _track_color(x, y):
    """走路（左右のコース）の色。走路の外なら None。"""
    e = right_edges(y)
    if e is None:
        return None
    if x < SIZE / 2:
        x = SIZE - x          # 左コースは鏡写し
    inner, iw0, iw1, ow0, ow1, outer = e
    if x < inner or x > outer:
        return None
    if iw0 <= x <= iw1 or ow0 <= x <= ow1:
        return WHITE
    return BLACK


def floor_color(x, y):
    """(x, y) の床の色を返す。"""
    if not (0.0 <= x <= SIZE and 0.0 <= y <= SIZE):
        return BACKGROUND
    dx = x - PLANET_CX
    dy = y - PLANET_CY
    if (dx / PLANET_A) ** 2 + (dy / PLANET_B) ** 2 <= 1.0:
        return BLUE if abs(dx) <= BLUE_HALF else WHITE
    c = _track_color(x, y)
    if c is not None:
        return c
    if (dx / RIM_A) ** 2 + (dy / RIM_B) ** 2 <= 1.0:
        return BLACK
    return BACKGROUND


def in_planet(x, y):
    return ((x - PLANET_CX) / PLANET_A) ** 2 + ((y - PLANET_CY) / PLANET_B) ** 2 <= 1.0


def zone_name(y):
    for name, y0, y1 in ZONES:
        if y0 <= y < y1 or (y1 == SIZE and y == SIZE):
            return name
    return "コースの外"


def start_x(course, line):
    """スタートの x。line は outer（外側の白線をまたぐ）/ inner（内側の白線）/ center（2本の間）。"""
    e = right_edges(0.0)
    assert e is not None
    inner, iw0, iw1, ow0, ow1, outer = e
    x = {"outer": (ow0 + ow1) / 2, "inner": (iw0 + iw1) / 2, "center": (iw1 + ow0) / 2}[line]
    return x if course == "right" else SIZE - x


# ---- SVG ----

class SvgCanvas:
    """cm 座標を SVG 座標（y 下向き）に直して図形を描く。"""

    def __init__(self, scale=2.0, margin=40, extra_right=300, extra_bottom=40):
        self.s = scale
        self.m = margin
        self.w = int(SIZE * scale + margin * 2 + extra_right)
        self.h = int(SIZE * scale + margin * 2 + extra_bottom)
        self.parts = []

    def px(self, x, y):
        return (self.m + x * self.s, self.m + (SIZE - y) * self.s)

    def add(self, text):
        self.parts.append(text)

    def polygon(self, pts, fill, extra=""):
        p = " ".join("%.1f,%.1f" % self.px(x, y) for x, y in pts)
        self.add('<polygon points="%s" fill="%s" %s/>' % (p, fill, extra))

    def polyline(self, pts, stroke, width=1.5, extra=""):
        if len(pts) < 2:
            return
        p = " ".join("%.1f,%.1f" % self.px(x, y) for x, y in pts)
        self.add('<polyline points="%s" fill="none" stroke="%s" stroke-width="%.1f" '
                 'stroke-linejoin="round" stroke-linecap="round" %s/>' % (p, stroke, width, extra))

    def ellipse(self, cx, cy, a, b, fill, extra=""):
        x, y = self.px(cx, cy)
        self.add('<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" fill="%s" %s/>'
                 % (x, y, a * self.s, b * self.s, fill, extra))

    def text(self, x, y, s, size=12, fill="#000", anchor="start", raw=False, extra=""):
        if not raw:
            x, y = self.px(x, y)
        self.add('<text x="%.1f" y="%.1f" font-size="%d" fill="%s" text-anchor="%s" '
                 'font-family="sans-serif" %s>%s</text>' % (x, y, size, fill, anchor, extra, esc(s)))

    def svg(self):
        head = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n'
                % (self.w, self.h, self.w, self.h))
        return head + '<rect width="100%" height="100%" fill="#fff"/>\n' + "\n".join(self.parts) + "\n</svg>\n"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def draw_course(cv, background="#c9b98f"):
    """コースを描く。背景の絵は一色（既定は薄い茶色）で表す。"""
    cv.polygon([(0, 0), (SIZE, 0), (SIZE, SIZE), (0, SIZE)], background)
    cv.ellipse(PLANET_CX, PLANET_CY, RIM_A, RIM_B, "#111")
    ys = [r[0] for r in RIGHT_TABLE]
    for mirror in (False, True):
        def mx(x, mirror=mirror):
            return SIZE - x if mirror else x
        rows = [(y, right_edges(y)) for y in ys]
        black = [(mx(e[0]), y) for y, e in rows] + [(mx(e[5]), y) for y, e in reversed(rows)]
        cv.polygon(black, "#111")
        for i0, i1 in ((1, 2), (3, 4)):
            line = [(mx(e[i0]), y) for y, e in rows] + [(mx(e[i1]), y) for y, e in reversed(rows)]
            cv.polygon(line, "#fff")
    cv.ellipse(PLANET_CX, PLANET_CY, PLANET_A, PLANET_B, "#fff")
    # 青帯（楕円で切り取る）
    cv.add('<clipPath id="planetclip"><ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f"/></clipPath>'
           % (cv.px(PLANET_CX, PLANET_CY) + (PLANET_A * cv.s, PLANET_B * cv.s)))
    x0, y0 = cv.px(PLANET_CX - BLUE_HALF, PLANET_CY + PLANET_B)
    cv.add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#2a5bd7" clip-path="url(#planetclip)"/>'
           % (x0, y0, BLUE_HALF * 2 * cv.s, PLANET_B * 2 * cv.s))
    # ゾーンの境界
    for name, y0z, y1z in ZONES:
        if y0z > 0:
            a = cv.px(0, y0z)
            b = cv.px(SIZE, y0z)
            cv.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#e33" stroke-width="1" '
                   'stroke-dasharray="6,4"/>' % (a + b))
        cv.text(-2, (y0z + y1z) / 2, name, size=10, fill="#333", anchor="end",
                extra='transform="rotate(-90 %.1f %.1f)"' % cv.px(-4, (y0z + y1z) / 2))
    # 枠と目盛り
    cv.polygon([(0, 0), (SIZE, 0), (SIZE, SIZE), (0, SIZE)], "none", 'stroke="#555" stroke-width="1"')
    for v in range(0, 361, 60):
        cv.text(v, -8, str(v), size=9, fill="#555", anchor="middle")
        x, y = cv.px(SIZE, v)
        cv.text(x + 4, y + 3, str(v), size=9, fill="#555", raw=True)


def _selftest():
    # 下端の幅「黒15・白10・黒60・白10・黒15」を確かめる
    seq = [floor_color(x + 0.5, 5) for x in range(250, 360)]
    runs = []
    for c in seq:
        if runs and runs[-1][0] == c:
            runs[-1][1] += 1
        else:
            runs.append([c, 1])
    print(runs)
    print(floor_color(180, 305), floor_color(150, 305), floor_color(180, 355), floor_color(180, 100))


if __name__ == "__main__":
    _selftest()
