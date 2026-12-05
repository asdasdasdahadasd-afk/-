# Arabic "common myths" explainer video generator.
# Pipeline: edge-tts (voice) -> Pillow (frames) -> ffmpeg (video + audio mix).
# Usage:  python generate_video.py            (full build -> final.mp4)
#         python generate_video.py --preview  (no internet; one PNG per scene)
import asyncio, glob, math, os, subprocess, sys, wave
from functools import lru_cache

import numpy as np
import arabic_reshaper
try:
    from bidi.algorithm import get_display
except ImportError:
    from bidi import get_display
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, SR = 1920, 1080, 30, 44100
VOICE = "ar-SA-HamedNeural"
RED = (220, 30, 30)
BOX = (700, 230, 1840, 780)  # drawing area (right side)
LW = 12

# ----------------------------------------------------------------- content
# (kind, narration, big red text). kind: myth / truth / fun
MYTHS = [
    ("ذاكرة السمكة", "fish", [
        ("myth", "يقولون إن ذاكرة السمكة ثلاث ثواني بس، وبعدها تنسى كل شي!", "3 ثواني بس؟"),
        ("myth", "يعني تلف الحوض وكل لفة تشوف شي جديد، صح؟ لا يا بعدي!", "غلط!"),
        ("truth", "الحقيقة إن الأسماك تتذكر أشياء لأشهر، مو ثواني.", "تتذكر لأشهر!"),
        ("truth", "العلماء درّبوا أسماك الذهب على أوقات الأكل، وصارت تعرفها.", "تعرف وقت الأكل"),
        ("truth", "وفي دراسة، أسماك تذكرت طريق الهروب من الشبكة بعد شهور طويلة.", "تذكرت بعد شهور"),
        ("fun", "ومعلومة ممتعة: سمك الرامي يقدر يميّز بين وجوه البشر!", "يميّز الوجوه!"),
    ]),
    ("نستخدم 10% من الدماغ", "brain", [
        ("myth", "يقولون إننا نستخدم عشرة بالمية بس من دماغنا!", "10% بس؟"),
        ("myth", "ولو نفتح الباقي نصير عباقرة زي أفلام هوليوود.", "خرافة هوليوود"),
        ("truth", "الحقيقة إن صور الدماغ تبيّن إننا نستخدم كل أجزائه تقريباً.", "نستخدمه كله!"),
        ("truth", "بعض الأجزاء تشتغل بوقت وبعضها بوقت ثاني، حتى وأنت نايم.", "حتى وقت النوم"),
        ("fun", "ومعلومة ممتعة: الدماغ وزنه حوالي اثنين بالمية من وزن الجسم.", "2% من وزنك"),
        ("fun", "بس يصرف حوالي عشرين بالمية من طاقة الجسم!", "20% من الطاقة"),
    ]),
    ("سور الصين من الفضاء", "wall", [
        ("myth", "يقولون إن سور الصين العظيم يبان من الفضاء بالعين المجردة.", "يبان من الفضاء؟"),
        ("truth", "الحقيقة إنه ما يبان بالعين المجردة من القمر أبداً.", "ما يبان من القمر"),
        ("truth", "حتى من المدار القريب صعب تشوفه، لأن عرضه كم متر بس.", "عرضه قليل"),
        ("truth", "ورائد الفضاء الصيني يانغ ليوي قال إنه ما شافه.", "رائد فضاء: ما شفته"),
        ("fun", "بس طوله فعلاً خرافي، أكثر من عشرين ألف كيلومتر.", "+20,000 كم"),
        ("fun", "وانبنى على مدى قرون طويلة، مو مرة وحدة.", "بُني عبر قرون"),
    ]),
    ("الصاعقة ما تضرب مرتين", "lightning", [
        ("myth", "يقولون إن الصاعقة ما تضرب نفس المكان مرتين.", "مرة وحدة بس؟"),
        ("truth", "الحقيقة إنها تضرب نفس المكان مرات كثيرة، خصوصاً الأماكن العالية.", "تتكرر!"),
        ("truth", "مبنى إمباير ستيت في نيويورك تضربه الصواعق حوالي عشرين مرة بالسنة.", "~20 مرة بالسنة"),
        ("truth", "لأن الصاعقة تدوّر أسهل طريق للأرض، وغالباً هو الأعلى.", "تختار الأعلى"),
        ("fun", "ومعلومة ممتعة: حرارة البرق أعلى من سطح الشمس بحوالي خمس مرات.", "أسخن من الشمس"),
        ("fun", "فلا تقف تحت شجرة وقت العاصفة!", "ابتعد عن الأشجار"),
    ]),
    ("الثور يكره الأحمر", "bull", [
        ("myth", "يقولون إن الثور يهيج لما يشوف اللون الأحمر.", "الأحمر يهيّجه؟"),
        ("truth", "الحقيقة إن الثيران ما تميّز اللون الأحمر زي ما نشوفه.", "ما يميّز الأحمر"),
        ("truth", "اللي يستفزها هو حركة القماش، مو لونه.", "الحركة هي السبب"),
        ("truth", "ولو حركت قماش أبيض بنفس الطريقة، بيهجم بعد.", "حتى الأبيض!"),
        ("fun", "ومعلومة ممتعة: الثيران ترى لونين أساسيين بس، مو ثلاثة زينا.", "لونين بس"),
        ("fun", "فالقماش الأحمر مجرد تقليد عند المصارعين.", "مجرد تقليد"),
    ]),
    ("الحلاقة تكثّف الشعر", "hair", [
        ("myth", "يقولون إذا حلقت شعرك يرجع أغلظ وأسود.", "الحلاقة تكثّف؟"),
        ("truth", "الحقيقة إن الحلاقة ما تأثر على جذر الشعرة تحت الجلد.", "الجذر ما يتأثر"),
        ("truth", "اللي يصير إن الشعرة المقصوصة تكون نهايتها مسطحة وحادة.", "نهاية حادة"),
        ("truth", "فتحسها أخشن، بس سماكتها نفسها.", "نفس السماكة"),
        ("fun", "ومعلومة ممتعة: الشعر ينمو حوالي سنتيمتر في الشهر.", "1 سم بالشهر"),
        ("fun", "وسرعة النمو تعتمد على الجينات والعمر، مو على الموس.", "الجينات تقرر"),
    ]),
    ("السكر يفرّط حركة الأطفال", "candy", [
        ("myth", "يقولون إن السكر يخلي الأطفال يفرطون حركة.", "السكر = طاقة زايدة؟"),
        ("truth", "الحقيقة إن الدراسات الكثيرة ما لقت علاقة مؤكدة.", "ما فيه علاقة"),
        ("truth", "في التجارب، الأطفال اللي ياخذون سكر وغيرهم نفس النتيجة.", "نفس النتيجة"),
        ("truth", "التأثير غالباً يجي من توقعات الأهل ومن أجواء الحفلات.", "التوقع يأثر"),
        ("fun", "وفي دراسة، أمهات اعتقدوا إن ولدهم أخذ سكر وهو ما أخذ، وحسّوه أنشط!", "وهم نفسي!"),
        ("fun", "لكن هذا ما يعني تكثر منه، السكر الزايد يضر الأسنان.", "الأسنان تتضرر"),
    ]),
    ("الخفاش أعمى", "bat", [
        ("myth", "يقولون إن الخفاش أعمى وما يشوف شي.", "الخفاش أعمى؟"),
        ("truth", "الحقيقة إن كل أنواع الخفافيش تقدر تشوف.", "كلها تشوف"),
        ("truth", "وكثير منها يعتمد على نظره عشان يتنقل لمسافات بعيدة.", "عيونها تشتغل"),
        ("truth", "وبعضها يضيف الصدى، يصدر صوت ويسمع ارتداده عشان يعرف وين الأشياء.", "رادار صوتي"),
        ("fun", "ومعلومة ممتعة: الخفاش هو الثديي الوحيد اللي يطير فعلاً.", "الثديي الطيار الوحيد"),
        ("fun", "يعني مو بس يشوف، كمان يطير ويصيد بالليل!", "نجم الليل"),
    ]),
]

