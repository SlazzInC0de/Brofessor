"""Original schematic digestive-system figure for Brofessor (hand-authored control points, no source image).
Same part keys and coordinate space as the old traced figure, so the sample lesson works unchanged."""
import json, math, sys

def catmull(ctrl, closed=True, n=10):
    pts = ctrl + ctrl[:3] if closed else [ctrl[0]] + ctrl + [ctrl[-1]]
    out = []
    rng = range(len(ctrl)) if closed else range(len(ctrl) - 1)
    for i in rng:
        p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
        for k in range(n):
            t = k / n; t2, t3 = t * t, t * t * t
            out.append([round(0.5 * (2*p1[j] + (-p0[j]+p2[j])*t + (2*p0[j]-5*p1[j]+4*p2[j]-p3[j])*t2 + (-p0[j]+3*p1[j]-3*p2[j]+p3[j])*t3)) for j in (0, 1)])
    if closed: out.append(out[0])
    else: out.append(list(ctrl[-1]))
    return out

def tube(path, w):
    """Closed outline of a tube of width w along an open path (both walls, rounded ends)."""
    c = catmull(path, closed=False, n=8)
    left, right = [], []
    for i, p in enumerate(c):
        a, b = c[max(0, i - 1)], c[min(len(c) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]; L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L * w / 2, dx / L * w / 2
        left.append([round(p[0] + nx), round(p[1] + ny)]); right.append([round(p[0] - nx), round(p[1] - ny)])
    return left + right[::-1] + [left[0]]

def wave(x0, x1, y, amp, waves, n=60):
    return [[round(x0 + (x1 - x0) * k / n), round(y + amp * math.sin(k / n * waves * 2 * math.pi))] for k in range(n + 1)]

def centroid(pls):
    pts = [p for pl in pls for p in pl]
    return [round(sum(p[0] for p in pts) / len(pts)), round(sum(p[1] for p in pts) / len(pts))]

cx = 596
# body: head, neck, shoulders, torso to hips (front view, outline only)
body = catmull([[cx, 46], [cx + 70, 70], [cx + 92, 150], [cx + 70, 235], [cx + 40, 280], [cx + 44, 380], [cx + 220, 440],
                [cx + 270, 520], [cx + 250, 760], [cx + 220, 1000], [cx + 260, 1250], [cx + 250, 1450], [cx + 160, 1555],
                [cx, 1520], [cx - 160, 1555], [cx - 250, 1450], [cx - 260, 1250], [cx - 220, 1000], [cx - 250, 760],
                [cx - 270, 520], [cx - 220, 440], [cx - 44, 380], [cx - 40, 280], [cx - 70, 235], [cx - 92, 150], [cx - 70, 70]], n=8)

org = {}
def add(name, outline, detail=()):
    outline = outline if isinstance(outline[0][0], list) else [outline]
    org[name] = {"outline": outline, "detail": [d for d in detail], "centroid": centroid(outline)}

# mouth: lips, low in the face
add("mouth", catmull([[cx - 30, 205], [cx, 196], [cx + 30, 205], [cx, 220]], n=8), [catmull([[cx - 26, 207], [cx, 209], [cx + 26, 207]], closed=False, n=6)])
# salivary glands: small lobed blob at the jaw (viewer's left)
add("glands", catmull([[cx - 70, 196], [cx - 48, 190], [cx - 38, 214], [cx - 48, 244], [cx - 70, 250], [cx - 84, 222]], n=8),
    [catmull([[cx - 72, 208], [cx - 58, 218], [cx - 64, 236]], closed=False, n=6)])
# esophagus: tube from the throat down to the stomach
add("esophagus", tube([[cx + 4, 236], [cx + 10, 420], [cx + 22, 620], [cx + 58, 772]], 26))
# liver: big wedge on the body's right (viewer's left), under the ribs
add("liver", catmull([[cx - 195, 800], [cx - 40, 765], [cx + 60, 790], [cx + 10, 850], [cx - 80, 925], [cx - 170, 945], [cx - 210, 880]], n=10),
    [catmull([[cx - 60, 800], [cx - 90, 870], [cx - 130, 925]], closed=False, n=6)])
# stomach: bean-shaped bag on the viewer's right, opening to the left at the bottom
add("stomach", catmull([[cx + 55, 785], [cx + 130, 760], [cx + 220, 790], [cx + 250, 870], [cx + 210, 945],
                        [cx + 120, 965], [cx + 40, 950], [cx + 70, 905], [cx + 120, 870], [cx + 90, 815]], n=8),
    [catmull([[cx + 140, 795], [cx + 200, 840], [cx + 210, 900]], closed=False, n=6),
     catmull([[cx + 110, 935], [cx + 170, 925], [cx + 205, 895]], closed=False, n=6)])
# gallbladder: small pear under the liver
add("gallbladder", catmull([[cx - 22, 885], [cx - 4, 890], [cx - 2, 914], [cx - 16, 922], [cx - 28, 905]], n=6))
# pancreas: long tapered shape tucked under the stomach
add("pancreas", catmull([[cx - 30, 985], [cx + 60, 972], [cx + 160, 966], [cx + 235, 974], [cx + 228, 990], [cx + 150, 992], [cx + 60, 1002], [cx - 25, 1006]], n=8))
# large intestine: up the viewer's left, across, down the right, then to the centre and the rectum
large_path = [[cx - 170, 1300], [cx - 200, 1170], [cx - 185, 1065], [cx, 1045], [cx + 185, 1065], [cx + 205, 1190],
              [cx + 185, 1300], [cx + 115, 1350], [cx + 45, 1358]]
haustra = []
c = catmull(large_path, closed=False, n=8)
for i in range(4, len(c) - 4, 7):
    a, b = c[i - 1], c[i + 1]; dx, dy = b[0] - a[0], b[1] - a[1]; L = math.hypot(dx, dy) or 1
    nx, ny = -dy / L * 22, dx / L * 22
    haustra.append([[round(c[i][0] + nx), round(c[i][1] + ny)], [round(c[i][0] - nx), round(c[i][1] - ny)]])
add("large", tube(large_path, 44), haustra)
# small intestine: coiled mass inside the large intestine's frame; outline + coils as detail
add("small", catmull([[cx - 140, 1110], [cx - 40, 1090], [cx + 80, 1092], [cx + 145, 1120], [cx + 150, 1220], [cx + 110, 1300],
                      [cx, 1312], [cx - 110, 1295], [cx - 150, 1210]], n=10),
    [wave(cx - 125, cx + 130, y, 11, 5) for y in (1130, 1175, 1220, 1265)])
# appendix: small finger hanging from the start of the large intestine
add("appendix", tube([[cx - 170, 1306], [cx - 176, 1360], [cx - 164, 1392]], 14))
# rectum: short tube at the bottom
add("rectum", [tube([[cx + 42, 1352], [cx + 24, 1420], [cx + 10, 1470]], 34)])

xs = [p[0] for pl in [body] for p in pl] + [p[0] for o in org.values() for pl in o["outline"] for p in pl]
ys = [p[1] for pl in [body] for p in pl] + [p[1] for o in org.values() for pl in o["outline"] for p in pl]
fig = {"bbox": [min(xs), min(ys), max(xs), max(ys)], "body": [body], "organs": org}
json.dump(fig, open(sys.argv[1], "w"), separators=(",", ":"))
print("bbox", fig["bbox"], {k: len(v["detail"]) for k, v in org.items()})
