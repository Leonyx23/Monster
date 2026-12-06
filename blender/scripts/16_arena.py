import bpy
import bmesh
import math
import random
from mathutils import Vector, Matrix, Euler, noise

# 16_arena.py - Pump & Smash: Arena "Schmiede im Gewoelbekeller" (Dark Fantasy)
# Alles in COL_Arena (Kind von COL_PumpSmash). Einheiten m, Z oben, Boden-Oberkante z=0, Monster bei (0,0,0) blickt -Y.
# Technik: Quader/Bloecke als Flaechen -> Inset (Fugen, abgenutzte Kanten, Relief) -> Vertex-Farben "Color"
# (Rauschen, Fake-AO, Warmton an Flammen, Russ, Moos, Asche). Flammen: eigene Objekte FX_Flame_* (Ursprung = Flammenzentrum,
# gedrehte Tropfen-Zungen in 3 Materialien: Kern gelb / Mitte orange / Spitze rot).

bpy.ops.wm.save_mainfile()
_a = bpy.context.active_object
if _a is not None and _a.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")

PI = math.pi
rnd = random.Random(1616)
SX = 7.0          # halbe Raumbreite
ZS = 3.8          # Gewoelbe-Ansatz
VB = 2.3          # Gewoelbe-Hoehe ueber Ansatz (First = 6.1)
YB = 6.0          # Rueckwand
ARCH_C = [-4.4, 0.0, 4.4]
AW = 1.5
SPR = 2.0
REF_IN = Vector((0, -3.0, 2.0))

# ---------------------------------------------------------------- Collection
PS = bpy.data.collections["COL_PumpSmash"]
if "COL_Arena" in bpy.data.collections:
    AC = bpy.data.collections["COL_Arena"]
    for _ob in list(AC.objects):
        _me = _ob.data
        bpy.data.objects.remove(_ob, do_unlink=True)
        if _me is not None and _me.users == 0:
            bpy.data.meshes.remove(_me)
else:
    AC = bpy.data.collections.new("COL_Arena")
    PS.children.link(AC)

# ---------------------------------------------------------------- Materialien
MATS = {}