SCENES = [dict(title="حقائق خاطئة", draw="bubble", kind="none",
               text="هلا والله! اليوم بنصحح ثمان خرافات تصدقها من زمان، جاهز؟",
               red="8 خرافات!")]
for title, draw, items in MYTHS:
    for kind, text, red in items:
        SCENES.append(dict(title=title, draw=draw, kind=kind, text=text, red=red))
SCENES.append(dict(title="شكراً لك", draw="star", kind="none",
                   text="هذي كانت ثمان خرافات، لو عجبك الفيديو شاركه مع ربعك، ونلتقي في حلقة ثانية!",
                   red="شكراً لك!"))

# ----------------------------------------------------------------- text helpers
def shape(t):
    return get_display(arabic_reshaper.reshape(t))


@lru_cache(maxsize=None)
def font(size):
    pats = ["NotoSansArabic-Bold.ttf", "NotoSansArabic*Bold*.ttf", "NotoSansArabic*.ttf",
            "NotoNaskhArabic-Bold.ttf", "NotoNaskhArabic*.ttf"]
    found = []
    for p in pats:
        found += glob.glob("/usr/share/fonts/**/" + p, recursive=True)
    if not found:
        sys.exit("Arabic font not found (install fonts-noto-core)")
    f = ImageFont.truetype(found[0], size, layout_engine=ImageFont.Layout.BASIC)
    try:
        f.set_variation_by_name("Bold")
    except Exception:
        pass
    return f


def wrap(d, text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        test = (cur + " " + w).strip()
        if d.textlength(shape(test), font=f) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

# ----------------------------------------------------------------- cartoon drawings
def make_helpers(d):
    x0, y0, x1, y1 = BOX
    w, h = x1 - x0, y1 - y0
    P = lambda fx, fy: (x0 + fx * w, y0 + fy * h)

    def ell(a, b, c, e, fill="white", width=LW):
        d.ellipse([*P(a, b), *P(c, e)], fill=fill, outline="black", width=width)

    def poly(pts, fill="white", width=LW):
        pp = [P(*p) for p in pts]
        d.polygon(pp, fill=fill)
        d.line(pp + [pp[0]], fill="black", width=width, joint="curve")

    def line(pts, width=LW, fill="black"):
        d.line([P(*p) for p in pts], fill=fill, width=width, joint="curve")

    def arrow(a, b):
        pa, pb = P(*a), P(*b)
        d.line([pa, pb], fill="black", width=LW)
        ang = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
        for s in (-0.5, 0.5):
            d.line([pb, (pb[0] - 45 * math.cos(ang + s), pb[1] - 45 * math.sin(ang + s))],
                   fill="black", width=LW)

    def dot(fx, fy, r=12, fill="black"):
        cx, cy = P(fx, fy)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)

    return P, ell, poly, line, arrow, dot