def mat(name, rgb, rough=0.8, metal=0.0, emit=0.0, vc=True):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(b.outputs["BSDF"], o.inputs["Surface"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Emission Strength"].default_value = 0.0
    if emit > 0:
        b.inputs["Base Color"].default_value = (rgb[0] * 0.25, rgb[1] * 0.25, rgb[2] * 0.25, 1.0)
        b.inputs["Emission Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        b.inputs["Emission Strength"].default_value = emit
    else:
        b.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        if vc:
            vcn = nt.nodes.new("ShaderNodeVertexColor")
            vcn.layer_name = "Color"
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs[0].default_value = 1.0
            mix.inputs[6].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
            nt.links.new(vcn.outputs["Color"], mix.inputs[7])
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    m.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    MATS[name] = m
    return m


mat("M_Arena_Floor", (0.66, 0.56, 0.47), 0.92)
mat("M_Arena_Wall", (0.68, 0.58, 0.49), 0.9)
mat("M_Arena_Wood", (0.64, 0.42, 0.24), 0.85)
mat("M_Arena_Iron", (0.52, 0.50, 0.50), 0.55, metal=0.35)
mat("M_Arena_Coal", (0.32, 0.29, 0.27), 0.8)
mat("M_Arena_Ember", (1.0, 0.30, 0.05), 0.5, emit=1.8)
mat("M_Arena_Flame", (1.0, 0.36, 0.04), 0.5, emit=2.8)
mat("M_Arena_FlameCore", (1.0, 0.70, 0.12), 0.5, emit=2.6)
mat("M_Arena_FlameTip", (0.95, 0.10, 0.01), 0.5, emit=2.4)
GROUPS = {"floor": "M_Arena_Floor", "wall": "M_Arena_Wall", "wood": "M_Arena_Wood",
          "iron": "M_Arena_Iron", "coal": "M_Arena_Coal", "ember": "M_Arena_Ember"}
OBNAME = {"floor": "Arena_Floor", "wall": "Arena_Walls", "wood": "Arena_Wood",
          "iron": "Arena_Iron", "coal": "Arena_Coal", "ember": "Arena_Embers"}

# ---------------------------------------------------------------- Fackeln / Flammen (Positionen vorab fuer Lichtfaerbung)
TORCHES = {
    "TorchBL": ((-2.2, 5.98, 2.3), (0, -1, 0)),
    "TorchBR": ((2.2, 5.98, 2.3), (0, -1, 0)),
}
BRAZIERS = {"BrazierL": (-3.3, 1.8), "BrazierR": (3.3, 1.8)}
FLAMEPOS = {}
for _k, (_wp, _n) in TORCHES.items():
    FLAMEPOS[_k] = Vector(_wp) + Vector(_n) * 0.4 + Vector((0, 0, 0.62))
for _k, (_bx, _by) in BRAZIERS.items():
    FLAMEPOS[_k] = Vector((_bx, _by, 1.42))
FLAMEPOS["Forge"] = Vector((4.4, 6.9, 1.25))
TORCH_F = [FLAMEPOS[k] for k in TORCHES]


def sstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def lit(p, g):
    ao = 1.0
    cor = min(SX - abs(p.x), YB - p.y)
    ao *= 0.70 + 0.30 * sstep(0.0, 1.3, cor)
    if p.z > 3.6:
        ao *= 1.0 - 0.3 * sstep(3.6, 6.0, p.z)
    dist = math.hypot(p.x, p.y - 1.0)
    fade = 1.0 - 0.55 * sstep(5.0, 11.0, dist)
    w = 0.0
    for fp in FLAMEPOS.values():
        d = (p - fp).length
        w += math.exp(-((d / 2.6) ** 2))
    w = min(w, 1.3)
    L = ao * fade * (0.62 + 0.75 * w)
    wc = min(w, 1.0)
    r = g * L * (1.06 + 0.30 * wc)
    gg = g * L * 0.98
    b = g * L * (0.84 - 0.30 * wc)
    return (min(r, 1.0), min(gg, 1.0), min(b, 1.0))


def tint(p):
    n1 = noise.noise(p * 1.15)
    n2 = noise.noise(p * 3.9 + Vector((7.0, 3.0, 1.0)))
    m = 1.0 + 0.24 * n1 + 0.12 * n2
    if p.y > 5.0:
        for f in TORCH_F:
            dx = p.x - f.x
            dz = p.z - f.z
            m *= 1.0 - 0.55 * math.exp(-((dx / 0.6) ** 2)) * math.exp(-(((dz - 0.8) / 1.0) ** 2))
    if p.z < 0.6:
        d1 = math.hypot(p.x - 4.4, p.y - 5.6)
        d2 = math.hypot(p.x + 3.3, p.y - 4.0)
        m *= 1.0 - 0.4 * math.exp(-((d1 / 1.9) ** 2)) - 0.3 * math.exp(-((d2 / 1.1) ** 2))
    m = max(m, 0.45)
    cor = min(SX - abs(p.x), YB - p.y)
    mo = sstep(0.15, 0.8, n1 * 0.6 + n2 * 0.4 + 0.3) * (1 - sstep(0.1, 0.8, p.z)) * (1 - sstep(0.2, 1.1, cor))
    return (m * (1 - 0.3 * mo), m * (1 - 0.05 * mo), m * (1 - 0.5 * mo))


# ---------------------------------------------------------------- bmesh-Gruppen
BM = {}


def getbm(k):
    if k not in BM:
        b = bmesh.new()
        b.loops.layers.float_color.new("Color")
        BM[k] = b
    return BM[k]


def paint(b, f, g, mul=1.0):
    lay = b.loops.layers.float_color["Color"]
    for lp in f.loops:
        p = lp.vert.co
        t = tint(p)
        c = lit(p, g * mul)
        lp[lay] = (min(c[0] * t[0], 1.0), min(c[1] * t[1], 1.0), min(c[2] * t[2], 1.0), 1.0)


def addface(k, pts, ref, away=False):
    b = getbm(k)
    vs = [b.verts.new(Vector(p)) for p in pts]
    try:
        f = b.faces.new(vs)
    except ValueError:
        for v in vs:
            b.verts.remove(v)
        return None
    if f.calc_area() < 1e-5:
        b.faces.remove(f)
        for v in vs:
            if v.is_valid and not v.link_faces:
                b.verts.remove(v)
        return None
    f.normal_update()
    d = f.normal.dot(Vector(ref) - f.calc_center_median())
    if (d < 0) != away:
        f.normal_flip()
    return f


def stone_pass(k, faces, g0, var=0.35, thick=0.035, depth=0.03, mortar=0.38, relief=0.0, relief_fn=None,
               bev2=None, bev2_ok=None, ash=0.0):
    b = getbm(k)
    faces = [f for f in faces if f is not None and f.is_valid]
    ring = []
    ring2 = []
    if thick > 0 and faces:
        r = bmesh.ops.inset_individual(b, faces=faces, thickness=thick, depth=depth, use_even_offset=True)
        ring = r["faces"]
    for f in faces:
        c = f.calc_center_median()
        off = relief_fn(c) if relief_fn is not None else (rnd.random() - 0.35) * relief
        if off != 0.0:
            f.normal_update()
            n = f.normal.copy()
            for v in f.verts:
                v.co += n * off
    if bev2 is not None:
        sub = [f for f in faces if bev2_ok is None or bev2_ok(f.calc_center_median())]
        if sub:
            r2 = bmesh.ops.inset_individual(b, faces=sub, thickness=bev2[0], depth=bev2[1], use_even_offset=True)
            ring2 = r2["faces"]
    for f in faces:
        c = f.calc_center_median()
        n = noise.noise(c * 0.9)
        g = g0 * (1.0 + var * (rnd.random() - 0.5) * 1.2 + var * 0.5 * n)
        if rnd.random() < 0.06:
            g *= 0.7
        paint(b, f, g)
    for f in ring:
        gm = g0 * mortar
        if ash > 0 and rnd.random() < ash:
            gm = g0 * mortar * 2.4
        paint(b, f, gm)
    for f in ring2:
        c = f.calc_center_median()
        paint(b, f, g0 * 0.9 * (1.0 + 0.25 * noise.noise(c * 1.3)))


def prim(k, kind, loc, size, rot=(0, 0, 0), g=0.7, seg=8, r2=1.0, G=None, var=0.12):
    b = getbm(k)
    M = Matrix.Translation(Vector(loc)) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal(Vector((size[0], size[1], size[2], 1.0)))
    if G is not None:
        M = G @ M
    if kind == "cube":
        r = bmesh.ops.create_cube(b, size=1.0, matrix=M)
    elif kind == "ico":
        r = bmesh.ops.create_icosphere(b, subdivisions=1, radius=0.5, matrix=M)
    else:
        r = bmesh.ops.create_cone(b, cap_ends=True, cap_tris=False, segments=seg, radius1=0.5,
                                  radius2=0.5 * (0.0 if kind == "cone" else r2), depth=1.0, matrix=M)
    fs = set()
    for v in r["verts"]:
        for f in v.link_faces:
            fs.add(f)
    for f in fs:
        paint(b, f, g * (1.0 + var * (rnd.random() - 0.5) * 2))
    return fs


def torus(k, loc, rot, R, r, g, n=6, m=3, G=None):
    b = getbm(k)
    M = Matrix.Translation(Vector(loc)) @ Euler(rot).to_matrix().to_4x4()
    if G is not None:
        M = G @ M
    vv = []
    for i in range(n):
        a = 2 * PI * i / n
        row = []
        for j in range(m):
            t = 2 * PI * j / m
            rr = R + r * math.cos(t)
            row.append(b.verts.new(M @ Vector((rr * math.cos(a), rr * math.sin(a), r * math.sin(t)))))
        vv.append(row)
    for i in range(n):
        for j in range(m):
            f = b.faces.new([vv[i][j], vv[(i + 1) % n][j], vv[(i + 1) % n][(j + 1) % m], vv[i][(j + 1) % m]])
            paint(b, f, g)


def chain(k, top, length, g=0.55, yaw=0.0):
    n = int(length / 0.1)
    G = Matrix.Translation(Vector(top)) @ Euler((0, 0, yaw)).to_matrix().to_4x4()
    for i in range(n):
        z = -0.06 - i * 0.1
        rot = (PI / 2, 0, 0) if i % 2 == 0 else (PI / 2, 0, PI / 2)
        torus(k, (0, 0, z), rot, 0.05, 0.015, g, 5, 3, G)


# ---------------------------------------------------------------- Mauerwerk
def xcuts(lo, hi, cs, w, wid, fine=0.3):
    brk = sorted([c - w for c in cs] + [c + w for c in cs])
    xs = [lo]
    x = lo
    first = True
    while x < hi - 1e-6:
        inzone = any(abs(x + 0.01 - c) < w for c in cs)
        step = fine if inzone else rnd.uniform(wid[0], wid[1])
        if first and not inzone:
            step = rnd.uniform(0.3, wid[1])
        first = False
        nx = x + step
        for bk in brk:
            if x + 1e-6 < bk < nx + 1e-6:
                nx = bk
                break
        nx = min(nx, hi)
        if hi - nx < 0.25:
            nx = hi
        xs.append(nx)
        x = nx
    return xs


def arch_h(x, c, w, spr):
    u = min(abs(x - c), w)
    return spr + math.sqrt(max(0.0, 4 * w * w - (w + u) ** 2))


def block_wall(k, lo, hi, topfn, pt, ref, g0, cs=(), w=1.5, spr=2.0, rowh=0.6, wid=(0.65, 1.15),
               fine=0.3, inset=True, thick=0.035, depth=0.03, var=0.4, relief=0.03):
    faces = []
    z = 0.0
    maxtop = max(topfn(lo + (hi - lo) * i / 40.0) for i in range(41))
    while z < maxtop - 0.02:
        h = rowh * rnd.uniform(0.8, 1.2)
        z1 = z + h
        xs = xcuts(lo, hi, cs, w, wid, fine)
        for i in range(len(xs) - 1):
            xa, xb = xs[i], xs[i + 1]
            xm = 0.5 * (xa + xb)
            reg = None
            for c in cs:
                if abs(xm - c) < w:
                    reg = c
            ba = bb = z
            if reg is not None:
                ba = max(z, arch_h(xa, reg, w, spr))
                bb = max(z, arch_h(xb, reg, w, spr))
            ta = min(z1, topfn(xa))
            tb = min(z1, topfn(xb))
            if (ta - ba < 0.05) and (tb - bb < 0.05):
                continue
            ba = min(ba, ta - 0.03)
            bb = min(bb, tb - 0.03)
            f = addface(k, [pt(xa, ba), pt(xb, bb), pt(xb, tb), pt(xa, ta)], ref)
            if f is not None:
                faces.append(f)
        z = z1
    if inset:
        stone_pass(k, faces, g0, var=var, thick=thick, depth=depth, relief=relief)
    else:
        b = getbm(k)
        for f in faces:
            paint(b, f, g0 * (1.0 + 0.3 * (rnd.random() - 0.5)))
    return faces


def ceilz(x):
    return ZS + VB * math.sqrt(max(0.0, 1.0 - (x / SX) ** 2))


def arch_ring(c, y, w, spr, band, g, N=7):
    Ro = 2 * w + band
    phio = math.acos(w / Ro)
    phii = math.radians(60)
    ring = []
    for side in (1, -1):
        for i in range(N):
            t0, t1 = i / N, (i + 1) / N
            pts = []
            for (t, rr, ph) in ((t0, 2 * w, phii), (t1, 2 * w, phii), (t1, Ro, phio), (t0, Ro, phio)):
                a = ph * t
                x = c + (-w + rr * math.cos(a)) if side == 1 else c + (w - rr * math.cos(a))
                pts.append((x, y, spr + rr * math.sin(a)))
            ring.append(addface("wall", pts, REF_IN))
    stone_pass("wall", ring, g, var=0.35, thick=0.03, depth=0.03, relief=0.02)


def build_shell():
    # Rueckwand Schicht 1 (mit 3 spitzen Bogen)
    block_wall("wall", -SX, SX, ceilz, lambda u, z: Vector((u, YB, z)), REF_IN, 0.68,
               cs=ARCH_C, w=AW, spr=SPR, rowh=0.62)
    # Seitenwaende
    for sx in (-1, 1):
        block_wall("wall", -6.0, YB, lambda u: ZS, lambda u, z, sx=sx: Vector((sx * SX, u, z)), REF_IN, 0.66,
                   rowh=0.62, wid=(0.7, 1.2))
    # Bogenringe + Laibung + Kaempfer
    for c in ARCH_C:
        arch_ring(c, YB - 0.09, AW, SPR, 0.45, 0.74)
        for side in (-1, 1):
            prim("wall", "cube", (c + side * (AW + 0.2), YB - 0.07, SPR - 0.1), (0.62, 0.22, 0.24), g=0.74)
        sof = []
        ref_o = Vector((c, YB + 0.4, 0.4))
        phii = math.radians(60)
        for side in (1, -1):
            for i in range(10):
                a0 = phii * i / 10
                a1 = phii * (i + 1) / 10
                xs_ = []
                for a in (a0, a1):
                    x = c + (-AW + 2 * AW * math.cos(a)) if side == 1 else c + (AW - 2 * AW * math.cos(a))
                    xs_.append((x, SPR + 2 * AW * math.sin(a)))
                f = addface("wall", [(xs_[0][0], YB, xs_[0][1]), (xs_[1][0], YB, xs_[1][1]),
                                     (xs_[1][0], YB + 0.8, xs_[1][1]), (xs_[0][0], YB + 0.8, xs_[0][1])], ref_o)
                sof.append(f)
        for side in (-1, 1):
            x = c + side * AW
            sof.append(addface("wall", [(x, YB, 0), (x, YB + 0.8, 0), (x, YB + 0.8, SPR), (x, YB, SPR)], ref_o))
        stone_pass("wall", sof, 0.5, var=0.3, thick=0.03, depth=0.02)
    # zweite, dunklere Schicht (Tiefe)
    block_wall("wall", -SX, SX, ceilz, lambda u, z: Vector((u, 8.0, z)), REF_IN, 0.5,
               cs=ARCH_C, w=1.0, spr=SPR, rowh=1.1, wid=(1.4, 2.4), fine=0.5, inset=False)
    # ferne Wand mit dunklem Spitzbogen + Rahmen (schwach sichtbar hinter dem Monster)
    slab = addface("wall", [(-SX, 10.5, 0), (SX, 10.5, 0), (SX, 10.5, 6.0), (-SX, 10.5, 6.0)], REF_IN)
    paint(getbm("wall"), slab, 0.32)
    fw, fs_ = 1.2, 1.5
    poly = [(-fw, 10.4, 0), (fw, 10.4, 0)]
    for i in range(0, 9):
        a = math.radians(60) * i / 8
        poly.append((-fw + 2 * fw * math.cos(a), 10.4, fs_ + 2 * fw * math.sin(a)))
    for i in range(7, -1, -1):
        a = math.radians(60) * i / 8
        poly.append((fw - 2 * fw * math.cos(a), 10.4, fs_ + 2 * fw * math.sin(a)))
    dark = addface("wall", poly, REF_IN)
    if dark is not None:
        paint(getbm("wall"), dark, 0.07)
    arch_ring(0.0, 10.36, fw, fs_, 0.4, 0.55, N=5)
    # Gewoelbe
    nth = 18
    ys = [-5.0 + i * 1.1 for i in range(11)]
    vf = []
    for i in range(nth):
        t0, t1 = PI * i / nth, PI * (i + 1) / nth
        x0, z0 = -SX * math.cos(t0), ZS + VB * math.sin(t0)
        x1, z1 = -SX * math.cos(t1), ZS + VB * math.sin(t1)
        for j in range(len(ys) - 1):
            vf.append(addface("wall", [(x0, ys[j], z0), (x1, ys[j], z1), (x1, ys[j + 1], z1), (x0, ys[j + 1], z0)],
                              Vector((0, 0, 0.5))))
    stone_pass("wall", vf, 0.55, var=0.4, thick=0.04, depth=0.02, relief=0.02)
    # Boden: unregelmaessige Bodenplatten, Oberkante z=0 (nahe dem Ursprung exakt eben), abgenutzte Kanten, Relief
    ff = []
    y = -8.0
    while y < 10.5:
        hy = rnd.uniform(0.5, 1.5)
        if y + hy > 10.15:
            hy = 10.5 - y
        x = -SX
        while x < SX - 1e-6:
            wdt = rnd.uniform(0.5, 1.9)
            if SX - (x + wdt) < 0.5:
                wdt = SX - x
            xa, xb, ya, yb = x, x + wdt, y, y + hy

            def sh():
                return rnd.uniform(0.0, 0.07)
            pts = [(xa + sh(), ya + sh(), -0.025), (xb - sh(), ya + sh(), -0.025),
                   (xb - sh(), yb - sh(), -0.025), (xa + sh(), yb - sh(), -0.025)]
            ff.append(addface("floor", pts, Vector((0, 0, 5))))
            x += wdt
        y += hy

    def floor_relief(c):
        return -rnd.random() * 0.025 * sstep(2.6, 5.5, math.hypot(c.x, c.y))
    stone_pass("floor", ff, 0.62, var=0.8, thick=0.045, depth=0.015, mortar=0.3, relief_fn=floor_relief,
               bev2=(0.04, 0.008), bev2_ok=lambda c: math.hypot(c.x, c.y - 2.0) < 7.5, ash=0.3)
    # Risse, Asche- und Russflecken (flache Decals knapp ueber den Platten)
    for i in range(9):
        px, py = rnd.uniform(-5.5, 5.5), rnd.uniform(-5.0, 8.0)
        ang = rnd.uniform(0, 2 * PI)
        for s in range(6):
            ln = rnd.uniform(0.25, 0.55)
            na = ang + rnd.uniform(-0.6, 0.6)
            qx, qy = px + math.cos(na) * ln, py + math.sin(na) * ln
            nx_, ny_ = -math.sin(na) * 0.012, math.cos(na) * 0.012
            f = addface("floor", [(px + nx_, py + ny_, 0.002), (qx + nx_, qy + ny_, 0.002),
                                  (qx - nx_, qy - ny_, 0.002), (px - nx_, py - ny_, 0.002)], Vector((0, 0, 5)))
            if f is not None:
                paint(getbm("floor"), f, 0.05)
            px, py, ang = qx, qy, na
    for i in range(22):
        if i < 12:
            cx_, cy_ = rnd.uniform(2.5, 6.0), rnd.uniform(4.0, 6.0)
        elif i < 17:
            cx_, cy_ = rnd.uniform(-4.4, -2.4), rnd.uniform(3.0, 5.0)
        else:
            cx_, cy_ = rnd.uniform(-5.5, 5.5), rnd.uniform(-4.0, 6.0)
        rad = rnd.uniform(0.12, 0.38)
        pts = []
        for s in range(7):
            a = 2 * PI * s / 7
            rr = rad * rnd.uniform(0.6, 1.1)
            pts.append((cx_ + rr * math.cos(a), cy_ + rr * math.sin(a), 0.002))
        f = addface("floor", pts, Vector((0, 0, 5)))
        if f is not None:
            paint(getbm("floor"), f, 0.85 if i % 3 else 0.09)


# ---------------------------------------------------------------- Details
def beam(y, z=4.5, th=0.34):
    prim("wood", "cube", (0, y, z), (SX * 2 + 0.4, th, th + 0.04), g=0.5, var=0.2)
    for sx in (-1, 1):
        prim("iron", "cube", (sx * 3.2, y, z), (0.08, th + 0.06, th + 0.1), g=0.45)
        prim("iron", "cube", (sx * 0.6, y, z), (0.08, th + 0.06, th + 0.1), g=0.45)


def torch(tag, wp, n):
    wp = Vector(wp)
    n = Vector(n)
    ax = abs(n.x)
    ay = abs(n.y)
    prim("iron", "cube", wp + n * 0.02 + Vector((0, 0, -0.25)),
         (0.04 + (1 - ax) * 0.2, 0.04 + (1 - ay) * 0.2, 0.36), g=0.5)
    tip = wp + n * 0.4
    arm = wp + n * 0.2 + Vector((0, 0, -0.3))
    prim("iron", "cube", arm, (0.06 + ax * 0.34, 0.06 + ay * 0.34, 0.06), g=0.5)
    prim("wood", "cyl", tip + Vector((0, 0, 0.0)), (0.07, 0.07, 0.7), g=0.55, seg=6)
    prim("iron", "cone", tip + Vector((0, 0, 0.3)), (0.28, 0.28, 0.2), rot=(PI, 0, 0), g=0.5, seg=8)
    prim("coal", "cyl", tip + Vector((0, 0, 0.36)), (0.13, 0.13, 0.12), g=0.6, seg=6)
    prim("ember", "cyl", tip + Vector((0, 0, 0.43)), (0.12, 0.12, 0.02), seg=6)


FLAMES = []


def tongue(b, cx, cy, base, h, r, bend, twist, bdir, nseg=6):
    ts = [0.0, 0.2, 0.42, 0.66, 0.86]
    fr = [0.7, 1.0, 0.88, 0.58, 0.26]
    rings = []
    for t, f_ in zip(ts, fr):
        ox = cx + bend * h * t * t * math.cos(bdir)
        oy = cy + bend * h * t * t * math.sin(bdir)
        vs = []
        for k in range(nseg):
            a = 2 * PI * k / nseg + twist * t
            vs.append(b.verts.new((ox + r * f_ * math.cos(a), oy + r * f_ * math.sin(a), base + t * h)))
        rings.append(vs)
    tip = b.verts.new((cx + bend * h * math.cos(bdir), cy + bend * h * math.sin(bdir), base + h))

    def mi(t):
        return 0 if t < 0.3 else (1 if t < 0.62 else 2)
    for i in range(len(rings) - 1):
        tm = 0.5 * (ts[i] + ts[i + 1])
        for k in range(nseg):
            f = b.faces.new([rings[i][k], rings[i][(k + 1) % nseg], rings[i + 1][(k + 1) % nseg], rings[i + 1][k]])
            f.material_index = mi(tm)
    for k in range(nseg):
        f = b.faces.new([rings[-1][k], rings[-1][(k + 1) % nseg], tip])
        f.material_index = 2
    f = b.faces.new(rings[0][::-1])
    f.material_index = 0


def flame(name, pos, scale=1.0, big=False):
    b = bmesh.new()
    s = scale
    if big:
        specs = [(0, 0, 0.95, 0.2, 0.15, 1.4, 0.3), (0.45, 0.1, 0.7, 0.15, -0.2, -1.2, 2.0),
                 (-0.5, -0.05, 0.75, 0.16, 0.2, 1.0, 3.5), (0.15, -0.3, 0.55, 0.13, 0.25, 0.9, 5.0),
                 (-0.2, 0.3, 0.6, 0.14, -0.15, -0.9, 1.0), (0.7, -0.25, 0.45, 0.11, 0.2, 1.1, 4.2),
                 (-0.75, 0.2, 0.5, 0.12, -0.2, -1.0, 0.2)]
        base = -0.28
    else:
        specs = [(0, 0, 0.5, 0.11, 0.18, 1.2, 0.5), (0.05 * s, 0.03 * s, 0.3, 0.065, -0.25, -1.0, 2.6),
                 (-0.04 * s, -0.03 * s, 0.26, 0.055, 0.2, 0.8, 4.2)]
        base = -0.2
    for (cx, cy, h, r, bend, tw, bd) in specs:
        tongue(b, cx * (1 if big else 1), cy, base * s, h * s, r * s, bend, tw, bd)
    me = bpy.data.meshes.new(name)
    b.to_mesh(me)
    b.free()
    me.materials.append(MATS["M_Arena_FlameCore"])
    me.materials.append(MATS["M_Arena_Flame"])
    me.materials.append(MATS["M_Arena_FlameTip"])
    ob = bpy.data.objects.new(name, me)
    AC.objects.link(ob)
    ob.location = pos
    ob.visible_shadow = False
    FLAMES.append(ob)


def stone_box(k, c, size, g0, cell=0.45, top=True):
    sx, sy, sz = size
    cx, cy, cz = c
    faces = []
    cen = Vector(c)

    def grid(p0, du, dv, nu, nv):
        for i in range(nu):
            for j in range(nv):
                a = Vector(p0) + du * (i / nu) + dv * (j / nv)
                b_ = Vector(p0) + du * ((i + 1) / nu) + dv * (j / nv)
                c_ = Vector(p0) + du * ((i + 1) / nu) + dv * ((j + 1) / nv)
                d_ = Vector(p0) + du * (i / nu) + dv * ((j + 1) / nv)
                faces.append(addface(k, [a, b_, c_, d_], cen, away=True))

    x0, x1, y0, y1, z0, z1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2, cz - sz / 2, cz + sz / 2
    grid((x0, y0, z0), Vector((sx, 0, 0)), Vector((0, 0, sz)), max(1, round(sx / cell)), max(1, round(sz / cell)))
    grid((x0, y1, z0), Vector((sx, 0, 0)), Vector((0, 0, sz)), max(1, round(sx / cell)), max(1, round(sz / cell)))
    grid((x0, y0, z0), Vector((0, sy, 0)), Vector((0, 0, sz)), max(1, round(sy / cell)), max(1, round(sz / cell)))
    grid((x1, y0, z0), Vector((0, sy, 0)), Vector((0, 0, sz)), max(1, round(sy / cell)), max(1, round(sz / cell)))
    if top:
        grid((x0, y0, z1), Vector((sx, 0, 0)), Vector((0, sy, 0)), max(1, round(sx / cell)), max(1, round(sy / cell)))
    stone_pass(k, faces, g0, var=0.35, thick=0.03, depth=0.03, relief=0.02)


def build_props():
    # Balken + Ketten
    for y in (-1.5, 1.8, 4.6):
        beam(y)
    for (x, y) in ((-4.5, 1.8), (4.5, 1.8), (-2.2, 4.6), (2.2, 4.6)):
        chain("iron", (x, y, 4.3), 1.9, yaw=rnd.uniform(0, PI))
        torus("iron", (x, y, 4.3 - 1.95), (0, PI / 2, 0), 0.09, 0.02, 0.5, 6, 3)
    # Ferne Silhouetten hinter dem Monster: Balken + haengende Kette + Saeulen + glimmende Glutschale
    prim("wood", "cube", (0.0, 9.0, 4.6), (4.6, 0.3, 0.3), g=0.4)
    for sx in (-1, 1):
        prim("wall", "cube", (sx * 2.3, 9.0, 2.4), (0.5, 0.5, 4.8), g=0.4)
    chain("iron", (0.35, 9.0, 4.45), 2.6, g=0.5, yaw=0.7)
    for i in range(3):
        a = i * 2 * PI / 3 + 0.4
        prim("iron", "cube", (-0.3 + 0.17 * math.cos(a), 9.5 + 0.17 * math.sin(a), 0.33), (0.05, 0.05, 0.66), g=0.4)
    prim("iron", "cone", (-0.3, 9.5, 0.72), (0.55, 0.55, 0.24), rot=(PI, 0, 0), g=0.4, seg=8)
    prim("ember", "cyl", (-0.3, 9.5, 0.85), (0.46, 0.46, 0.03), seg=8)
    for i in range(4):
        a = i * PI / 2
        prim("coal", "ico", (-0.3 + 0.13 * math.cos(a), 9.5 + 0.13 * math.sin(a), 0.86), (0.1, 0.1, 0.07), g=0.5)
    # Fackeln
    for tag, (wp, n) in TORCHES.items():
        torch(tag, wp, n)
        flame("FX_Flame_" + tag, FLAMEPOS[tag], 1.0)
    # Standfeuerschalen (Brazier)
    for tag, (bx, by) in BRAZIERS.items():
        for i in range(3):
            a = i * 2 * PI / 3 + 0.5
            prim("iron", "cube", (bx + 0.24 * math.cos(a), by + 0.24 * math.sin(a), 0.47), (0.07, 0.07, 0.94), g=0.45)
        prim("iron", "cyl", (bx, by, 0.5), (0.5, 0.5, 0.05), g=0.45, seg=8)
        prim("iron", "cone", (bx, by, 1.0), (0.8, 0.8, 0.34), rot=(PI, 0, 0), g=0.5, seg=8)
        prim("iron", "cyl", (bx, by, 1.17), (0.86, 0.86, 0.05), g=0.5, seg=8)
        prim("ember", "cyl", (bx, by, 1.13), (0.66, 0.66, 0.03), seg=8)
        for i in range(5):
            a = i * 2 * PI / 5
            prim("coal", "ico", (bx + 0.2 * math.cos(a), by + 0.2 * math.sin(a), 1.17), (0.12, 0.12, 0.08), g=0.5)
        flame("FX_Flame_" + tag, FLAMEPOS[tag], 1.3)
    # Esse in der rechten Nische
    fx, fy = 4.4, 6.9
    stone_box("wall", (fx, fy, 0.45), (2.4, 1.7, 0.9), 0.62, top=False)
    for (dx, dy, sx_, sy_) in ((0, -0.8, 2.5, 0.2), (0, 0.8, 2.5, 0.2), (-1.15, 0, 0.2, 1.5), (1.15, 0, 0.2, 1.5)):
        prim("wall", "cube", (fx + dx, fy + dy, 0.97), (sx_, sy_, 0.14), g=0.62)
    prim("coal", "cube", (fx, fy, 0.92), (2.1, 1.4, 0.06), g=0.5)
    prim("ember", "cube", (fx, fy, 0.97), (1.8, 1.1, 0.04))
    prim("wall", "cone", (fx, fy + 0.35, 3.3), (2.6, 2.0, 2.0), rot=(0, 0, PI / 4), g=0.5, seg=4, r2=0.5)
    for sx in (-1, 1):
        prim("iron", "cube", (fx + sx * 1.05, fy - 0.2, 1.7), (0.1, 0.1, 1.5), g=0.45)
    prim("iron", "cube", (fx, fy - 0.2, 2.45), (2.2, 0.1, 0.1), g=0.45)
    flame("FX_Flame_Forge", FLAMEPOS["Forge"], 1.0, big=True)
    # Amboss auf Stumpf
    ax_, ay_ = -3.3, 4.0
    G = Matrix.Translation(Vector((ax_, ay_, 0))) @ Euler((0, 0, 0.45)).to_matrix().to_4x4()
    prim("wood", "cyl", (0, 0, 0.275), (0.8, 0.8, 0.55), g=0.5, seg=10, G=G)
    prim("iron", "cube", (0, 0, 0.62), (0.55, 0.32, 0.14), g=0.42, G=G)
    prim("iron", "cube", (0, 0, 0.81), (0.28, 0.22, 0.24), g=0.42, G=G)
    prim("iron", "cube", (0, 0, 1.0), (0.95, 0.34, 0.14), g=0.5, G=G)
    prim("iron", "cone", (0.72, 0, 1.0), (0.2, 0.3, 0.5), rot=(0, PI / 2, 0), g=0.5, seg=6, G=G)
    G2 = Matrix.Translation(Vector((-2.5, 3.3, 0.0))) @ Euler((0, 0, 0.6)).to_matrix().to_4x4()
    prim("wood", "cyl", (0, 0, 0.04), (0.05, 0.05, 0.6), rot=(0, PI / 2, 0), g=0.55, seg=6, G=G2)
    prim("iron", "cube", (0.3, 0, 0.07), (0.16, 0.1, 0.1), g=0.45, G=G2)
    # Faesser
    for (bx, by) in ((-2.9, 5.2), (-3.7, 5.0), (2.9, 5.1)):
        prim("wood", "cyl", (bx, by, 0.45), (0.8, 0.8, 0.9), g=0.55, seg=10, r2=1.0)
        prim("wood", "cyl", (bx, by, 0.45), (0.92, 0.92, 0.5), g=0.55, seg=10)
        for hz in (0.12, 0.45, 0.78):
            prim("iron", "cyl", (bx, by, hz), (0.94 if hz == 0.45 else 0.86, 0.94 if hz == 0.45 else 0.86, 0.06),
                 g=0.45, seg=10)
    # Waffenstaender vor dem linken Bogen (zeigt nach -Y)
    rx, ry = -4.7, 5.55
    for dx in (-1.05, 1.05):
        prim("wood", "cube", (rx + dx, ry, 0.9), (0.12, 0.12, 1.8), g=0.5)
    for wz in (0.65, 1.3):
        prim("wood", "cube", (rx, ry - 0.02, wz), (2.3, 0.1, 0.1), g=0.5)
    for i in range(5):
        wxx = rx - 0.8 + i * 0.4
        if i % 2 == 0:
            prim("iron", "cube", (wxx, ry - 0.1, 1.0), (0.05, 0.012, 0.95), g=0.62)
            prim("iron", "cube", (wxx, ry - 0.1, 0.5), (0.2, 0.03, 0.04), g=0.45)
            prim("wood", "cube", (wxx, ry - 0.1, 0.4), (0.04, 0.04, 0.18), g=0.45)
        else:
            prim("wood", "cyl", (wxx, ry + 0.12, 1.1), (0.04, 0.04, 2.2), g=0.55, seg=5)
            prim("iron", "cone", (wxx, ry + 0.12, 2.3), (0.06, 0.06, 0.22), g=0.62, seg=4)
    prim("wood", "cyl", (rx + 0.95, ry + 0.2, 0.8), (0.05, 0.05, 1.5), rot=(0.1, 0, 0), g=0.5, seg=5)
    prim("iron", "cube", (rx + 0.95, ry + 0.22, 1.45), (0.3, 0.04, 0.26), g=0.6)
    # Kohle verstreut (viel nahe der Esse)
    for i in range(36):
        if i < 20:
            x = rnd.uniform(1.8, 6.0)
            y = rnd.uniform(4.2, 5.9)
        elif i < 28:
            x = rnd.uniform(-4.5, -2.3)
            y = rnd.uniform(2.6, 4.6)
        else:
            x = rnd.uniform(-5.5, 5.5)
            y = rnd.uniform(-1.0, 5.6)
            if abs(x) < 2.6 and y < 3.0:
                x = math.copysign(rnd.uniform(3.0, 6.2), x)
        s = rnd.uniform(0.07, 0.16)
        prim("coal", "ico", (x, y, s * 0.3), (s * 1.4, s * 1.1, s), rot=(rnd.random(), rnd.random(), rnd.random() * 6),
             g=0.45, var=0.5)
    for (x, y) in ((4.0, 5.55), (5.1, 5.35), (-3.8, 3.2), (3.6, 4.9), (4.6, 4.7), (2.9, 4.2), (5.6, 5.0)):
        s = 0.09
        prim("ember", "ico", (x, y, 0.03), (s * 1.3, s, s * 0.8), rot=(0.3, 0.2, rnd.random() * 6))
    # Kohlehaufen neben der Esse
    for i in range(10):
        prim("coal", "ico", (2.35 + rnd.uniform(-0.25, 0.25), 6.0 + rnd.uniform(-0.2, 0.2), 0.12 + 0.08 * (i // 4)),
             (0.2, 0.18, 0.15), rot=(rnd.random(), rnd.random(), rnd.random() * 6), g=0.45, var=0.5)


def finalize():
    out = []
    for k, b in BM.items():
        loose = [v for v in b.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(b, geom=loose, context="VERTS")
        me = bpy.data.meshes.new(OBNAME[k])
        b.to_mesh(me)
        b.free()
        me.materials.append(MATS[GROUPS[k]])
        ob = bpy.data.objects.new(OBNAME[k], me)
        AC.objects.link(ob)
        out.append(ob)
    return out


build_shell()
build_props()
objs = finalize() + FLAMES
tri = {}
tot = 0
for ob in objs:
    t = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    tri[ob.name] = t
    tot += t
result = {"tris": tri, "total": tot, "flames": {o.name: [round(v, 3) for v in o.location] for o in FLAMES}}