def star_pts(cx, cy, r1, r2):
    pts = []
    for i in range(10):
        r = r1 if i % 2 == 0 else r2
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def draw_scene_art(d, name):
    P, ell, poly, line, arrow, dot = make_helpers(d)
    if name == "fish":
        ell(.25, .25, .75, .75)
        poly([(.74, .5), (.92, .27), (.92, .73)])
        poly([(.45, .28), (.55, .08), (.63, .29)])
        dot(.38, .42)
        ell(.08, .25, .14, .35, width=8); ell(.15, .1, .2, .18, width=8)
        arrow((.05, .85), (.3, .66))
    elif name == "brain":
        ell(.27, .15, .56, .8, fill=(255, 190, 200)); ell(.44, .15, .73, .8, fill=(255, 190, 200))
        for fx, fy in [(.35, .35), (.35, .55), (.58, .35), (.58, .55)]:
            line([(fx, fy), (fx + .06, fy - .05), (fx + .1, fy + .03)], width=8)
        poly([(.47, .78), (.54, .78), (.53, .96), (.48, .96)], fill=(255, 190, 200))
        for a in (-.5, 0, .5):
            line([(.5 + .27 * math.sin(a), .1 - .2 * math.cos(a) + .2),
                  (.5 + .38 * math.sin(a), .1 - .3 * math.cos(a) + .2)], width=10)
        arrow((.92, .9), (.74, .6))
    elif name == "wall":
        ell(.05, .05, .27, .38, fill=(120, 190, 255))
        line([(.28, .88), (.4, .6), (.5, .78), (.62, .5), (.75, .72), (.92, .42)], width=26)
        line([(.28, .88), (.4, .6), (.5, .78), (.62, .5), (.75, .72), (.92, .42)], width=8, fill=(200, 140, 90))
        arrow((.3, .25), (.55, .45))
        d.text(P(.75, .2), shape("؟"), font=font(150), fill="black", anchor="mm")
    elif name == "lightning":
        for a, b, c, e in [(.1, .1, .4, .32), (.28, .02, .6, .3), (.5, .1, .8, .32)]:
            ell(a, b, c, e, fill=(225, 225, 235))
        poly([(.5, .35), (.4, .62), (.5, .62), (.42, .92), (.62, .55), (.52, .55), (.6, .35)],
             fill=(255, 210, 0))
        poly([(.74, .5), (.9, .5), (.9, .96), (.74, .96)], fill=(190, 190, 200))
        line([(.82, .5), (.82, .36)], width=10)
        arrow((.66, .7), (.73, .55))
    elif name == "bull":
        ell(.32, .33, .78, .73, fill=(160, 110, 70)); ell(.14, .36, .36, .64, fill=(160, 110, 70))
        line([(.17, .4), (.09, .24)]); line([(.33, .4), (.4, .24)])
        for lx in (.38, .46, .62, .7):
            line([(lx, .7), (lx, .93)], width=14)
        line([(.78, .45), (.86, .62)], width=10)
        dot(.22, .47)
        poly([(.84, .3), (.98, .36), (.96, .86), (.82, .8)], fill=RED)
        arrow((.62, .12), (.5, .3))
    elif name == "hair":
        ell(.3, .35, .7, .97, fill=(240, 190, 150))
        for i in range(9):
            x = .36 + .035 * i
            line([(x, .42), (x + (i - 4) * .012, .13)], width=9)
        poly([(.78, .12), (.97, .12), (.97, .24), (.78, .24)], fill=(200, 200, 210))
        poly([(.7, .14), (.78, .14), (.78, .22), (.7, .22)], fill=(150, 150, 160))
        arrow((.74, .45), (.6, .3))
    elif name == "candy":
        ell(.33, .05, .67, .62, fill=(255, 150, 200))
        ell(.4, .14, .6, .53, fill=(255, 220, 235), width=8)
        ell(.46, .24, .54, .43, fill=(255, 150, 200), width=8)
        line([(.5, .62), (.5, .96)], width=16)
        for ax, ay, bx, by in [(.75, .15, .85, .08), (.78, .35, .9, .35), (.2, .2, .1, .12), (.18, .42, .08, .45)]:
            line([(ax, ay), (bx, by)], width=10)
        arrow((.1, .85), (.4, .6))
    elif name == "bat":
        poly([(.44, .45), (.1, .22), (.17, .5), (.25, .44), (.3, .7), (.44, .62)], fill=(90, 90, 110))
        poly([(.56, .45), (.9, .22), (.83, .5), (.75, .44), (.7, .7), (.56, .62)], fill=(90, 90, 110))
        ell(.43, .35, .57, .8, fill=(90, 90, 110))
        ell(.43, .17, .57, .42, fill=(90, 90, 110))
        poly([(.43, .22), (.41, .06), (.48, .17)], fill=(90, 90, 110))
        poly([(.57, .22), (.59, .06), (.52, .17)], fill=(90, 90, 110))
        ell(.455, .24, .49, .3, width=6); ell(.51, .24, .545, .3, width=6)
        dot(.472, .27, 5); dot(.527, .27, 5)
        arrow((.1, .85), (.35, .6))
    elif name == "bubble":
        ell(.2, .05, .8, .65)
        for fx, fy, r in [(.3, .78, 24), (.24, .9, 15)]:
            cx, cy = P(fx, fy)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline="black", width=10, fill="white")
        d.text(P(.5, .35), shape("؟"), font=font(300), fill="black", anchor="mm")
    elif name == "star":
        poly([(p[0], p[1]) for p in
              [((x - BOX[0]) / (BOX[2] - BOX[0]), (y - BOX[1]) / (BOX[3] - BOX[1]))
               for x, y in star_pts(*P(.5, .5), 230, 100)]], fill=(255, 210, 0))


def draw_mark(d, kind):
    cx, cy = 1740, 310
    if kind == "myth":
        d.line([(cx - 55, cy - 55), (cx + 55, cy + 55)], fill=RED, width=26)
        d.line([(cx - 55, cy + 55), (cx + 55, cy - 55)], fill=RED, width=26)
    elif kind == "truth":
        d.line([(cx - 60, cy), (cx - 15, cy + 50), (cx + 65, cy - 55)], fill="black", width=26, joint="curve")
    elif kind == "fun":
        d.polygon(star_pts(cx, cy, 65, 28), fill=(255, 210, 0), outline="black")
        d.line(star_pts(cx, cy, 65, 28) + [star_pts(cx, cy, 65, 28)[0]], fill="black", width=8)


def render_bg(sc):
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    size = 140
    while size > 60 and d.textlength(shape(sc["title"]), font=font(size)) > 1700:
        size -= 8
    d.text((W / 2, 105), shape(sc["title"]), font=font(size), fill="black", anchor="mm")
    d.line([(160, 195), (W - 160, 195)], fill="black", width=10)
    draw_scene_art(d, sc["draw"])
    draw_mark(d, sc["kind"])
    # big red text (bottom right)
    for size in (110, 92, 76):
        f = font(size)
        lines = wrap(d, sc["red"], f, 1120)
        if len(lines) <= 2:
            break
    lh = int(size * 1.3)
    y = 915 - lh * (len(lines) - 1) / 2
    for ln in lines:
        d.text((1270, y), shape(ln), font=f, fill=RED, anchor="mm")
        y += lh
    return img

# ----------------------------------------------------------------- character
def make_sprite():
    S, w, h = 2, 520, 760
    im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = 7 * S
    skin = (240, 190, 150)
    sc = lambda pts: [(x * S, y * S) for x, y in pts]

    def poly(pts, fill):
        p = sc(pts)
        d.polygon(p, fill=fill)
        d.line(p + [p[0]], fill="black", width=lw, joint="curve")

    def circ(cx, cy, r, fill):
        d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=fill, outline="black", width=lw)

    poly([(215, 290), (305, 290), (300, 722), (220, 722)], (20, 20, 20))            # black shirt
    poly([(150, 290), (218, 296), (222, 722), (115, 722)], "white")                # coat left
    poly([(370, 290), (302, 296), (298, 722), (405, 722)], "white")                # coat right
    d.rectangle([240 * S, 250 * S, 280 * S, 300 * S], fill=skin, outline="black", width=lw)
    for cx, cy in [(165, 190), (150, 235), (170, 280), (355, 190), (370, 235), (350, 280), (185, 125), (335, 125)]:
        circ(cx, cy, 32, (15, 15, 15))                                              # curly hair
    circ(260, 170, 95, skin)                                                        # faceless head
    d.pieslice([160 * S, 60 * S, 360 * S, 260 * S], 180, 360, fill=RED, outline="black", width=lw)
    d.rounded_rectangle([235 * S, 146 * S, 415 * S, 172 * S], radius=12 * S, fill=RED, outline="black", width=lw)
    for (sx, sy), (hx, hy) in [((160, 320), (190, 545)), ((360, 320), (330, 545))]:  # arms
        d.line([(sx * S, sy * S), (hx * S, hy * S)], fill="black", width=50 * S)
        d.line([(sx * S, sy * S), (hx * S, hy * S)], fill="white", width=36 * S)
    d.rectangle([185 * S, 470 * S, 335 * S, 595 * S], fill=(70, 110, 200), outline="black", width=lw)  # book
    d.rectangle([200 * S, 485 * S, 320 * S, 580 * S], fill="white", outline="black", width=4 * S)
    for yy in (510, 535, 560):
        d.line([(215 * S, yy * S), (305 * S, yy * S)], fill="black", width=3 * S)
    circ(188, 545, 20, skin); circ(332, 545, 20, skin)                              # hands
    return im.resize((w, h), Image.LANCZOS)

# ----------------------------------------------------------------- audio
def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", path])
    return float(out.decode().strip())


async def tts_one(text, path):
    import edge_tts
    for attempt in range(4):
        try:
            await edge_tts.Communicate(text, VOICE).save(path)
            return
        except Exception as e:
            print("TTS retry", attempt, e)
            await asyncio.sleep(3)
    raise RuntimeError("TTS failed: " + text)


def read_wav(path):
    with wave.open(path) as wf:
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)


def make_music(seconds):
    t = np.arange(int(seconds * SR)) / SR
    out = np.zeros_like(t)
    chords = [[220, 261.63, 329.63], [174.61, 220, 261.63], [261.63, 329.63, 392], [196, 246.94, 293.66]]
    seg = 4.0
    for i in range(int(seconds / seg) + 1):
        s, e = int(i * seg * SR), min(int((i + 1) * seg * SR), len(t))
        if s >= len(t):
            break
        tt = t[s:e] - t[s]
        env = np.clip(np.minimum(tt / 0.8, (seg - tt) / 0.8), 0, 1)
        for f in chords[i % 4]:
            out[s:e] += (np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(np.pi * f * tt)) * env / 5
    return out / max(1e-9, np.abs(out).max())

# ----------------------------------------------------------------- main
def main():
    preview = "--preview" in sys.argv
    os.makedirs("build", exist_ok=True)
    sprite = make_sprite()
    angles = [a / 2 for a in range(-6, 7)]
    sprites = {a: sprite.rotate(a, resample=Image.BICUBIC, center=(260, 750)) for a in angles}

    if preview:
        for i, sc in enumerate(SCENES):
            bg = render_bg(sc)
            bg.paste(sprite, (110, 270), sprite)
            bg.save(f"build/preview_{i:02d}.png")
        print("preview done")
        return

    durs, wavs = [], []
    for i, sc in enumerate(SCENES):
        mp3, wav = f"build/s{i:02d}.mp3", f"build/s{i:02d}.wav"
        asyncio.run(tts_one(sc["text"], mp3))
        dur = probe(mp3) + 0.45
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-af", "apad",
                               "-t", f"{dur:.3f}", "-ar", str(SR), "-ac", "1", wav])
        durs.append(dur); wavs.append(wav)
        print(f"scene {i+1}/{len(SCENES)} {dur:.1f}s")
    total = sum(durs)
    print(f"total {total:.1f}s")

    voice = np.concatenate([read_wav(p) for p in wavs]).astype(np.float32) / 32768.0
    music = make_music(len(voice) / SR + 1)
    music = np.pad(music, (0, max(0, len(voice) - len(music))))[: len(voice)]
    mix = np.clip(voice + music * 0.07, -1, 1)
    with wave.open("build/mix.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((mix * 32767).astype(np.int16).tobytes())

    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                           "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                           "build/silent.mp4"], stdin=subprocess.PIPE)
    frame_no = 0
    for sc, dur in zip(SCENES, durs):
        bg = render_bg(sc)
        for _ in range(int(round(dur * FPS))):
            t = frame_no / FPS
            ang = round(math.sin(t * 2 * math.pi * 0.9) * 6) / 2
            bob = abs(math.sin(t * 2 * math.pi * 1.4)) * 26
            fr = bg.copy()
            spr = sprites[max(-3.0, min(3.0, ang))]
            fr.paste(spr, (110, int(270 - bob)), spr)
            ff.stdin.write(fr.tobytes())
            frame_no += 1
    ff.stdin.close(); ff.wait()

    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", "build/silent.mp4",
                           "-i", "build/mix.wav", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                           "-shortest", "final.mp4"])
    print("done: final.mp4")


if __name__ == "__main__":
    main()
