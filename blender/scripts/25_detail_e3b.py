"""25_detail_e3b: Hoellen-Monster im Steintroll-Detailstil (Salamander, Hoellenhund, Feuertitan, Daemonenfuerst).

Dieses Skript dokumentiert die ausgefuehrten Phasen-Dateien in Reihenfolge (jede Phase war ein eigener,
vom Blender-Guard geprueften Lauf mit eigenstaendigem Code). Es ist nicht als ein einzelner Lauf gedacht:
die Abschnitte stehen als Kommentar-Markierung "##### PHASE <datei>" nacheinander.
Pipeline je Monster: A = Form (Voxel-Remesh + Displacement), B = Bemalung + Low-Poly (~12k Tris) + UV,
C = Bake (BaseColor/Normal/Emissive 1024^2, Cycles nur zum Baken) + Material + Skalierung.
Danach: Vorschau, Emission-Feinjustierung, GLB-Export (JPEG q75, je < 1 MiB), Aufraeumen, Speichern.
"""

##### PHASE sal_A.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    P = dict(name="Salamander", x=16.0, rough=0.62, ems=2.5, vox=(0.0055, 0.0065, 0.008, 0.011), edge=(0.2, 0.14, 0.11), edge_k=0.55, ao=0.9, sym=False, k=1.5)
    
    # SALAMANDER: grosser flacher Feuermolch, verkohlte Schuppenhaut, Glutflecken auf dem Ruecken, Kamm, Krallen, breites Maul
    SA_EL = [((0.0, 0.0, 0.34), (0.66, 0.98, 0.3)), ((0.0, -0.6, 0.37), (0.55, 0.5, 0.29)), ((0.0, 0.62, 0.34), (0.6, 0.5, 0.27))]
    SA_TAIL = [(0.0, 0.85, 0.34), (0.25, 1.75, 0.28), (-0.35, 2.55, 0.18), (-0.1, 3.35, 0.09)]
    SA_TR = [0.33, 0.27, 0.18, 0.1, 0.0]
    SA_HC, SA_HR = Vector((0.0, -1.38, 0.47)), (0.36, 0.5, 0.17)
    SA_JC, SA_JR = Vector((0.0, -1.5, 0.12)), (0.29, 0.45, 0.065)
    SA_LEG = {0: ((0.52, -0.52, 0.4), (1.02, -0.6, 0.42), (1.18, -0.98, 0.1), (1.25, -1.1, 0.04)),
              1: ((0.5, 0.62, 0.38), (1.05, 0.85, 0.4), (1.2, 0.45, 0.1), (1.28, 0.32, 0.04))}
    
    
    def sa_tail(t):
        return bez(SA_TAIL, t)
    
    
    def sa_leg(sx, i):
        return [Vector((sx * q[0], q[1], q[2])) for q in SA_LEG[i]]
    
    
    def sa_eye(sx):
        return surf(SA_HC, SA_HR, (sx * 0.55, -0.4, 0.8))
    
    def BODY(bm):
        for c, r in SA_EL:
            ell(bm, c, r, seg=24)
        tube(bm, [(0, -0.8, 0.4), (0, -1.05, 0.46), (0, -1.25, 0.46)], [0.3, 0.26, 0.24], 14)
        ell(bm, SA_HC, SA_HR, seg=22)
        ell(bm, SA_JC, SA_JR, rot=(0.12, 0, 0), seg=16)
        ell(bm, (0, -1.1, 0.3), (0.3, 0.22, 0.2), seg=14)
        pts = [sa_tail(k / 15.0) for k in range(16)]
        tube(bm, pts, [prof(SA_TR, k / 15.0) for k in range(16)], 16)
        for sx in (-1, 1):
            for i in (0, 1):
                S0, E0, W0, F0 = sa_leg(sx, i)
                ell(bm, S0, (0.17, 0.17, 0.17), seg=10)
                seg(bm, S0, E0, [0.14, 0.1, 0.1], n=6, nv=10)
                ell(bm, E0, (0.105, 0.105, 0.105), seg=10)
                seg(bm, E0, W0, [0.095, 0.065, 0.075], n=6, nv=10)
                ell(bm, F0 + Vector((0, -0.04, 0.0)), (0.15, 0.19, 0.045), seg=12)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    
    
    def BIG(p, nr):
        if p.z < 0.0:
            return Vector((0.0, 0.0, -p.z))
        d = 0.0
        for sx in (-1, 1):
            r = (p - sa_eye(sx)).length
            if r < 0.07:
                d -= 0.04 * (1.0 - r / 0.07) ** 2
            r = (p - (SA_HC + Vector((sx * 0.09, -0.47, 0.06)))).length
            if r < 0.03:
                d -= 0.03 * (1.0 - r / 0.03) ** 2
        return d
    
    
    def DISP(p, nr, O):
        d = 0.01 * noise.fractal(p * 3.0 + O[0], 0.5, 2.0, 4)
        dd, pts = noise.voronoi(p * 30.0 + O[1])
        cell = 1.0 - sstep(0.0, 0.12, dd[1] - dd[0])
        d -= 0.006 * cell
        dd2, pts2 = noise.voronoi(p * 8.5 + O[2])
        e2 = (1.0 - sstep(0.0, 0.09, dd2[1] - dd2[0])) * sstep(0.1, 0.6, nr.z)
        d -= 0.016 * e2
        d += 0.012 * (1.0 - e2) * sstep(0.1, 0.6, nr.z) * sstep(0.1, 0.3, dd2[1] - dd2[0])
        cr = 1.0 - sstep(0.0, 0.034, abs(noise.noise(p * 5.5 + O[3])))
        d -= 0.013 * cr
        char = sstep(0.5, 0.72, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3))
        d += 0.006 * char * (0.5 + 0.5 * noise.noise(p * 30.0 + O[6]))
        dd3, pts3 = noise.voronoi(p * 2.4 + O[5])
        sel = 1.0 if noise.noise(pts3[0] * 2.3 + O[6]) > -0.05 else 0.0
        spot = sel * (1.0 - sstep(0.2, 0.36, dd3[0])) * sstep(0.35, 0.75, nr.z)
        d -= 0.014 * spot
        grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
        d += 0.002 * noise.noise(p * 48.0 + O[7])
        return d, (cr, cell, char, grime, spot, e2)
    
    S = dict(**P, body=BODY, big=BIG, disp=DISP)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def apply_big(ob):
        fn = S["big"]
        if fn is None:
            return
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.normal_update()
        for v in bm.verts:
            dv = fn(v.co, v.normal)
            if isinstance(dv, Vector):
                v.co = v.co + dv
            elif dv != 0.0:
                v.co = v.co + v.normal * dv
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
    
    
    def phase_shape():
        clean_all()
        bm = bmesh.new()
        S["body"](bm)
        me = bpy.data.meshes.new("DT_Block")
        bm.to_mesh(me)
        bm.free()
        area = sum(p.area for p in me.polygons)
        used = None
        for vx in S["vox"][:3]:
            ob = new_obj("DT_High0", me.copy(), LOC)
            sel(ob)
            md = ob.modifiers.new("DT_rm", "REMESH")
            md.mode = "VOXEL"
            md.voxel_size = vx
            md.adaptivity = 0.0
            bpy.ops.object.modifier_apply(modifier=md.name)
            if tris(ob) <= 1000000:
                used = vx
                break
        md = ob.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 14
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(ob.data)
        apply_big(ob)
        hi_tris = tris(ob)
        bo = new_obj("DT_Body", me, LOC)
        sel(bo)
        md = bo.modifiers.new("DT_rm", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = S["vox"][3]
        md.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=md.name)
        md = bo.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 8
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(bo.data)
        apply_big(bo)
        zs = [v.co.z for v in bo.data.vertices]
        return {"blockout_area": round(area, 2), "voxel_high": used, "tris_high0": hi_tris, "tris_body": tris(bo), "zmin": round(min(zs), 3), "zmax": round(max(zs), 3), "dims": [round(x, 2) for x in bo.dimensions]}
    
    
    # ---------------------------------------------------------------- Phase 2: detail (Displacement)
    def phase_detail():
        ob = OB("DT_High0")
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        A = [[0.0] * n for _ in range(6)]
        fn = S["disp"]
        for v in bm.verts:
            d, m = fn(v.co.copy(), v.normal.copy(), OFFS)
            v.co = v.co + v.normal * d
            for k in range(6):
                A[k][v.index] = m[k]
        bm.to_mesh(me)
        bm.free()
        for k in range(6):
            at = me.attributes.new("m%d" % k, "FLOAT", "POINT")
            at.data.foreach_set("value", A[k])
        me.update()
        return {"verts": n, "mask_means": [round(sum(a) / n, 3) for a in A]}
    
    
    result = {"shape": phase_shape(), "detail": phase_detail()}

##### PHASE sal_B.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    def etop(el, x, y):
        """Oberkante z der Ellipsoid-Liste el [(c, r)] bei (x, y) plus Normale (Naeherung)."""
        best = None
        for c, r in el:
            q = 1.0 - ((x - c[0]) / r[0]) ** 2 - ((y - c[1]) / r[1]) ** 2
            if q > 0.0:
                z = c[2] + r[2] * math.sqrt(q)
                if best is None or z > best[0]:
                    best = (z, c, r)
        if best is None:
            return None
        z, c, r = best
        n = Vector(((x - c[0]) / r[0] ** 2, (y - c[1]) / r[1] ** 2, (z - c[2]) / r[2] ** 2)).normalized()
        return Vector((x, y, z)), n
    
    
    def plate(bm, putf, el, x, y, w, ln, th, fn, bev=0.02, sink=0.012, yaw=0.0):
        """Basaltplatte aufgelegt auf die Oberflaeche der Ellipsoid-Liste el bei (x, y)."""
        r = etop(el, x, y)
        if r is None:
            return
        p, n = r
        xa = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        xa = (xa - n * xa.dot(n)).normalized()
        putf(boxb(bm, p - n * sink + n * th * 0.5, (w, ln, th), xa, n, bev), fn)
    
    
    def obs_dc(co):
        c = lerp3((0.008, 0.008, 0.014), (0.07, 0.07, 0.1), _fr(co, 8.0, (5, 3, 9)) ** 1.5)
        return lerp3(c, (0.1, 0.03, 0.03), sstep(0.7, 0.85, _fr(co, 4.0, (2, 6, 1))) * 0.35)
    
    
    def hex_col(bm, putf, base, d, ln, r, fn, top=0.85, nv=6, bend=(0.0, 0.0, 0.0)):
        """Basaltsaeule: sechskantiges Prisma mit leicht verjuengtem, gekapptem Ende."""
        d = Vector(d).normalized()
        b = Vector(bend)
        base = Vector(base)
        putf(tube(bm, [base, base + d * ln * 0.5 + b * ln * 0.25, base + d * ln + b * ln, base + d * (ln + 0.001) + b * ln], [r, r * 0.95, r * top, 0.0], nv), fn)
    
    
    def teeth_arc(bm, put, cx, cy, rx, ry, z0, ex, n, ln, rnd, up, base_fn=None, col=None, a0=-0.95, a1=0.95, rim=0.9):
        """Zahnreihe auf einem Halbellipsen-Rand (Mitte cx,cy; Front bei -y)."""
        for k in range(n):
            a = a0 + (a1 - a0) * k / (n - 1.0)
            x = cx + rx * rim * math.sin(a)
            y = cy - ry * rim * math.cos(a)
            z = z0(x, y) if callable(z0) else z0
            l_ = ln * (0.75 + 0.5 * rnd.random()) * (1.0 + 0.5 * (abs(a) < 0.12))
            put(tube(bm, [Vector((x, y, z)), Vector((x, y - 0.1 * l_, z + (l_ if up else -l_)))], [ex, 0.0], 4), col if col is not None else TOOTH)
    
    
    EMB, EMB2 = (1.0, 0.22, 0.04), (1.0, 0.45, 0.08)
    TOOTH = (0.3, 0.26, 0.19)
    
    
    def _fr(co, sc, off, o=3):
        return 0.5 + 0.5 * noise.fractal(co * sc + Vector(off), 0.5, 2.0, o)
    
    
    def rock_dc(co):
        c = lerp3((0.03, 0.03, 0.034), (0.17, 0.16, 0.155), _fr(co, 6.0, (2, 7, 3)))
        c = lerp3(c, (0.11, 0.05, 0.035), sstep(0.6, 0.8, _fr(co, 3.0, (5, 1, 8))) * 0.5)
        return lerp3(c, (0.012, 0.012, 0.013), sstep(0.55, 0.75, _fr(co, 10.0, (1, 4, 2))) * 0.6)
    
    
    def char_dc(co):
        c = lerp3((0.012, 0.01, 0.01), (0.08, 0.055, 0.048), _fr(co, 7.0, (3, 1, 6)))
        return lerp3(c, (0.12, 0.04, 0.025), sstep(0.62, 0.82, _fr(co, 3.0, (8, 2, 4))) * 0.5)
    
    
    def horn_dc(co):
        return lerp3((0.014, 0.012, 0.012), (0.17, 0.125, 0.09), _fr(co, 9.0, (4, 4, 1), 2) ** 1.6)
    
    
    def tooth_dc(co):
        return lerp3((0.12, 0.1, 0.07), (0.34, 0.29, 0.2), _fr(co, 14.0, (6, 2, 5), 2))
    
    
    def ember_g(co):
        return mul3(EMB, 0.75 + 0.25 * noise.noise(co * 14.0))
    
    
    P = dict(name="Salamander", x=16.0, rough=0.62, ems=2.5, vox=(0.0055, 0.0065, 0.008, 0.011), edge=(0.2, 0.14, 0.11), edge_k=0.55, ao=0.9, sym=False, k=1.5)
    
    # SALAMANDER: grosser flacher Feuermolch, verkohlte Schuppenhaut, Glutflecken auf dem Ruecken, Kamm, Krallen, breites Maul
    SA_EL = [((0.0, 0.0, 0.34), (0.66, 0.98, 0.3)), ((0.0, -0.6, 0.37), (0.55, 0.5, 0.29)), ((0.0, 0.62, 0.34), (0.6, 0.5, 0.27))]
    SA_TAIL = [(0.0, 0.85, 0.34), (0.25, 1.75, 0.28), (-0.35, 2.55, 0.18), (-0.1, 3.35, 0.09)]
    SA_TR = [0.33, 0.27, 0.18, 0.1, 0.0]
    SA_HC, SA_HR = Vector((0.0, -1.38, 0.47)), (0.36, 0.5, 0.17)
    SA_JC, SA_JR = Vector((0.0, -1.5, 0.12)), (0.29, 0.45, 0.065)
    SA_LEG = {0: ((0.52, -0.52, 0.4), (1.02, -0.6, 0.42), (1.18, -0.98, 0.1), (1.25, -1.1, 0.04)),
              1: ((0.5, 0.62, 0.38), (1.05, 0.85, 0.4), (1.2, 0.45, 0.1), (1.28, 0.32, 0.04))}
    
    
    def sa_tail(t):
        return bez(SA_TAIL, t)
    
    
    def sa_leg(sx, i):
        return [Vector((sx * q[0], q[1], q[2])) for q in SA_LEG[i]]
    
    
    def sa_eye(sx):
        return surf(SA_HC, SA_HR, (sx * 0.55, -0.4, 0.8))
    
    def COL_FN(p, nr, m, ao, cav, O):
        t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 4)
        base = lerp3((0.012, 0.01, 0.01), (0.1, 0.065, 0.05), t)
        base = lerp3(base, (0.16, 0.055, 0.03), sstep(0.62, 0.82, 0.5 + 0.5 * noise.fractal(p * 2.2 + O[2], 0.5, 2.0, 3)) * 0.5)
        base = lerp3(base, (0.12, 0.075, 0.06), sstep(-0.2, -0.8, nr.z) * 0.45)
        base = mul3(base, 1.0 - 0.5 * m[3])
        base = lerp3(base, (0.005, 0.004, 0.004), m[2] * 0.8)
        base = lerp3(base, (0.004, 0.003, 0.003), clamp(m[5] * 1.2) * 0.8)
        base = lerp3(base, (0.03, 0.007, 0.005), clamp(m[0] * 1.3) * 0.9)
        base = lerp3(base, (0.08, 0.02, 0.012), m[4] * 0.8)
        base = mul3(base, 1.0 - 0.5 * clamp(-cav))
        heat = sstep(0.45, 0.75, 0.5 + 0.5 * noise.fractal(p * 2.0 + O[2], 0.5, 2.0, 3))
        g = sstep(0.3, 0.9, m[4]) * (0.65 + 0.35 * noise.noise(p * 13.0 + O[3]))
        g = max(g, sstep(0.55, 1.0, m[0]) * 0.55 * heat)
        return base, mul3(EMB, clamp(g))
    
    
    def DETAILS(bm, colored):
        put = make_put(bm, colored)
        putf = make_putf(bm, colored)
        rnd = random.Random(101)
        UP = Vector((0, 0, 1))
        for i in range(11):
            y = -0.9 + 0.19 * i
            s = 1.0 - 0.18 * abs(i - 5) / 5.0
            plate(bm, putf, SA_EL, 0.0, y, 0.34 * s, 0.2, 0.05, rock_dc)
            for sx in (-1, 1):
                plate(bm, putf, SA_EL, sx * 0.4 * s, y + 0.09, 0.2 * s, 0.17, 0.04, rock_dc, yaw=sx * 0.35)
                plate(bm, putf, SA_EL, sx * 0.58 * s, y, 0.12, 0.14, 0.035, rock_dc, yaw=sx * 0.7)
            e = etop(SA_EL, 0.0, y)
            if e is not None and i % 2 == 0:
                spike(bm, put, e[0] + e[1] * 0.05, e[1] + Vector((0, 0.45, 0)), 0.12 + 0.04 * math.sin(i * 0.5), 0.032, (0.08, 0.07, 0.065))
        for i in range(12):
            t = 0.04 + 0.075 * i
            c = sa_tail(t)
            tn = (sa_tail(min(1.0, t + 0.01)) - sa_tail(max(0.0, t - 0.01))).normalized()
            r = prof(SA_TR, t)
            if r < 0.035:
                continue
            xa = tn.cross(UP).normalized()
            putf(boxb(bm, c + UP * (r + 0.015), (r * 1.5, 0.15, 0.045), xa, UP, 0.018), rock_dc)
            if i % 2 == 1:
                spike(bm, put, c + UP * (r + 0.05), tn * 0.7 + UP * 0.6, 0.12 * (1.0 - t) + 0.05, 0.03, (0.08, 0.07, 0.065))
        spike(bm, put, sa_tail(1.0), (0.2, 1.0, 0.1), 0.18, 0.03, (0.08, 0.07, 0.065))
        HC, HR, JC, JR = SA_HC, SA_HR, SA_JC, SA_JR
        for sx in (-1, 1):
            E = sa_eye(sx)
            put(ell(bm, E + Vector((0, 0.0, 0.0)), (0.062, 0.062, 0.05), seg=8), (0.004, 0.003, 0.003))
            put(ell(bm, E + Vector((sx * 0.012, -0.02, 0.004)), (0.036, 0.03, 0.026), seg=8), (0.5, 0.1, 0.02), mul3(EMB, 0.95))
            putf(ell(bm, E + Vector((0, 0.03, 0.05)), (0.085, 0.07, 0.035), rot=(0, 0, sx * 0.3), seg=8), rock_dc)
            put(ell(bm, HC + Vector((sx * 0.09, -0.47, 0.06)), (0.022, 0.015, 0.012), seg=6), (0.003, 0.003, 0.003))
            for k in range(3):
                B = surf(HC, HR, (sx * (1.0 - 0.15 * k), 0.15 + 0.35 * k, 0.1 - 0.1 * k))
                D = Vector((sx * (1.0 - 0.3 * k), 0.55 + 0.2 * k, 0.15))
                putf(curve3(bm, B, B + D * 0.18 + UP * 0.03, B + D * 0.4 + UP * 0.02 * k, [0.045 - 0.008 * k, 0.03, 0.0], n=7, nv=6), horn_dc)
            for k in range(3):
                B = surf(HC, HR, (sx * 0.35, -0.2 + 0.3 * k, 0.9))
                spike(bm, put, B, (sx * 0.3, 0.5, 1.0), 0.1 - 0.015 * k, 0.025, (0.08, 0.07, 0.065))
        put(ell(bm, (0, -1.52, 0.255), (0.2, 0.32, 0.05), seg=10), (0.2, 0.03, 0.02), mul3(EMB, 0.5))
    
        def zu(x, y):
            q = 1.0 - (x / HR[0]) ** 2 - ((y - HC.y) / HR[1]) ** 2
            return HC.z - HR[2] * math.sqrt(max(0.0, q)) - 0.012
    
        def zl(x, y):
            q = 1.0 - (x / JR[0]) ** 2 - ((y - JC.y) / JR[1]) ** 2
            return JC.z + JR[2] * math.sqrt(max(0.0, q)) - 0.012
    
        teeth_arc(bm, put, 0.0, HC.y, HR[0], HR[1], zu, 0.017, 17, 0.1, rnd, False, a0=-2.1, a1=2.1, rim=0.93)
        teeth_arc(bm, put, 0.0, JC.y, JR[0], JR[1], zl, 0.015, 15, 0.09, rnd, True, a0=-1.9, a1=1.9, rim=0.93)
        for i in (0, 1):
            for sx in (-1, 1):
                S0, E0, W0, F0 = sa_leg(sx, i)
                spike(bm, put, E0 + UP * 0.07, (sx * 0.3, 0.0, 1.0), 0.14, 0.035, (0.08, 0.07, 0.065))
                plate(bm, putf, [(tuple(E0), (0.11, 0.11, 0.11))], E0.x, E0.y, 0.1, 0.1, 0.03, rock_dc)
                for k in range(4):
                    d = ((k - 1.5) * 0.32 + sx * 0.35, -1.0, 0.0)
                    finger(bm, putf, F0 + Vector(((k - 1.5) * 0.045, -0.12, 0.03)), d, (0, 0, -1), (0.1, 0.08, 0.12), 0.027, 0.28, char_dc, horn_dc)
    
    S = dict(**P, col=COL_FN, details=DETAILS)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def phase_paint():
        ob = OB("DT_High0")
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        M = []
        for k in range(6):
            arr = [0.0] * n
            me.attributes["m%d" % k].data.foreach_get("value", arr)
            M.append(arr)
        cl = bm.verts.layers.float_color.new("Color")
        gl = bm.verts.layers.float_color.new("Glow")
        bvh = BVHTree.FromBMesh(bm)
        NR = 7
        dirs = []
        for i in range(NR):
            z = math.sqrt((i + 0.5) / NR)
            ph = i * 2.399963
            s = math.sqrt(max(0.0, 1 - z * z))
            dirs.append((s * math.cos(ph), s * math.sin(ph), z))
        fn = S["col"]
        ak = S["ao"]
        EDGE, EK = S["edge"], S["edge_k"]
        for v in bm.verts:
            i = v.index
            p = v.co
            nr = v.normal
            up0 = Vector((0, 0, 1)) if abs(nr.z) < 0.9 else Vector((0, 1, 0))
            t = up0.cross(nr).normalized()
            bn = nr.cross(t)
            o = p + nr * 0.012
            occ = 0
            for dx, dy, dz in dirs:
                if bvh.ray_cast(o, t * dx + bn * dy + nr * dz, 0.42)[0] is not None:
                    occ += 1
            ao = 1.0 - occ / float(NR)
            cav = 0.0
            le = v.link_edges
            if le:
                avg = Vector((0, 0, 0))
                ml = 0.0
                for e in le:
                    avg += e.other_vert(v).co
                    ml += e.calc_length()
                avg /= len(le)
                ml /= len(le)
                cav = clamp((avg - p).dot(nr) / max(ml, 1e-5) * 3.5, -1.0, 1.0)
            m = [M[k][i] for k in range(6)]
            base, glow = fn(p, nr, m, ao, cav, OFFS)
            if EK > 0.0:
                wr = clamp(max(cav, 0.0) * 1.3) * EK * (0.4 + 0.6 * (noise.noise(p * 17.0 + OFFS[1]) * 0.5 + 0.5))
                base = lerp3(base, EDGE, wr)
            aoc = (1.0 - ak) + ak * (ao ** 1.3)
            base = mul3(base, aoc)
            v[cl] = (clamp(base[0]), clamp(base[1]), clamp(base[2]), 1.0)
            v[gl] = (clamp(glow[0]), clamp(glow[1]), clamp(glow[2]), 1.0)
        S["details"](bm, True)
        bm.to_mesh(me)
        bm.free()
        for k in list(me.attributes.keys()):
            if len(k) == 2 and k.startswith("m") and k[1].isdigit():
                me.attributes.remove(me.attributes[k])
        me.color_attributes.active_color = me.color_attributes["Color"]
        smooth_all(me)
        ob.name = "DT_High"
        me.name = "DT_High"
        return {"tris_high": tris(ob)}
    
    
    # ---------------------------------------------------------------- Phase 4: low (Spielmodell) + UV
    def phase_low():
        kill(LOW_NAME)
        bo = OB("DT_Body")
        det = bmesh.new()
        S["details"](det, False)
        det_me = bpy.data.meshes.new("DT_det")
        det.to_mesh(det_me)
        det.free()
        det_tris = sum(len(p.vertices) - 2 for p in det_me.polygons)
        bpy.data.meshes.remove(det_me)
        body_tris = tris(bo)
        low = new_obj(LOW_NAME, bo.data.copy(), LOC)
        sel(low)
        md = low.modifiers.new("DT_dec", "DECIMATE")
        md.decimate_type = "COLLAPSE"
        md.ratio = max(0.005, (LOW_TARGET - det_tris) / float(body_tris))
        md.use_collapse_triangulate = True
        md.use_symmetry = bool(S.get("sym", True))
        md.symmetry_axis = "X"
        bpy.ops.object.modifier_apply(modifier=md.name)
        bm = bmesh.new()
        bm.from_mesh(low.data)
        S["details"](bm, False)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
        bm.to_mesh(low.data)
        bm.free()
        low.data.validate()
        smooth_all(low.data)
        sel(low)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.006, area_weight=0.5)
        bpy.ops.uv.pack_islands(rotate=True, margin=0.005)
        bpy.ops.object.mode_set(mode="OBJECT")
        me = low.data
        uvl = me.uv_layers.active
        ua = 0.0
        for p in me.polygons:
            pts = [uvl.data[li].uv for li in p.loop_indices]
            for q in range(1, len(pts) - 1):
                a, b, c = pts[0], pts[q], pts[q + 1]
                ua += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) * 0.5
        zs = [v.co.z for v in me.vertices]
        return {"tris_low": tris(low), "det_tris": det_tris, "uv_area_used": round(ua, 3), "zmin": round(min(zs), 3), "dims": [round(x, 2) for x in low.dimensions]}
    
    
    result = {"paint": phase_paint(), "low": phase_low()}

##### PHASE sal_C.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    P = dict(name="Salamander", x=16.0, rough=0.62, ems=2.5, vox=(0.0055, 0.0065, 0.008, 0.011), edge=(0.2, 0.14, 0.11), edge_k=0.55, ao=0.9, sym=False, k=1.5)
    
    S = dict(**P)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def new_img(name, col, cs):
        old = bpy.data.images.get(name)
        if old is not None:
            bpy.data.images.remove(old)
        im = bpy.data.images.new(name, TEX, TEX, alpha=False)
        im.generated_color = col
        im.colorspace_settings.name = cs
        return im
    
    
    def phase_bake():
        low = OB(LOW_NAME)
        high = OB("DT_High")
        hm = bpy.data.materials.new("MAT_DT_HighBake")
        hm.use_nodes = True
        nt = hm.node_tree
        nt.nodes.clear()
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        em = nt.nodes.new("ShaderNodeEmission")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(vc.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])
        high.data.materials.clear()
        high.data.materials.append(hm)
        lm = bpy.data.materials.new("MAT_DT_LowBake")
        lm.use_nodes = True
        low.data.materials.clear()
        low.data.materials.append(lm)
        lt = lm.node_tree
        tgt = lt.nodes.new("ShaderNodeTexImage")
        tgt.name = "BAKE_T"
        nm = S["name"]
        im_n1 = new_img("DT_N1", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        im_c = new_img("T_" + nm + "_BaseColor", (0.02, 0.02, 0.02, 1.0), "sRGB")
        im_g = new_img("T_" + nm + "_Emissive", (0.0, 0.0, 0.0, 1.0), "sRGB")
        im_n2 = new_img("T_" + nm + "_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        old_engine = SC.render.engine
        SC.render.engine = "CYCLES"
        old_samples = SC.cycles.samples
        SC.cycles.samples = 8
        SC.cycles.device = "CPU"
        bk = SC.render.bake
        old_bk = (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space)
        times = {}
    
        def run(kind, img, selected):
            t = time.time()
            tgt.image = img
            lt.nodes.active = tgt
            bk.use_selected_to_active = selected
            bpy.ops.object.select_all(action="DESELECT")
            if selected:
                high.select_set(True)
            low.select_set(True)
            bpy.context.view_layer.objects.active = low
            bpy.ops.object.bake(type=kind)
            times[img.name] = round(time.time() - t, 1)
    
        try:
            bk.target = "IMAGE_TEXTURES"
            bk.use_clear = True
            bk.margin = 6
            bk.cage_extrusion = 0.08
            bk.max_ray_distance = 0.18
            bk.normal_space = "TANGENT"
            run("NORMAL", im_n1, True)
            run("EMIT", im_c, True)
            vc.layer_name = "Glow"
            run("EMIT", im_g, True)
            for nd in [x for x in lt.nodes if x.type == "BSDF_PRINCIPLED"]:
                lt.nodes.remove(nd)
            pb = lt.nodes.new("ShaderNodeBsdfPrincipled")
            lo = next(nd for nd in lt.nodes if nd.type == "OUTPUT_MATERIAL")
            lt.links.new(pb.outputs["BSDF"], lo.inputs["Surface"])
            nmn = lt.nodes.new("ShaderNodeNormalMap")
            nmn.uv_map = low.data.uv_layers.active.name
            imn = lt.nodes.new("ShaderNodeTexImage")
            imn.image = im_n1
            lt.links.new(imn.outputs["Color"], nmn.inputs["Color"])
            tc = lt.nodes.new("ShaderNodeTexCoord")
            n_fine = lt.nodes.new("ShaderNodeTexNoise")
            n_fine.inputs["Scale"].default_value = 140.0
            n_fine.inputs["Detail"].default_value = 8.0
            n_fine.inputs["Roughness"].default_value = 0.62
            n_mid = lt.nodes.new("ShaderNodeTexNoise")
            n_mid.inputs["Scale"].default_value = 38.0
            n_mid.inputs["Detail"].default_value = 5.0
            for nn in (n_fine, n_mid):
                lt.links.new(tc.outputs["Object"], nn.inputs["Vector"])
            h1 = lt.nodes.new("ShaderNodeMath")
            h1.operation = "MULTIPLY_ADD"
            h1.inputs[1].default_value = 0.6
            lt.links.new(n_fine.outputs["Fac"], h1.inputs[0])
            lt.links.new(n_mid.outputs["Fac"], h1.inputs[2])
            bmp = lt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.9
            bmp.inputs["Distance"].default_value = 0.004
            lt.links.new(h1.outputs["Value"], bmp.inputs["Height"])
            lt.links.new(nmn.outputs["Normal"], bmp.inputs["Normal"])
            lt.links.new(bmp.outputs["Normal"], pb.inputs["Normal"])
            run("NORMAL", im_n2, False)
        finally:
            SC.render.engine = old_engine
            SC.cycles.samples = old_samples
            (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space) = old_bk
        return {"bake_s": times, "engine_back": SC.render.engine}
    
    
    # ---------------------------------------------------------------- Phase 6: final (Material, aufraeumen, Export)
    def phase_final():
        low = OB(LOW_NAME)
        nm = S["name"]
        im_c = bpy.data.images["T_" + nm + "_BaseColor"]
        im_g = bpy.data.images["T_" + nm + "_Emissive"]
        im_n = bpy.data.images["T_" + nm + "_Normal"]
        low.data.materials.clear()
        m = bpy.data.materials.new("MAT_DT_" + nm)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        pb = nt.nodes.new("ShaderNodeBsdfPrincipled")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(pb.outputs["BSDF"], outn.inputs["Surface"])
        pb.inputs["Roughness"].default_value = S["rough"]
        pb.inputs["Metallic"].default_value = 0.0
        for im, k in ((im_c, "c"), (im_g, "g"), (im_n, "n")):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.name = "TEX_" + k
            nd.image = im
        nmn = nt.nodes.new("ShaderNodeNormalMap")
        nmn.uv_map = low.data.uv_layers.active.name
        nt.links.new(nt.nodes["TEX_c"].outputs["Color"], pb.inputs["Base Color"])
        nt.links.new(nt.nodes["TEX_g"].outputs["Color"], pb.inputs["Emission Color"])
        pb.inputs["Emission Strength"].default_value = S["ems"]
        nt.links.new(nt.nodes["TEX_n"].outputs["Color"], nmn.inputs["Color"])
        nt.links.new(nmn.outputs["Normal"], pb.inputs["Normal"])
        low.data.materials.append(m)
        for im in (im_c, im_g, im_n):
            im.pack()
        for k in ("DT_High", "DT_High0", "DT_Body"):
            kill(k)
        for mn in ("MAT_DT_HighBake", "MAT_DT_LowBake"):
            mm = bpy.data.materials.get(mn)
            if mm is not None:
                bpy.data.materials.remove(mm)
        n1 = bpy.data.images.get("DT_N1")
        if n1 is not None:
            bpy.data.images.remove(n1)
        ks = S.get("k", 1.0)
        if ks != 1.0:
            sel(low)
            low.scale = (ks, ks, ks)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        zmin = min(v.co.z for v in low.data.vertices)
        sel(low)
        low.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
        low.data.update()
        low.location = LOC
        return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}
    
    
    result = {"bake": phase_bake(), "final": phase_final()}

##### PHASE hund_A.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    P = dict(name="Hoellenhund", x=20.0, rough=0.62, ems=2.3, vox=(0.0052, 0.0062, 0.0075, 0.0105), edge=(0.2, 0.13, 0.1), edge_k=0.55, ao=0.9, sym=True, k=1.5)
    
    # HOELLENHUND: muskuloeser, geduckter Hund, Basaltplatten auf dem Ruecken, Glutrisse in der Haut, Stachelkamm, aufgerissenes Maul mit Fangzaehnen
    HU_EL = [((0.0, -0.5, 0.82), (0.44, 0.52, 0.46)), ((0.0, 0.3, 0.76), (0.36, 0.58, 0.36)), ((0.0, 0.88, 0.78), (0.38, 0.36, 0.4))]
    HU_HC, HU_HR = Vector((0.0, -1.42, 0.6)), (0.2, 0.27, 0.18)
    HU_SC, HU_SR = Vector((0.0, -1.72, 0.52)), (0.13, 0.26, 0.1)
    HU_JC, HU_JR = Vector((0.0, -1.68, 0.27)), (0.1, 0.24, 0.05)
    HU_FL = ((0.34, -0.52, 0.82), (0.42, -0.2, 0.42), (0.36, -0.62, 0.12), (0.35, -0.78, 0.04))
    HU_RL = ((0.32, 0.85, 0.72), (0.42, 0.55, 0.42), (0.34, 1.12, 0.24), (0.32, 0.92, 0.04))
    HU_NECK = [(0, -0.8, 0.95), (0, -1.1, 0.8), (0, -1.3, 0.66)]
    HU_TAIL = [(0, 1.1, 0.8), (0, 1.55, 0.98), (0, 1.95, 0.8)]
    
    
    def hu_leg(sx, L):
        return [Vector((sx * q[0], q[1], q[2])) for q in L]
    
    
    def hu_eye(sx):
        return surf(HU_HC, HU_HR, (sx * 0.62, -0.45, 0.5))
    
    def BODY(bm):
        for c, r in HU_EL:
            ell(bm, c, r, seg=24)
        tube(bm, HU_NECK, [0.27, 0.23, 0.2], 14)
        ell(bm, HU_HC, HU_HR, seg=20)
        ell(bm, HU_SC, HU_SR, seg=18)
        ell(bm, HU_JC, HU_JR, rot=(0.35, 0, 0), seg=14)
        ell(bm, (0, -1.3, 0.45), (0.16, 0.2, 0.2), seg=12)
        tube(bm, [bez(HU_TAIL, k / 9.0) for k in range(10)], [prof([0.13, 0.095, 0.0], k / 9.0) for k in range(10)], 12)
        for sx in (-1, 1):
            S0, E0, W0, F0 = hu_leg(sx, HU_FL)
            ell(bm, (sx * 0.32, -0.5, 0.98), (0.2, 0.28, 0.26), seg=14)
            seg(bm, S0, E0, [0.17, 0.13, 0.12], n=6, nv=12)
            ell(bm, E0, (0.12, 0.12, 0.12), seg=10)
            seg(bm, E0, W0, [0.11, 0.075, 0.085], n=6, nv=10)
            ell(bm, F0 + Vector((0, -0.04, 0.0)), (0.11, 0.15, 0.045), seg=12)
            H0, K0, A0, G0 = hu_leg(sx, HU_RL)
            ell(bm, (sx * 0.34, 0.82, 0.62), (0.2, 0.3, 0.32), seg=14)
            seg(bm, H0, K0, [0.18, 0.15, 0.12], n=6, nv=12)
            ell(bm, K0, (0.12, 0.12, 0.12), seg=10)
            seg(bm, K0, A0, [0.12, 0.08, 0.075], n=6, nv=10)
            seg(bm, A0, G0, [0.075, 0.06, 0.065], n=5, nv=9)
            ell(bm, G0 + Vector((0, -0.04, 0.0)), (0.1, 0.15, 0.045), seg=12)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    
    
    def BIG(p, nr):
        if p.z < 0.0:
            return Vector((0.0, 0.0, -p.z))
        d = 0.0
        for sx in (-1, 1):
            r = (p - hu_eye(sx)).length
            if r < 0.06:
                d -= 0.035 * (1.0 - r / 0.06) ** 2
        return d
    
    
    def DISP(p, nr, O):
        d = 0.012 * noise.fractal(p * 3.5 + O[0], 0.5, 2.0, 4)
        dd, pts = noise.voronoi(p * 24.0 + O[1])
        cell = 1.0 - sstep(0.0, 0.12, dd[1] - dd[0])
        d -= 0.005 * cell
        dd2, pts2 = noise.voronoi(p * 6.5 + O[2])
        e2 = 1.0 - sstep(0.0, 0.1, dd2[1] - dd2[0])
        d -= 0.014 * e2
        d += 0.01 * sstep(0.1, 0.4, dd2[1] - dd2[0])
        cr = 1.0 - sstep(0.0, 0.03, abs(noise.noise(p * 6.0 + O[3])))
        d -= 0.016 * cr
        char = sstep(0.5, 0.72, noise.fractal(p * 3.0 + O[4], 0.5, 2.0, 3))
        d += 0.006 * char * (0.5 + 0.5 * noise.noise(p * 30.0 + O[6]))
        heat = sstep(0.45, 0.72, 0.5 + 0.5 * noise.fractal(p * 2.2 + O[2], 0.5, 2.0, 3))
        grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
        d += 0.002 * noise.noise(p * 48.0 + O[7])
        return d, (cr, cell, char, grime, cr * heat, e2)
    
    S = dict(**P, body=BODY, big=BIG, disp=DISP)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def apply_big(ob):
        fn = S["big"]
        if fn is None:
            return
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.normal_update()
        for v in bm.verts:
            dv = fn(v.co, v.normal)
            if isinstance(dv, Vector):
                v.co = v.co + dv
            elif dv != 0.0:
                v.co = v.co + v.normal * dv
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
    
    
    def phase_shape():
        clean_all()
        bm = bmesh.new()
        S["body"](bm)
        me = bpy.data.meshes.new("DT_Block")
        bm.to_mesh(me)
        bm.free()
        area = sum(p.area for p in me.polygons)
        used = None
        for vx in S["vox"][:3]:
            ob = new_obj("DT_High0", me.copy(), LOC)
            sel(ob)
            md = ob.modifiers.new("DT_rm", "REMESH")
            md.mode = "VOXEL"
            md.voxel_size = vx
            md.adaptivity = 0.0
            bpy.ops.object.modifier_apply(modifier=md.name)
            if tris(ob) <= 1000000:
                used = vx
                break
        md = ob.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 14
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(ob.data)
        apply_big(ob)
        hi_tris = tris(ob)
        bo = new_obj("DT_Body", me, LOC)
        sel(bo)
        md = bo.modifiers.new("DT_rm", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = S["vox"][3]
        md.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=md.name)
        md = bo.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 8
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(bo.data)
        apply_big(bo)
        zs = [v.co.z for v in bo.data.vertices]
        return {"blockout_area": round(area, 2), "voxel_high": used, "tris_high0": hi_tris, "tris_body": tris(bo), "zmin": round(min(zs), 3), "zmax": round(max(zs), 3), "dims": [round(x, 2) for x in bo.dimensions]}
    
    
    # ---------------------------------------------------------------- Phase 2: detail (Displacement)
    def phase_detail():
        ob = OB("DT_High0")
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        A = [[0.0] * n for _ in range(6)]
        fn = S["disp"]
        for v in bm.verts:
            d, m = fn(v.co.copy(), v.normal.copy(), OFFS)
            v.co = v.co + v.normal * d
            for k in range(6):
                A[k][v.index] = m[k]
        bm.to_mesh(me)
        bm.free()
        for k in range(6):
            at = me.attributes.new("m%d" % k, "FLOAT", "POINT")
            at.data.foreach_set("value", A[k])
        me.update()
        return {"verts": n, "mask_means": [round(sum(a) / n, 3) for a in A]}
    
    
    result = {"shape": phase_shape(), "detail": phase_detail()}

##### PHASE hund_B.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    def etop(el, x, y):
        """Oberkante z der Ellipsoid-Liste el [(c, r)] bei (x, y) plus Normale (Naeherung)."""
        best = None
        for c, r in el:
            q = 1.0 - ((x - c[0]) / r[0]) ** 2 - ((y - c[1]) / r[1]) ** 2
            if q > 0.0:
                z = c[2] + r[2] * math.sqrt(q)
                if best is None or z > best[0]:
                    best = (z, c, r)
        if best is None:
            return None
        z, c, r = best
        n = Vector(((x - c[0]) / r[0] ** 2, (y - c[1]) / r[1] ** 2, (z - c[2]) / r[2] ** 2)).normalized()
        return Vector((x, y, z)), n
    
    
    def plate(bm, putf, el, x, y, w, ln, th, fn, bev=0.02, sink=0.012, yaw=0.0):
        """Basaltplatte aufgelegt auf die Oberflaeche der Ellipsoid-Liste el bei (x, y)."""
        r = etop(el, x, y)
        if r is None:
            return
        p, n = r
        xa = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        xa = (xa - n * xa.dot(n)).normalized()
        putf(boxb(bm, p - n * sink + n * th * 0.5, (w, ln, th), xa, n, bev), fn)
    
    
    def obs_dc(co):
        c = lerp3((0.008, 0.008, 0.014), (0.07, 0.07, 0.1), _fr(co, 8.0, (5, 3, 9)) ** 1.5)
        return lerp3(c, (0.1, 0.03, 0.03), sstep(0.7, 0.85, _fr(co, 4.0, (2, 6, 1))) * 0.35)
    
    
    def hex_col(bm, putf, base, d, ln, r, fn, top=0.85, nv=6, bend=(0.0, 0.0, 0.0)):
        """Basaltsaeule: sechskantiges Prisma mit leicht verjuengtem, gekapptem Ende."""
        d = Vector(d).normalized()
        b = Vector(bend)
        base = Vector(base)
        putf(tube(bm, [base, base + d * ln * 0.5 + b * ln * 0.25, base + d * ln + b * ln, base + d * (ln + 0.001) + b * ln], [r, r * 0.95, r * top, 0.0], nv), fn)
    
    
    def teeth_arc(bm, put, cx, cy, rx, ry, z0, ex, n, ln, rnd, up, base_fn=None, col=None, a0=-0.95, a1=0.95, rim=0.9):
        """Zahnreihe auf einem Halbellipsen-Rand (Mitte cx,cy; Front bei -y)."""
        for k in range(n):
            a = a0 + (a1 - a0) * k / (n - 1.0)
            x = cx + rx * rim * math.sin(a)
            y = cy - ry * rim * math.cos(a)
            z = z0(x, y) if callable(z0) else z0
            l_ = ln * (0.75 + 0.5 * rnd.random()) * (1.0 + 0.5 * (abs(a) < 0.12))
            put(tube(bm, [Vector((x, y, z)), Vector((x, y - 0.1 * l_, z + (l_ if up else -l_)))], [ex, 0.0], 4), col if col is not None else TOOTH)
    
    
    
    def limb_plates(bm, putf, a, b, rs, n, fn, th=0.035, wk=1.5, up=(0, 0, 1)):
        """Platten auf der Oberseite eines seg() von a nach b."""
        a, b = Vector(a), Vector(b)
        ax = (b - a).normalized()
        u = Vector(up)
        u = (u - ax * u.dot(ax)).normalized()
        xa = ax.cross(u).normalized()
        for k in range(n):
            t = (k + 0.5) / n
            r = prof(rs, t)
            putf(boxb(bm, a + (b - a) * t + u * (r + 0.004), (r * wk, (b - a).length / n * 0.85, th), xa, u, 0.015), fn)
    
    EMB, EMB2 = (1.0, 0.22, 0.04), (1.0, 0.45, 0.08)
    TOOTH = (0.3, 0.26, 0.19)
    
    
    def _fr(co, sc, off, o=3):
        return 0.5 + 0.5 * noise.fractal(co * sc + Vector(off), 0.5, 2.0, o)
    
    
    def rock_dc(co):
        c = lerp3((0.03, 0.03, 0.034), (0.17, 0.16, 0.155), _fr(co, 6.0, (2, 7, 3)))
        c = lerp3(c, (0.11, 0.05, 0.035), sstep(0.6, 0.8, _fr(co, 3.0, (5, 1, 8))) * 0.5)
        return lerp3(c, (0.012, 0.012, 0.013), sstep(0.55, 0.75, _fr(co, 10.0, (1, 4, 2))) * 0.6)
    
    
    def char_dc(co):
        c = lerp3((0.012, 0.01, 0.01), (0.08, 0.055, 0.048), _fr(co, 7.0, (3, 1, 6)))
        return lerp3(c, (0.12, 0.04, 0.025), sstep(0.62, 0.82, _fr(co, 3.0, (8, 2, 4))) * 0.5)
    
    
    def horn_dc(co):
        return lerp3((0.014, 0.012, 0.012), (0.17, 0.125, 0.09), _fr(co, 9.0, (4, 4, 1), 2) ** 1.6)
    
    
    def tooth_dc(co):
        return lerp3((0.12, 0.1, 0.07), (0.34, 0.29, 0.2), _fr(co, 14.0, (6, 2, 5), 2))
    
    
    def ember_g(co):
        return mul3(EMB, 0.75 + 0.25 * noise.noise(co * 14.0))
    
    
    P = dict(name="Hoellenhund", x=20.0, rough=0.62, ems=2.3, vox=(0.0052, 0.0062, 0.0075, 0.0105), edge=(0.2, 0.13, 0.1), edge_k=0.55, ao=0.9, sym=True, k=1.5)
    
    # HOELLENHUND: muskuloeser, geduckter Hund, Basaltplatten auf dem Ruecken, Glutrisse in der Haut, Stachelkamm, aufgerissenes Maul mit Fangzaehnen
    HU_EL = [((0.0, -0.5, 0.82), (0.44, 0.52, 0.46)), ((0.0, 0.3, 0.76), (0.36, 0.58, 0.36)), ((0.0, 0.88, 0.78), (0.38, 0.36, 0.4))]
    HU_HC, HU_HR = Vector((0.0, -1.42, 0.6)), (0.2, 0.27, 0.18)
    HU_SC, HU_SR = Vector((0.0, -1.72, 0.52)), (0.13, 0.26, 0.1)
    HU_JC, HU_JR = Vector((0.0, -1.68, 0.27)), (0.1, 0.24, 0.05)
    HU_FL = ((0.34, -0.52, 0.82), (0.42, -0.2, 0.42), (0.36, -0.62, 0.12), (0.35, -0.78, 0.04))
    HU_RL = ((0.32, 0.85, 0.72), (0.42, 0.55, 0.42), (0.34, 1.12, 0.24), (0.32, 0.92, 0.04))
    HU_NECK = [(0, -0.8, 0.95), (0, -1.1, 0.8), (0, -1.3, 0.66)]
    HU_TAIL = [(0, 1.1, 0.8), (0, 1.55, 0.98), (0, 1.95, 0.8)]
    
    
    def hu_leg(sx, L):
        return [Vector((sx * q[0], q[1], q[2])) for q in L]
    
    
    def hu_eye(sx):
        return surf(HU_HC, HU_HR, (sx * 0.62, -0.45, 0.5))
    
    def COL_FN(p, nr, m, ao, cav, O):
        t = 0.5 + 0.5 * noise.fractal(p * 3.0 + O[6], 0.5, 2.0, 4)
        base = lerp3((0.012, 0.01, 0.01), (0.09, 0.06, 0.05), t)
        base = lerp3(base, (0.17, 0.06, 0.035), sstep(0.62, 0.82, 0.5 + 0.5 * noise.fractal(p * 2.2 + O[2], 0.5, 2.0, 3)) * 0.5)
        base = lerp3(base, (0.11, 0.075, 0.06), sstep(-0.1, -0.8, nr.z) * 0.4)
        base = mul3(base, 1.0 - 0.5 * m[3])
        base = lerp3(base, (0.005, 0.004, 0.004), m[2] * 0.8)
        base = lerp3(base, (0.004, 0.003, 0.003), clamp(m[5] * 1.2) * 0.75)
        base = lerp3(base, (0.03, 0.007, 0.005), clamp(m[0] * 1.3) * 0.9)
        base = mul3(base, 1.0 - 0.5 * clamp(-cav))
        g = sstep(0.25, 0.9, m[4]) * (0.7 + 0.3 * noise.noise(p * 13.0 + O[3]))
        g = max(g, sstep(0.6, 1.0, m[0]) * 0.22)
        return base, mul3(EMB, clamp(g * 0.9))
    
    
    def DETAILS(bm, colored):
        put = make_put(bm, colored)
        putf = make_putf(bm, colored)
        rnd = random.Random(111)
        UP = Vector((0, 0, 1))
        GR = (0.07, 0.06, 0.055)
        for i in range(12):
            y = -0.85 + 0.17 * i
            s = 1.0 - 0.25 * abs(i - 3) / 8.0
            plate(bm, putf, HU_EL, 0.0, y, 0.3 * s, 0.17, 0.05, rock_dc)
            for sx in (-1, 1):
                plate(bm, putf, HU_EL, sx * 0.26 * s, y + 0.08, 0.17 * s, 0.15, 0.04, rock_dc, yaw=sx * 0.4)
                plate(bm, putf, HU_EL, sx * 0.4 * s, y, 0.11, 0.13, 0.035, rock_dc, yaw=sx * 0.75)
            e = etop(HU_EL, 0.0, y + 0.085)
            if e is not None:
                spike(bm, put, e[0] + e[1] * 0.04, e[1] + Vector((0, 0.5, 0)), 0.13 + 0.05 * math.sin(i * 0.7), 0.034, GR)
        limb_plates(bm, putf, HU_NECK[0], HU_NECK[2], [0.27, 0.23, 0.2], 3, rock_dc, 0.04, 1.1)
        for k in range(7):
            t = k / 6.0
            c = bez(HU_TAIL, t)
            if t < 0.9:
                spike(bm, put, c + UP * (prof([0.13, 0.095, 0.0], t) + 0.0), UP * 0.8 + Vector((0, 0.4, 0)), 0.11 * (1.0 - 0.5 * t), 0.028, GR)
        spike(bm, put, bez(HU_TAIL, 1.0), (0, 0.8, -0.2), 0.16, 0.03, GR)
        HC, HR, SC_, SR, JC, JR = HU_HC, HU_HR, HU_SC, HU_SR, HU_JC, HU_JR
        for sx in (-1, 1):
            E = hu_eye(sx)
            n = (E - HC).normalized()
            put(ell(bm, E + n * 0.0, (0.06, 0.06, 0.05), seg=8), (0.004, 0.003, 0.003))
            put(ell(bm, E + n * 0.012 + Vector((0, -0.01, 0)), (0.042, 0.036, 0.034), seg=8), (0.5, 0.1, 0.02), mul3(EMB, 1.0))
            putf(ell(bm, E + Vector((0, 0.02, 0.06)), (0.09, 0.07, 0.035), rot=(0, 0, sx * 0.35), seg=8), rock_dc)
            B = HC + Vector((sx * 0.1, 0.1, 0.15))
            putf(curve3(bm, B, B + Vector((sx * 0.1, 0.12, 0.2)), B + Vector((sx * 0.2, 0.3, 0.3)), [0.055, 0.038, 0.0], n=8, nv=6), horn_dc)
            C = HC + Vector((sx * 0.16, -0.05, 0.1))
            putf(curve3(bm, C, C + Vector((sx * 0.14, 0.1, 0.06)), C + Vector((sx * 0.3, 0.2, 0.0)), [0.04, 0.028, 0.0], n=7, nv=5), horn_dc)
            put(ell(bm, SC_ + Vector((sx * 0.045, -0.24, 0.06)), (0.02, 0.014, 0.012), seg=6), (0.003, 0.003, 0.003))
            spike(bm, put, (sx * 0.085, -1.9, 0.43), (0, -0.3, -1.0), 0.15, 0.024, TOOTH, nv=5)
            spike(bm, put, (sx * 0.06, -1.9, 0.2), (0, -0.3, 1.0), 0.13, 0.022, TOOTH, nv=5)
            S0, E0, W0, F0 = hu_leg(sx, HU_FL)
            H0, K0, A0, G0 = hu_leg(sx, HU_RL)
            limb_plates(bm, putf, S0, E0, [0.17, 0.13, 0.12], 3, rock_dc, 0.04, 1.3)
            limb_plates(bm, putf, H0, K0, [0.18, 0.15, 0.12], 3, rock_dc, 0.04, 1.3)
            limb_plates(bm, putf, K0, A0, [0.12, 0.08, 0.075], 2, rock_dc, 0.03, 1.2)
            spike(bm, put, E0 + Vector((sx * 0.08, 0.1, 0.0)), (sx * 0.3, 1.0, 0.3), 0.15, 0.035, GR)
            spike(bm, put, A0 + Vector((0, 0.06, 0.04)), (0, 1.0, 0.4), 0.16, 0.035, GR)
            for F, dy in ((F0, -0.1), (G0, -0.1)):
                for k in range(4):
                    finger(bm, putf, F + Vector(((k - 1.5) * 0.034, dy, 0.045)), ((k - 1.5) * 0.14, -1.0, 0.0), (0, 0, -1), (0.07, 0.06, 0.1), 0.023, 0.3, char_dc, horn_dc)
    
        def zu(x, y):
            q = 1.0 - (x / SR[0]) ** 2 - ((y - SC_.y) / SR[1]) ** 2
            return SC_.z - SR[2] * math.sqrt(max(0.0, q)) - 0.01
    
        def zl(x, y):
            q = 1.0 - (x / JR[0]) ** 2 - ((y - JC.y) / JR[1]) ** 2
            return JC.z + JR[2] * math.sqrt(max(0.0, q)) - 0.01
    
        teeth_arc(bm, put, 0.0, SC_.y, SR[0], SR[1], zu, 0.015, 15, 0.075, rnd, False, a0=-2.0, a1=2.0, rim=0.93)
        teeth_arc(bm, put, 0.0, JC.y, JR[0], JR[1], zl, 0.013, 13, 0.07, rnd, True, a0=-1.9, a1=1.9, rim=0.93)
        put(ell(bm, (0, -1.66, 0.35), (0.075, 0.18, 0.035), seg=10), (0.15, 0.02, 0.015), mul3(EMB, 0.3))
    
    S = dict(**P, col=COL_FN, details=DETAILS)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def phase_paint():
        ob = new_obj("DT_High", OB("DT_High0").data.copy(), LOC)
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        M = []
        for k in range(6):
            arr = [0.0] * n
            me.attributes["m%d" % k].data.foreach_get("value", arr)
            M.append(arr)
        cl = bm.verts.layers.float_color.new("Color")
        gl = bm.verts.layers.float_color.new("Glow")
        bvh = BVHTree.FromBMesh(bm)
        NR = 7
        dirs = []
        for i in range(NR):
            z = math.sqrt((i + 0.5) / NR)
            ph = i * 2.399963
            s = math.sqrt(max(0.0, 1 - z * z))
            dirs.append((s * math.cos(ph), s * math.sin(ph), z))
        fn = S["col"]
        ak = S["ao"]
        EDGE, EK = S["edge"], S["edge_k"]
        for v in bm.verts:
            i = v.index
            p = v.co
            nr = v.normal
            up0 = Vector((0, 0, 1)) if abs(nr.z) < 0.9 else Vector((0, 1, 0))
            t = up0.cross(nr).normalized()
            bn = nr.cross(t)
            o = p + nr * 0.012
            occ = 0
            for dx, dy, dz in dirs:
                if bvh.ray_cast(o, t * dx + bn * dy + nr * dz, 0.42)[0] is not None:
                    occ += 1
            ao = 1.0 - occ / float(NR)
            cav = 0.0
            le = v.link_edges
            if le:
                avg = Vector((0, 0, 0))
                ml = 0.0
                for e in le:
                    avg += e.other_vert(v).co
                    ml += e.calc_length()
                avg /= len(le)
                ml /= len(le)
                cav = clamp((avg - p).dot(nr) / max(ml, 1e-5) * 3.5, -1.0, 1.0)
            m = [M[k][i] for k in range(6)]
            base, glow = fn(p, nr, m, ao, cav, OFFS)
            if EK > 0.0:
                wr = clamp(max(cav, 0.0) * 1.3) * EK * (0.4 + 0.6 * (noise.noise(p * 17.0 + OFFS[1]) * 0.5 + 0.5))
                base = lerp3(base, EDGE, wr)
            aoc = (1.0 - ak) + ak * (ao ** 1.3)
            base = mul3(base, aoc)
            v[cl] = (clamp(base[0]), clamp(base[1]), clamp(base[2]), 1.0)
            v[gl] = (clamp(glow[0]), clamp(glow[1]), clamp(glow[2]), 1.0)
        S["details"](bm, True)
        bm.to_mesh(me)
        bm.free()
        for k in list(me.attributes.keys()):
            if len(k) == 2 and k.startswith("m") and k[1].isdigit():
                me.attributes.remove(me.attributes[k])
        me.color_attributes.active_color = me.color_attributes["Color"]
        smooth_all(me)
        return {"tris_high": tris(ob)}
    
    
    # ---------------------------------------------------------------- Phase 4: low (Spielmodell) + UV
    def phase_low():
        kill(LOW_NAME)
        bo = OB("DT_Body")
        det = bmesh.new()
        S["details"](det, False)
        det_me = bpy.data.meshes.new("DT_det")
        det.to_mesh(det_me)
        det.free()
        det_tris = sum(len(p.vertices) - 2 for p in det_me.polygons)
        bpy.data.meshes.remove(det_me)
        body_tris = tris(bo)
        low = new_obj(LOW_NAME, bo.data.copy(), LOC)
        sel(low)
        md = low.modifiers.new("DT_dec", "DECIMATE")
        md.decimate_type = "COLLAPSE"
        md.ratio = max(0.005, (LOW_TARGET - det_tris) / float(body_tris))
        md.use_collapse_triangulate = True
        md.use_symmetry = bool(S.get("sym", True))
        md.symmetry_axis = "X"
        bpy.ops.object.modifier_apply(modifier=md.name)
        bm = bmesh.new()
        bm.from_mesh(low.data)
        S["details"](bm, False)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
        bm.to_mesh(low.data)
        bm.free()
        low.data.validate()
        smooth_all(low.data)
        sel(low)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.006, area_weight=0.5)
        bpy.ops.uv.pack_islands(rotate=True, margin=0.005)
        bpy.ops.object.mode_set(mode="OBJECT")
        me = low.data
        uvl = me.uv_layers.active
        ua = 0.0
        for p in me.polygons:
            pts = [uvl.data[li].uv for li in p.loop_indices]
            for q in range(1, len(pts) - 1):
                a, b, c = pts[0], pts[q], pts[q + 1]
                ua += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) * 0.5
        zs = [v.co.z for v in me.vertices]
        return {"tris_low": tris(low), "det_tris": det_tris, "uv_area_used": round(ua, 3), "zmin": round(min(zs), 3), "dims": [round(x, 2) for x in low.dimensions]}
    
    
    result = {"paint": phase_paint(), "low": phase_low()}

##### PHASE hund_C.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    P = dict(name="Hoellenhund", x=20.0, rough=0.62, ems=2.3, vox=(0.0052, 0.0062, 0.0075, 0.0105), edge=(0.2, 0.13, 0.1), edge_k=0.55, ao=0.9, sym=True, k=1.5)
    
    S = dict(**P)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def new_img(name, col, cs):
        old = bpy.data.images.get(name)
        if old is not None:
            bpy.data.images.remove(old)
        im = bpy.data.images.new(name, TEX, TEX, alpha=False)
        im.generated_color = col
        im.colorspace_settings.name = cs
        return im
    
    
    def phase_bake():
        low = OB(LOW_NAME)
        high = OB("DT_High")
        hm = bpy.data.materials.new("MAT_DT_HighBake")
        hm.use_nodes = True
        nt = hm.node_tree
        nt.nodes.clear()
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        em = nt.nodes.new("ShaderNodeEmission")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(vc.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])
        high.data.materials.clear()
        high.data.materials.append(hm)
        lm = bpy.data.materials.new("MAT_DT_LowBake")
        lm.use_nodes = True
        low.data.materials.clear()
        low.data.materials.append(lm)
        lt = lm.node_tree
        tgt = lt.nodes.new("ShaderNodeTexImage")
        tgt.name = "BAKE_T"
        nm = S["name"]
        im_n1 = new_img("DT_N1", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        im_c = new_img("T_" + nm + "_BaseColor", (0.02, 0.02, 0.02, 1.0), "sRGB")
        im_g = new_img("T_" + nm + "_Emissive", (0.0, 0.0, 0.0, 1.0), "sRGB")
        im_n2 = new_img("T_" + nm + "_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        old_engine = SC.render.engine
        SC.render.engine = "CYCLES"
        old_samples = SC.cycles.samples
        SC.cycles.samples = 8
        SC.cycles.device = "CPU"
        bk = SC.render.bake
        old_bk = (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space)
        times = {}
    
        def run(kind, img, selected):
            t = time.time()
            tgt.image = img
            lt.nodes.active = tgt
            bk.use_selected_to_active = selected
            bpy.ops.object.select_all(action="DESELECT")
            if selected:
                high.select_set(True)
            low.select_set(True)
            bpy.context.view_layer.objects.active = low
            bpy.ops.object.bake(type=kind)
            times[img.name] = round(time.time() - t, 1)
    
        try:
            bk.target = "IMAGE_TEXTURES"
            bk.use_clear = True
            bk.margin = 6
            bk.cage_extrusion = 0.08
            bk.max_ray_distance = 0.18
            bk.normal_space = "TANGENT"
            run("NORMAL", im_n1, True)
            run("EMIT", im_c, True)
            vc.layer_name = "Glow"
            run("EMIT", im_g, True)
            for nd in [x for x in lt.nodes if x.type == "BSDF_PRINCIPLED"]:
                lt.nodes.remove(nd)
            pb = lt.nodes.new("ShaderNodeBsdfPrincipled")
            lo = next(nd for nd in lt.nodes if nd.type == "OUTPUT_MATERIAL")
            lt.links.new(pb.outputs["BSDF"], lo.inputs["Surface"])
            nmn = lt.nodes.new("ShaderNodeNormalMap")
            nmn.uv_map = low.data.uv_layers.active.name
            imn = lt.nodes.new("ShaderNodeTexImage")
            imn.image = im_n1
            lt.links.new(imn.outputs["Color"], nmn.inputs["Color"])
            tc = lt.nodes.new("ShaderNodeTexCoord")
            n_fine = lt.nodes.new("ShaderNodeTexNoise")
            n_fine.inputs["Scale"].default_value = 140.0
            n_fine.inputs["Detail"].default_value = 8.0
            n_fine.inputs["Roughness"].default_value = 0.62
            n_mid = lt.nodes.new("ShaderNodeTexNoise")
            n_mid.inputs["Scale"].default_value = 38.0
            n_mid.inputs["Detail"].default_value = 5.0
            for nn in (n_fine, n_mid):
                lt.links.new(tc.outputs["Object"], nn.inputs["Vector"])
            h1 = lt.nodes.new("ShaderNodeMath")
            h1.operation = "MULTIPLY_ADD"
            h1.inputs[1].default_value = 0.6
            lt.links.new(n_fine.outputs["Fac"], h1.inputs[0])
            lt.links.new(n_mid.outputs["Fac"], h1.inputs[2])
            bmp = lt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.9
            bmp.inputs["Distance"].default_value = 0.004
            lt.links.new(h1.outputs["Value"], bmp.inputs["Height"])
            lt.links.new(nmn.outputs["Normal"], bmp.inputs["Normal"])
            lt.links.new(bmp.outputs["Normal"], pb.inputs["Normal"])
            run("NORMAL", im_n2, False)
        finally:
            SC.render.engine = old_engine
            SC.cycles.samples = old_samples
            (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space) = old_bk
        return {"bake_s": times, "engine_back": SC.render.engine}
    
    
    # ---------------------------------------------------------------- Phase 6: final (Material, aufraeumen, Export)
    def phase_final():
        low = OB(LOW_NAME)
        nm = S["name"]
        im_c = bpy.data.images["T_" + nm + "_BaseColor"]
        im_g = bpy.data.images["T_" + nm + "_Emissive"]
        im_n = bpy.data.images["T_" + nm + "_Normal"]
        low.data.materials.clear()
        m = bpy.data.materials.new("MAT_DT_" + nm)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        pb = nt.nodes.new("ShaderNodeBsdfPrincipled")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(pb.outputs["BSDF"], outn.inputs["Surface"])
        pb.inputs["Roughness"].default_value = S["rough"]
        pb.inputs["Metallic"].default_value = 0.0
        for im, k in ((im_c, "c"), (im_g, "g"), (im_n, "n")):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.name = "TEX_" + k
            nd.image = im
        nmn = nt.nodes.new("ShaderNodeNormalMap")
        nmn.uv_map = low.data.uv_layers.active.name
        nt.links.new(nt.nodes["TEX_c"].outputs["Color"], pb.inputs["Base Color"])
        nt.links.new(nt.nodes["TEX_g"].outputs["Color"], pb.inputs["Emission Color"])
        pb.inputs["Emission Strength"].default_value = S["ems"]
        nt.links.new(nt.nodes["TEX_n"].outputs["Color"], nmn.inputs["Color"])
        nt.links.new(nmn.outputs["Normal"], pb.inputs["Normal"])
        low.data.materials.append(m)
        for im in (im_c, im_g, im_n):
            im.pack()
        for k in ("DT_High",):
            kill(k)
        for mn in ("MAT_DT_HighBake", "MAT_DT_LowBake"):
            mm = bpy.data.materials.get(mn)
            if mm is not None:
                bpy.data.materials.remove(mm)
        n1 = bpy.data.images.get("DT_N1")
        if n1 is not None:
            bpy.data.images.remove(n1)
        ks = S.get("k", 1.0)
        if ks != 1.0:
            sel(low)
            low.scale = (ks, ks, ks)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        zmin = min(v.co.z for v in low.data.vertices)
        sel(low)
        low.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
        low.data.update()
        low.location = LOC
        return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}
    
    
    result = {"bake": phase_bake(), "final": phase_final()}

##### PHASE titan_A.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    P = dict(name="Feuertitan", x=26.0, rough=0.66, ems=2.4, vox=(0.0068, 0.0078, 0.0095, 0.012), edge=(0.24, 0.17, 0.13), edge_k=0.6, ao=0.9, sym=True, k=2.0)
    
    # FEUERTITAN: Lava- und Basaltkoloss, massige Schultern, Glutkern in der Brust, brechende Felsplatten, Basaltkrone, Faustdornen
    TI_CORE = Vector((0.0, -0.45, 1.62))
    TI_CH = (Vector((0.0, -0.05, 1.6)), (0.58, 0.4, 0.52))
    TI_AB = (Vector((0.0, -0.02, 1.2)), (0.45, 0.33, 0.3))
    TI_HD = (Vector((0.0, -0.36, 2.0)), (0.2, 0.22, 0.17))
    TI_JW = (Vector((0.0, -0.44, 1.86)), (0.15, 0.17, 0.08))
    TI_ARM = ((0.8, -0.05, 1.8), (0.95, -0.12, 1.22), (0.9, -0.32, 0.68))
    TI_LEG = ((0.28, 0.0, 1.1), (0.3, -0.06, 0.62), (0.3, 0.0, 0.2))
    TI_FIST = Vector((0.9, -0.4, 0.46))
    
    
    def ti_pts(sx, L):
        return [Vector((sx * q[0], q[1], q[2])) for q in L]
    
    def BODY(bm):
        ell(bm, TI_AB[0], TI_AB[1], seg=22)
        ell(bm, TI_CH[0], TI_CH[1], seg=26)
        ell(bm, (0, 0.2, 1.78), (0.45, 0.25, 0.35), seg=18)
        ell(bm, (0, 0.0, 0.98), (0.44, 0.3, 0.22), seg=16)
        ell(bm, TI_HD[0], TI_HD[1], seg=18)
        ell(bm, TI_JW[0], TI_JW[1], seg=14)
        ell(bm, (0, -0.5, 2.07), (0.24, 0.1, 0.06), seg=12)
        tube(bm, [(0, -0.12, 1.9), (0, -0.25, 1.98)], [0.17, 0.15], 10)
        for sx in (-1, 1):
            S0, E0, W0 = ti_pts(sx, TI_ARM)
            H0, K0, A0 = ti_pts(sx, TI_LEG)
            ell(bm, (sx * 0.68, 0.0, 1.88), (0.34, 0.32, 0.3), seg=18)
            seg(bm, S0, E0, [0.25, 0.21, 0.2], n=7, nv=14)
            ell(bm, E0, (0.2, 0.2, 0.2), seg=12)
            seg(bm, E0, W0, [0.2, 0.17, 0.2], n=7, nv=14)
            ell(bm, (sx * 0.9, -0.4, 0.46), (0.27, 0.29, 0.26), seg=16)
            seg(bm, H0, K0, [0.27, 0.22, 0.2], n=6, nv=14)
            ell(bm, K0, (0.2, 0.2, 0.2), seg=12)
            seg(bm, K0, A0, [0.2, 0.18, 0.19], n=6, nv=14)
            ell(bm, (sx * 0.3, -0.14, 0.1), (0.26, 0.38, 0.1), seg=14)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    
    
    def BIG(p, nr):
        if p.z < 0.0:
            return Vector((0.0, 0.0, -p.z))
        d = 0.0
        r = (p - TI_CORE).length
        if r < 0.26 and p.y < -0.2:
            d -= 0.11 * (1.0 - r / 0.26) ** 1.3
        for sx in (-1, 1):
            r = (p - (TI_HD[0] + Vector((sx * 0.09, -0.19, 0.03)))).length
            if r < 0.05:
                d -= 0.03 * (1.0 - r / 0.05) ** 2
        return d
    
    
    def DISP(p, nr, O):
        dd, pts = noise.voronoi(p * 5.2 + O[1])
        e = 1.0 - sstep(0.0, 0.07, dd[1] - dd[0])
        d = -0.032 * e + 0.014 * sstep(0.08, 0.35, dd[1] - dd[0]) + 0.012 * noise.fractal(p * 3.0 + O[0], 0.5, 2.0, 4)
        dd2, pts2 = noise.voronoi(p * 16.0 + O[2])
        e2 = 1.0 - sstep(0.0, 0.1, dd2[1] - dd2[0])
        d -= 0.006 * e2
        cr = 1.0 - sstep(0.0, 0.03, abs(noise.noise(p * 5.0 + O[3])))
        d -= 0.02 * cr
        pit = noise.noise(p * 22.0 + O[4])
        d -= 0.004 * sstep(0.2, 0.6, pit)
        heat = sstep(0.4, 0.72, 0.5 + 0.5 * noise.fractal(p * 1.8 + O[5], 0.5, 2.0, 3))
        grime = clamp(0.5 + 0.5 * noise.fractal(p * 2.0 + O[7], 0.5, 2.0, 3))
        d += 0.002 * noise.noise(p * 46.0 + O[7])
        return d, (cr, e2, e, grime, heat, 0.5 + 0.5 * noise.noise(pts[0] * 1.7 + O[6]))
    
    S = dict(**P, body=BODY, big=BIG, disp=DISP)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def apply_big(ob):
        fn = S["big"]
        if fn is None:
            return
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.normal_update()
        for v in bm.verts:
            dv = fn(v.co, v.normal)
            if isinstance(dv, Vector):
                v.co = v.co + dv
            elif dv != 0.0:
                v.co = v.co + v.normal * dv
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
    
    
    def phase_shape():
        clean_all()
        bm = bmesh.new()
        S["body"](bm)
        me = bpy.data.meshes.new("DT_Block")
        bm.to_mesh(me)
        bm.free()
        area = sum(p.area for p in me.polygons)
        used = None
        for vx in S["vox"][:3]:
            ob = new_obj("DT_High0", me.copy(), LOC)
            sel(ob)
            md = ob.modifiers.new("DT_rm", "REMESH")
            md.mode = "VOXEL"
            md.voxel_size = vx
            md.adaptivity = 0.0
            bpy.ops.object.modifier_apply(modifier=md.name)
            if tris(ob) <= 1000000:
                used = vx
                break
        md = ob.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 14
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(ob.data)
        apply_big(ob)
        hi_tris = tris(ob)
        bo = new_obj("DT_Body", me, LOC)
        sel(bo)
        md = bo.modifiers.new("DT_rm", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = S["vox"][3]
        md.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=md.name)
        md = bo.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 8
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(bo.data)
        apply_big(bo)
        zs = [v.co.z for v in bo.data.vertices]
        return {"blockout_area": round(area, 2), "voxel_high": used, "tris_high0": hi_tris, "tris_body": tris(bo), "zmin": round(min(zs), 3), "zmax": round(max(zs), 3), "dims": [round(x, 2) for x in bo.dimensions]}
    
    
    # ---------------------------------------------------------------- Phase 2: detail (Displacement)
    def phase_detail():
        ob = OB("DT_High0")
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        A = [[0.0] * n for _ in range(6)]
        fn = S["disp"]
        for v in bm.verts:
            d, m = fn(v.co.copy(), v.normal.copy(), OFFS)
            v.co = v.co + v.normal * d
            for k in range(6):
                A[k][v.index] = m[k]
        bm.to_mesh(me)
        bm.free()
        for k in range(6):
            at = me.attributes.new("m%d" % k, "FLOAT", "POINT")
            at.data.foreach_set("value", A[k])
        me.update()
        return {"verts": n, "mask_means": [round(sum(a) / n, 3) for a in A]}
    
    
    result = {"shape": phase_shape(), "detail": phase_detail()}

##### PHASE titan_B.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    def etop(el, x, y):
        """Oberkante z der Ellipsoid-Liste el [(c, r)] bei (x, y) plus Normale (Naeherung)."""
        best = None
        for c, r in el:
            q = 1.0 - ((x - c[0]) / r[0]) ** 2 - ((y - c[1]) / r[1]) ** 2
            if q > 0.0:
                z = c[2] + r[2] * math.sqrt(q)
                if best is None or z > best[0]:
                    best = (z, c, r)
        if best is None:
            return None
        z, c, r = best
        n = Vector(((x - c[0]) / r[0] ** 2, (y - c[1]) / r[1] ** 2, (z - c[2]) / r[2] ** 2)).normalized()
        return Vector((x, y, z)), n
    
    
    def plate(bm, putf, el, x, y, w, ln, th, fn, bev=0.02, sink=0.012, yaw=0.0):
        """Basaltplatte aufgelegt auf die Oberflaeche der Ellipsoid-Liste el bei (x, y)."""
        r = etop(el, x, y)
        if r is None:
            return
        p, n = r
        xa = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        xa = (xa - n * xa.dot(n)).normalized()
        putf(boxb(bm, p - n * sink + n * th * 0.5, (w, ln, th), xa, n, bev), fn)
    
    
    def obs_dc(co):
        c = lerp3((0.008, 0.008, 0.014), (0.07, 0.07, 0.1), _fr(co, 8.0, (5, 3, 9)) ** 1.5)
        return lerp3(c, (0.1, 0.03, 0.03), sstep(0.7, 0.85, _fr(co, 4.0, (2, 6, 1))) * 0.35)
    
    
    def hex_col(bm, putf, base, d, ln, r, fn, top=0.85, nv=6, bend=(0.0, 0.0, 0.0)):
        """Basaltsaeule: sechskantiges Prisma mit leicht verjuengtem, gekapptem Ende."""
        d = Vector(d).normalized()
        b = Vector(bend)
        base = Vector(base)
        putf(tube(bm, [base, base + d * ln * 0.5 + b * ln * 0.25, base + d * ln + b * ln, base + d * (ln + 0.001) + b * ln], [r, r * 0.95, r * top, 0.0], nv), fn)
    
    
    def teeth_arc(bm, put, cx, cy, rx, ry, z0, ex, n, ln, rnd, up, base_fn=None, col=None, a0=-0.95, a1=0.95, rim=0.9):
        """Zahnreihe auf einem Halbellipsen-Rand (Mitte cx,cy; Front bei -y)."""
        for k in range(n):
            a = a0 + (a1 - a0) * k / (n - 1.0)
            x = cx + rx * rim * math.sin(a)
            y = cy - ry * rim * math.cos(a)
            z = z0(x, y) if callable(z0) else z0
            l_ = ln * (0.75 + 0.5 * rnd.random()) * (1.0 + 0.5 * (abs(a) < 0.12))
            put(tube(bm, [Vector((x, y, z)), Vector((x, y - 0.1 * l_, z + (l_ if up else -l_)))], [ex, 0.0], 4), col if col is not None else TOOTH)
    
    
    
    def limb_plates(bm, putf, a, b, rs, n, fn, th=0.035, wk=1.5, up=(0, 0, 1)):
        """Platten auf der Oberseite eines seg() von a nach b."""
        a, b = Vector(a), Vector(b)
        ax = (b - a).normalized()
        u = Vector(up)
        u = (u - ax * u.dot(ax)).normalized()
        xa = ax.cross(u).normalized()
        for k in range(n):
            t = (k + 0.5) / n
            r = prof(rs, t)
            putf(boxb(bm, a + (b - a) * t + u * (r + 0.004), (r * wk, (b - a).length / n * 0.85, th), xa, u, 0.015), fn)
    
    
    def splate(bm, putf, c, r, d, w, ln, th, fn, bev=0.02, tilt=0.0):
        """Platte auf der Ellipsoid-Oberflaeche (Mitte c, Radien r) in Richtung d, waagerecht ausgerichtet."""
        p = surf(c, r, d)
        n = Vector(((p[0] - c[0]) / r[0] ** 2, (p[1] - c[1]) / r[1] ** 2, (p[2] - c[2]) / r[2] ** 2)).normalized()
        xa = n.cross(Vector((0, 0, 1)))
        if xa.length < 0.2:
            xa = Vector((1, 0, 0))
        xa = (xa.normalized() * math.cos(tilt) + n.cross(xa.normalized()) * math.sin(tilt)).normalized()
        putf(boxb(bm, p - n * 0.012 + n * th * 0.5, (w, ln, th), xa, n, bev), fn)
    
    EMB, EMB2 = (1.0, 0.22, 0.04), (1.0, 0.45, 0.08)
    TOOTH = (0.3, 0.26, 0.19)
    
    
    def _fr(co, sc, off, o=3):
        return 0.5 + 0.5 * noise.fractal(co * sc + Vector(off), 0.5, 2.0, o)
    
    
    def rock_dc(co):
        c = lerp3((0.03, 0.03, 0.034), (0.17, 0.16, 0.155), _fr(co, 6.0, (2, 7, 3)))
        c = lerp3(c, (0.11, 0.05, 0.035), sstep(0.6, 0.8, _fr(co, 3.0, (5, 1, 8))) * 0.5)
        return lerp3(c, (0.012, 0.012, 0.013), sstep(0.55, 0.75, _fr(co, 10.0, (1, 4, 2))) * 0.6)
    
    
    def char_dc(co):
        c = lerp3((0.012, 0.01, 0.01), (0.08, 0.055, 0.048), _fr(co, 7.0, (3, 1, 6)))
        return lerp3(c, (0.12, 0.04, 0.025), sstep(0.62, 0.82, _fr(co, 3.0, (8, 2, 4))) * 0.5)
    
    
    def horn_dc(co):
        return lerp3((0.014, 0.012, 0.012), (0.17, 0.125, 0.09), _fr(co, 9.0, (4, 4, 1), 2) ** 1.6)
    
    
    def tooth_dc(co):
        return lerp3((0.12, 0.1, 0.07), (0.34, 0.29, 0.2), _fr(co, 14.0, (6, 2, 5), 2))
    
    
    def ember_g(co):
        return mul3(EMB, 0.75 + 0.25 * noise.noise(co * 14.0))
    
    
    P = dict(name="Feuertitan", x=26.0, rough=0.66, ems=2.4, vox=(0.0068, 0.0078, 0.0095, 0.012), edge=(0.24, 0.17, 0.13), edge_k=0.6, ao=0.9, sym=True, k=2.0)
    
    # FEUERTITAN: Lava- und Basaltkoloss, massige Schultern, Glutkern in der Brust, brechende Felsplatten, Basaltkrone, Faustdornen
    TI_CORE = Vector((0.0, -0.45, 1.62))
    TI_CH = (Vector((0.0, -0.05, 1.6)), (0.58, 0.4, 0.52))
    TI_AB = (Vector((0.0, -0.02, 1.2)), (0.45, 0.33, 0.3))
    TI_HD = (Vector((0.0, -0.36, 2.0)), (0.2, 0.22, 0.17))
    TI_JW = (Vector((0.0, -0.44, 1.86)), (0.15, 0.17, 0.08))
    TI_ARM = ((0.8, -0.05, 1.8), (0.95, -0.12, 1.22), (0.9, -0.32, 0.68))
    TI_LEG = ((0.28, 0.0, 1.1), (0.3, -0.06, 0.62), (0.3, 0.0, 0.2))
    TI_FIST = Vector((0.9, -0.4, 0.46))
    
    
    def ti_pts(sx, L):
        return [Vector((sx * q[0], q[1], q[2])) for q in L]
    
    def COL_FN(p, nr, m, ao, cav, O):
        t = m[5]
        base = lerp3((0.02, 0.02, 0.024), (0.17, 0.155, 0.15), t * (0.6 + 0.4 * (0.5 + 0.5 * noise.fractal(p * 4.0 + O[6], 0.5, 2.0, 3))))
        base = lerp3(base, (0.13, 0.055, 0.035), sstep(0.62, 0.82, 0.5 + 0.5 * noise.fractal(p * 2.5 + O[5], 0.5, 2.0, 3)) * 0.5)
        base = mul3(base, 1.0 - 0.5 * m[3])
        base = lerp3(base, (0.012, 0.012, 0.014), m[1] * 0.7)
        base = lerp3(base, (0.05, 0.011, 0.008), clamp(m[0] * 1.3) * 0.85)
        base = lerp3(base, (0.04, 0.01, 0.007), m[2] * 0.9)
        base = mul3(base, 1.0 - 0.5 * clamp(-cav))
        g = sstep(0.45, 0.95, m[2]) * (0.25 + 0.75 * m[4])
        g = max(g, sstep(0.6, 1.0, m[0]) * 0.7 * m[4])
        d = (p - TI_CORE).length
        if d < 0.27 and p.y < -0.2:
            base = lerp3(base, (0.05, 0.012, 0.008), 0.8)
            g = max(g, clamp(0.9 * sstep(0.27, 0.12, d)))
        return base, mul3(EMB, clamp(g * 0.85))
    
    
    def DETAILS(bm, colored):
        put = make_put(bm, colored)
        putf = make_putf(bm, colored)
        rnd = random.Random(121)
        UP = Vector((0, 0, 1))
        GR = (0.07, 0.06, 0.055)
        # Glutkern und Plattenkranz
        put(ell(bm, TI_CORE + Vector((0, 0.07, 0)), (0.15, 0.1, 0.15), seg=14), (0.5, 0.08, 0.02), mul3(EMB, 1.0))
        for k in range(9):
            a = 6.2832 * k / 9.0 + 0.2
            p = TI_CORE + Vector((math.cos(a) * 0.28, 0.02, math.sin(a) * 0.28))
            za = Vector((math.cos(a) * 0.6, -0.8, math.sin(a) * 0.6))
            putf(boxb(bm, p, (0.17, 0.13 + 0.04 * (k % 2), 0.065), Vector((-math.sin(a), 0, math.cos(a))), za, 0.02), rock_dc)
        # Brust-, Bauch- und Schulterplatten
        for sx in (-1, 1):
            splate(bm, putf, TI_CH[0], TI_CH[1], (sx * 0.62, -0.7, 0.4), 0.3, 0.2, 0.07, rock_dc, tilt=sx * 0.2)
            splate(bm, putf, TI_CH[0], TI_CH[1], (sx * 0.7, -0.6, -0.35), 0.26, 0.2, 0.07, rock_dc, tilt=-sx * 0.2)
            splate(bm, putf, TI_CH[0], TI_CH[1], (sx * 1.0, 0.1, 0.5), 0.3, 0.26, 0.08, rock_dc)
            for k in range(3):
                splate(bm, putf, TI_AB[0], TI_AB[1], (sx * 0.4, -1.0, 0.7 - 0.7 * k), 0.24, 0.17, 0.06, rock_dc)
            S0, E0, W0 = ti_pts(sx, TI_ARM)
            H0, K0, A0 = ti_pts(sx, TI_LEG)
            limb_plates(bm, putf, S0, E0, [0.25, 0.21, 0.2], 3, rock_dc, 0.06, 1.5)
            limb_plates(bm, putf, E0, W0, [0.2, 0.17, 0.2], 3, rock_dc, 0.06, 1.5)
            limb_plates(bm, putf, H0, K0, [0.27, 0.22, 0.2], 2, rock_dc, 0.06, 1.5, up=(0, -0.6, 1))
            limb_plates(bm, putf, K0, A0, [0.2, 0.18, 0.19], 2, rock_dc, 0.05, 1.5, up=(0, -0.6, 1))
            splate(bm, putf, tuple(K0), (0.2, 0.2, 0.2), (0, -1.0, 0.2), 0.2, 0.2, 0.06, rock_dc)
            # Schulterplatte und Saeulen
            sh = Vector((sx * 0.68, 0.0, 1.88))
            splate(bm, putf, sh, (0.34, 0.32, 0.3), (sx * 0.6, -0.1, 1.0), 0.36, 0.32, 0.09, rock_dc, tilt=sx * 0.3)
            for k in range(4):
                a = 0.35 + k * 0.5
                b = sh + Vector((sx * math.cos(a) * 0.2, math.sin(a) * 0.15 - 0.02, 0.26))
                hex_col(bm, putf, b, (sx * 0.5 * (k + 1) * 0.5, -0.2 + 0.25 * k, 1.0), 0.28 + 0.07 * k, 0.07 + 0.01 * (k % 2), rock_dc, 0.8)
            # Faust
            F = Vector((sx * 0.9, -0.4, 0.46))
            for k in range(4):
                b = F + Vector((sx * (k - 1.5) * 0.1, -0.24, 0.1 - 0.02 * abs(k - 1.5)))
                hex_col(bm, putf, b, ((k - 1.5) * 0.12 * sx, -1.0, 0.3), 0.2, 0.05, rock_dc, 0.7)
            for k in range(3):
                b = F + Vector((sx * (k - 1) * 0.12, -0.05, 0.25))
                hex_col(bm, putf, b, (sx * (k - 1) * 0.2, -0.2, 1.0), 0.18, 0.05, rock_dc, 0.7)
            # Fuss: Zehen
            B = Vector((sx * 0.3, -0.14, 0.1))
            for k in range(3):
                hex_col(bm, putf, B + Vector(((k - 1) * 0.12, -0.34, 0.0)), ((k - 1) * 0.25, -1.0, 0.15), 0.15, 0.06, rock_dc, 0.75)
            # Auge
            E = TI_HD[0] + Vector((sx * 0.09, -0.2, 0.03))
            put(ell(bm, E, (0.06, 0.03, 0.035), seg=8), (0.004, 0.003, 0.003))
            put(ell(bm, E + Vector((0, -0.012, 0)), (0.045, 0.018, 0.02), rot=(0, 0, sx * 0.25), seg=8), (0.5, 0.1, 0.02), mul3(EMB, 1.0))
        # Krone aus Basaltsaeulen
        hc = TI_HD[0]
        for k in range(10):
            a = 6.2832 * k / 10.0
            b = hc + Vector((math.cos(a) * 0.15, math.sin(a) * 0.14 - 0.02, 0.1))
            hex_col(bm, putf, b, (math.cos(a) * 0.45, math.sin(a) * 0.4, 1.0), 0.3 + 0.16 * ((k * 3) % 4) / 3.0, 0.05, rock_dc, 0.8)
        # Rueckensaeulen
        for k in range(6):
            b = Vector(((k - 2.5) * 0.17, 0.36, 1.95 - 0.05 * abs(k - 2.5)))
            hex_col(bm, putf, b, ((k - 2.5) * 0.1, 0.5, 1.0), 0.36 + 0.1 * (k % 3), 0.07, rock_dc, 0.8)
        # Kiefer mit Zaehnen
        jc, jr = TI_JW
        for k in range(7):
            a = -1.2 + 0.4 * k
            x = math.sin(a) * jr[0] * 0.85
            y = jc.y - math.cos(a) * jr[1] * 0.85
            put(tube(bm, [Vector((x, y, jc.z + 0.04)), Vector((x, y - 0.015, jc.z + 0.04 + 0.07 + 0.02 * (k % 2)))], [0.014, 0.0], 4), (0.3, 0.26, 0.19))
    
    S = dict(**P, col=COL_FN, details=DETAILS)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def phase_paint():
        ob = new_obj("DT_High", OB("DT_High0").data.copy(), LOC)
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        M = []
        for k in range(6):
            arr = [0.0] * n
            me.attributes["m%d" % k].data.foreach_get("value", arr)
            M.append(arr)
        cl = bm.verts.layers.float_color.new("Color")
        gl = bm.verts.layers.float_color.new("Glow")
        bvh = BVHTree.FromBMesh(bm)
        NR = 7
        dirs = []
        for i in range(NR):
            z = math.sqrt((i + 0.5) / NR)
            ph = i * 2.399963
            s = math.sqrt(max(0.0, 1 - z * z))
            dirs.append((s * math.cos(ph), s * math.sin(ph), z))
        fn = S["col"]
        ak = S["ao"]
        EDGE, EK = S["edge"], S["edge_k"]
        for v in bm.verts:
            i = v.index
            p = v.co
            nr = v.normal
            up0 = Vector((0, 0, 1)) if abs(nr.z) < 0.9 else Vector((0, 1, 0))
            t = up0.cross(nr).normalized()
            bn = nr.cross(t)
            o = p + nr * 0.012
            occ = 0
            for dx, dy, dz in dirs:
                if bvh.ray_cast(o, t * dx + bn * dy + nr * dz, 0.42)[0] is not None:
                    occ += 1
            ao = 1.0 - occ / float(NR)
            cav = 0.0
            le = v.link_edges
            if le:
                avg = Vector((0, 0, 0))
                ml = 0.0
                for e in le:
                    avg += e.other_vert(v).co
                    ml += e.calc_length()
                avg /= len(le)
                ml /= len(le)
                cav = clamp((avg - p).dot(nr) / max(ml, 1e-5) * 3.5, -1.0, 1.0)
            m = [M[k][i] for k in range(6)]
            base, glow = fn(p, nr, m, ao, cav, OFFS)
            if EK > 0.0:
                wr = clamp(max(cav, 0.0) * 1.3) * EK * (0.4 + 0.6 * (noise.noise(p * 17.0 + OFFS[1]) * 0.5 + 0.5))
                base = lerp3(base, EDGE, wr)
            aoc = (1.0 - ak) + ak * (ao ** 1.3)
            base = mul3(base, aoc)
            v[cl] = (clamp(base[0]), clamp(base[1]), clamp(base[2]), 1.0)
            v[gl] = (clamp(glow[0]), clamp(glow[1]), clamp(glow[2]), 1.0)
        S["details"](bm, True)
        bm.to_mesh(me)
        bm.free()
        for k in list(me.attributes.keys()):
            if len(k) == 2 and k.startswith("m") and k[1].isdigit():
                me.attributes.remove(me.attributes[k])
        me.color_attributes.active_color = me.color_attributes["Color"]
        smooth_all(me)
        return {"tris_high": tris(ob)}
    
    
    # ---------------------------------------------------------------- Phase 4: low (Spielmodell) + UV
    def phase_low():
        kill(LOW_NAME)
        bo = OB("DT_Body")
        det = bmesh.new()
        S["details"](det, False)
        det_me = bpy.data.meshes.new("DT_det")
        det.to_mesh(det_me)
        det.free()
        det_tris = sum(len(p.vertices) - 2 for p in det_me.polygons)
        bpy.data.meshes.remove(det_me)
        body_tris = tris(bo)
        low = new_obj(LOW_NAME, bo.data.copy(), LOC)
        sel(low)
        md = low.modifiers.new("DT_dec", "DECIMATE")
        md.decimate_type = "COLLAPSE"
        md.ratio = max(0.005, (LOW_TARGET - det_tris) / float(body_tris))
        md.use_collapse_triangulate = True
        md.use_symmetry = bool(S.get("sym", True))
        md.symmetry_axis = "X"
        bpy.ops.object.modifier_apply(modifier=md.name)
        bm = bmesh.new()
        bm.from_mesh(low.data)
        S["details"](bm, False)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
        bm.to_mesh(low.data)
        bm.free()
        low.data.validate()
        smooth_all(low.data)
        sel(low)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.006, area_weight=0.5)
        bpy.ops.uv.pack_islands(rotate=True, margin=0.005)
        bpy.ops.object.mode_set(mode="OBJECT")
        me = low.data
        uvl = me.uv_layers.active
        ua = 0.0
        for p in me.polygons:
            pts = [uvl.data[li].uv for li in p.loop_indices]
            for q in range(1, len(pts) - 1):
                a, b, c = pts[0], pts[q], pts[q + 1]
                ua += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) * 0.5
        zs = [v.co.z for v in me.vertices]
        return {"tris_low": tris(low), "det_tris": det_tris, "uv_area_used": round(ua, 3), "zmin": round(min(zs), 3), "dims": [round(x, 2) for x in low.dimensions]}
    
    
    result = {"paint": phase_paint(), "low": phase_low()}

##### PHASE titan_C.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    P = dict(name="Feuertitan", x=26.0, rough=0.66, ems=2.4, vox=(0.0068, 0.0078, 0.0095, 0.012), edge=(0.24, 0.17, 0.13), edge_k=0.6, ao=0.9, sym=True, k=2.0)
    
    S = dict(**P)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def new_img(name, col, cs):
        old = bpy.data.images.get(name)
        if old is not None:
            bpy.data.images.remove(old)
        im = bpy.data.images.new(name, TEX, TEX, alpha=False)
        im.generated_color = col
        im.colorspace_settings.name = cs
        return im
    
    
    def phase_bake():
        low = OB(LOW_NAME)
        high = OB("DT_High")
        hm = bpy.data.materials.new("MAT_DT_HighBake")
        hm.use_nodes = True
        nt = hm.node_tree
        nt.nodes.clear()
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        em = nt.nodes.new("ShaderNodeEmission")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(vc.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])
        high.data.materials.clear()
        high.data.materials.append(hm)
        lm = bpy.data.materials.new("MAT_DT_LowBake")
        lm.use_nodes = True
        low.data.materials.clear()
        low.data.materials.append(lm)
        lt = lm.node_tree
        tgt = lt.nodes.new("ShaderNodeTexImage")
        tgt.name = "BAKE_T"
        nm = S["name"]
        im_n1 = new_img("DT_N1", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        im_c = new_img("T_" + nm + "_BaseColor", (0.02, 0.02, 0.02, 1.0), "sRGB")
        im_g = new_img("T_" + nm + "_Emissive", (0.0, 0.0, 0.0, 1.0), "sRGB")
        im_n2 = new_img("T_" + nm + "_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        old_engine = SC.render.engine
        SC.render.engine = "CYCLES"
        old_samples = SC.cycles.samples
        SC.cycles.samples = 8
        SC.cycles.device = "CPU"
        bk = SC.render.bake
        old_bk = (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space)
        times = {}
    
        def run(kind, img, selected):
            t = time.time()
            tgt.image = img
            lt.nodes.active = tgt
            bk.use_selected_to_active = selected
            bpy.ops.object.select_all(action="DESELECT")
            if selected:
                high.select_set(True)
            low.select_set(True)
            bpy.context.view_layer.objects.active = low
            bpy.ops.object.bake(type=kind)
            times[img.name] = round(time.time() - t, 1)
    
        try:
            bk.target = "IMAGE_TEXTURES"
            bk.use_clear = True
            bk.margin = 6
            bk.cage_extrusion = 0.08
            bk.max_ray_distance = 0.18
            bk.normal_space = "TANGENT"
            run("NORMAL", im_n1, True)
            run("EMIT", im_c, True)
            vc.layer_name = "Glow"
            run("EMIT", im_g, True)
            for nd in [x for x in lt.nodes if x.type == "BSDF_PRINCIPLED"]:
                lt.nodes.remove(nd)
            pb = lt.nodes.new("ShaderNodeBsdfPrincipled")
            lo = next(nd for nd in lt.nodes if nd.type == "OUTPUT_MATERIAL")
            lt.links.new(pb.outputs["BSDF"], lo.inputs["Surface"])
            nmn = lt.nodes.new("ShaderNodeNormalMap")
            nmn.uv_map = low.data.uv_layers.active.name
            imn = lt.nodes.new("ShaderNodeTexImage")
            imn.image = im_n1
            lt.links.new(imn.outputs["Color"], nmn.inputs["Color"])
            tc = lt.nodes.new("ShaderNodeTexCoord")
            n_fine = lt.nodes.new("ShaderNodeTexNoise")
            n_fine.inputs["Scale"].default_value = 140.0
            n_fine.inputs["Detail"].default_value = 8.0
            n_fine.inputs["Roughness"].default_value = 0.62
            n_mid = lt.nodes.new("ShaderNodeTexNoise")
            n_mid.inputs["Scale"].default_value = 38.0
            n_mid.inputs["Detail"].default_value = 5.0
            for nn in (n_fine, n_mid):
                lt.links.new(tc.outputs["Object"], nn.inputs["Vector"])
            h1 = lt.nodes.new("ShaderNodeMath")
            h1.operation = "MULTIPLY_ADD"
            h1.inputs[1].default_value = 0.6
            lt.links.new(n_fine.outputs["Fac"], h1.inputs[0])
            lt.links.new(n_mid.outputs["Fac"], h1.inputs[2])
            bmp = lt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.9
            bmp.inputs["Distance"].default_value = 0.004
            lt.links.new(h1.outputs["Value"], bmp.inputs["Height"])
            lt.links.new(nmn.outputs["Normal"], bmp.inputs["Normal"])
            lt.links.new(bmp.outputs["Normal"], pb.inputs["Normal"])
            run("NORMAL", im_n2, False)
        finally:
            SC.render.engine = old_engine
            SC.cycles.samples = old_samples
            (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space) = old_bk
        return {"bake_s": times, "engine_back": SC.render.engine}
    
    
    # ---------------------------------------------------------------- Phase 6: final (Material, aufraeumen, Export)
    def phase_final():
        low = OB(LOW_NAME)
        nm = S["name"]
        im_c = bpy.data.images["T_" + nm + "_BaseColor"]
        im_g = bpy.data.images["T_" + nm + "_Emissive"]
        im_n = bpy.data.images["T_" + nm + "_Normal"]
        low.data.materials.clear()
        m = bpy.data.materials.new("MAT_DT_" + nm)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        pb = nt.nodes.new("ShaderNodeBsdfPrincipled")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(pb.outputs["BSDF"], outn.inputs["Surface"])
        pb.inputs["Roughness"].default_value = S["rough"]
        pb.inputs["Metallic"].default_value = 0.0
        for im, k in ((im_c, "c"), (im_g, "g"), (im_n, "n")):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.name = "TEX_" + k
            nd.image = im
        nmn = nt.nodes.new("ShaderNodeNormalMap")
        nmn.uv_map = low.data.uv_layers.active.name
        nt.links.new(nt.nodes["TEX_c"].outputs["Color"], pb.inputs["Base Color"])
        nt.links.new(nt.nodes["TEX_g"].outputs["Color"], pb.inputs["Emission Color"])
        pb.inputs["Emission Strength"].default_value = S["ems"]
        nt.links.new(nt.nodes["TEX_n"].outputs["Color"], nmn.inputs["Color"])
        nt.links.new(nmn.outputs["Normal"], pb.inputs["Normal"])
        low.data.materials.append(m)
        for im in (im_c, im_g, im_n):
            im.pack()
        for k in ("DT_High",):
            kill(k)
        for mn in ("MAT_DT_HighBake", "MAT_DT_LowBake"):
            mm = bpy.data.materials.get(mn)
            if mm is not None:
                bpy.data.materials.remove(mm)
        n1 = bpy.data.images.get("DT_N1")
        if n1 is not None:
            bpy.data.images.remove(n1)
        ks = S.get("k", 1.0)
        if ks != 1.0:
            sel(low)
            low.scale = (ks, ks, ks)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        zmin = min(v.co.z for v in low.data.vertices)
        sel(low)
        low.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
        low.data.update()
        low.location = LOC
        return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}
    
    
    result = {"bake": phase_bake(), "final": phase_final()}

##### PHASE lord_A.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    P = dict(name="Daemonenfuerst", x=33.0, rough=0.5, ems=2.4, vox=(0.0058, 0.0068, 0.0085, 0.0112), edge=(0.34, 0.17, 0.14), edge_k=0.6, ao=0.9, sym=False, k=1.35)
    
    # DAEMONENFUERST: gehoernter Daemon, Fledermausfluegel, Obsidianruestung, Glutriss im Brustpanzer, Skorpionschwanz, Saegeschwert
    LD_PE = (Vector((0.0, 0.02, 0.95)), (0.29, 0.2, 0.18))
    LD_AB = (Vector((0.0, 0.0, 1.22)), (0.25, 0.18, 0.25))
    LD_CH = (Vector((0.0, -0.03, 1.58)), (0.37, 0.24, 0.34))
    LD_HD = (Vector((0.0, -0.14, 2.08)), (0.14, 0.17, 0.14))
    LD_SN = (Vector((0.0, -0.3, 2.04)), (0.09, 0.12, 0.07))
    LD_JW = (Vector((0.0, -0.27, 1.9)), (0.08, 0.11, 0.04))
    LD_SH = (0.47, 0.0, 1.78)
    LD_ARM = ((0.47, 0.0, 1.78), (0.62, -0.08, 1.4), (0.62, -0.3, 1.12))
    LD_LEG = ((0.17, 0.0, 0.95), (0.2, -0.14, 0.55), (0.2, 0.08, 0.2))
    LD_TAIL = ((0.0, 0.15, 0.92), (0.0, 0.95, 0.12), (0.0, 1.1, 0.7))
    LD_HORN = ((0.09, -0.12, 2.18), (0.27, -0.06, 2.36), (0.22, -0.22, 2.62))
    
    
    def ld_pts(sx, L):
        return [Vector((sx * q[0], q[1], q[2])) for q in L]
    
    
    def ld_horn_near(p):
        if p.z < 2.15 or abs(p.x) < 0.05:
            return 0.0
        sx = 1.0 if p.x > 0 else -1.0
        best = 9.0
        a, b, c = [Vector((sx * q[0], q[1], q[2])) for q in LD_HORN]
        for k in range(9):
            t = k / 8.0
            q = a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t
            d = (p - q).length
            if d < best:
                best = d
        return 1.0 if best < 0.075 and p.z > 2.2 else 0.0
    
    def BODY(bm):
        ell(bm, LD_PE[0], LD_PE[1], seg=20)
        ell(bm, LD_AB[0], LD_AB[1], seg=20)
        ell(bm, LD_CH[0], LD_CH[1], seg=24)
        ell(bm, LD_HD[0], LD_HD[1], seg=18)
        ell(bm, LD_SN[0], LD_SN[1], seg=14)
        ell(bm, LD_JW[0], LD_JW[1], seg=12)
        tube(bm, [(0, -0.03, 1.84), (0, -0.09, 1.98)], [0.12, 0.1], 10)
        curve3(bm, LD_TAIL[0], LD_TAIL[1], LD_TAIL[2], [0.1, 0.07, 0.035], n=14, nv=10)
        for sx in (-1, 1):
            S0, E0, W0 = ld_pts(sx, LD_ARM)
            H0, K0, A0 = ld_pts(sx, LD_LEG)
            ell(bm, S0, (0.17, 0.16, 0.15), seg=14)
            seg(bm, S0, E0, [0.12, 0.1], n=6, nv=12)
            ell(bm, E0, (0.1, 0.1, 0.1), seg=10)
            seg(bm, E0, W0, [0.1, 0.075], n=6, nv=12)
            ell(bm, W0 + Vector((0, -0.06, -0.07)), (0.085, 0.1, 0.075), seg=12)
            seg(bm, H0, K0, [0.15, 0.1], n=6, nv=12)
            ell(bm, K0, (0.1, 0.1, 0.1), seg=10)
            seg(bm, K0, A0, [0.1, 0.06], n=6, nv=12)
            ell(bm, (sx * 0.2, -0.08, 0.07), (0.1, 0.18, 0.065), seg=12)
            curve3(bm, (sx * LD_HORN[0][0], LD_HORN[0][1], LD_HORN[0][2]), (sx * LD_HORN[1][0], LD_HORN[1][1], LD_HORN[1][2]), (sx * LD_HORN[2][0], LD_HORN[2][1], LD_HORN[2][2]), [0.05, 0.034, 0.0], n=10, nv=8)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    
    
    def BIG(p, nr):
        if p.z < 0.0:
            return Vector((0.0, 0.0, -p.z))
        d = 0.0
        for sx in (-1, 1):
            r = (p - (LD_HD[0] + Vector((sx * 0.07, -0.13, 0.03)))).length
            if r < 0.05:
                d -= 0.018 * (1.0 - r / 0.05) ** 2
        return d
    
    
    def DISP(p, nr, O):
        dd, pts = noise.voronoi(p * 15.0 + O[1])
        e = 1.0 - sstep(0.0, 0.07, dd[1] - dd[0])
        d = -0.011 * e + 0.005 * sstep(0.08, 0.35, dd[1] - dd[0]) + 0.005 * noise.fractal(p * 5.0 + O[0], 0.5, 2.0, 4)
        dd2, pts2 = noise.voronoi(p * 42.0 + O[2])
        e2 = 1.0 - sstep(0.0, 0.1, dd2[1] - dd2[0])
        d -= 0.0025 * e2
        cr = 1.0 - sstep(0.0, 0.03, abs(noise.noise(p * 9.0 + O[3])))
        d -= 0.007 * cr
        pit = noise.noise(p * 60.0 + O[4])
        d -= 0.0015 * sstep(0.2, 0.6, pit)
        heat = sstep(0.4, 0.72, 0.5 + 0.5 * noise.fractal(p * 3.0 + O[5], 0.5, 2.0, 3))
        grime = clamp(0.5 + 0.5 * noise.fractal(p * 3.5 + O[7], 0.5, 2.0, 3))
        d += 0.001 * noise.noise(p * 120.0 + O[7])
        return d, (cr, e2, e, grime, heat, 0.5 + 0.5 * noise.noise(pts[0] * 1.7 + O[6]))
    
    S = dict(**P, body=BODY, big=BIG, disp=DISP)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def apply_big(ob):
        fn = S["big"]
        if fn is None:
            return
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.normal_update()
        for v in bm.verts:
            dv = fn(v.co, v.normal)
            if isinstance(dv, Vector):
                v.co = v.co + dv
            elif dv != 0.0:
                v.co = v.co + v.normal * dv
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
    
    
    def phase_shape():
        clean_all()
        bm = bmesh.new()
        S["body"](bm)
        me = bpy.data.meshes.new("DT_Block")
        bm.to_mesh(me)
        bm.free()
        area = sum(p.area for p in me.polygons)
        used = None
        for vx in S["vox"][:3]:
            ob = new_obj("DT_High0", me.copy(), LOC)
            sel(ob)
            md = ob.modifiers.new("DT_rm", "REMESH")
            md.mode = "VOXEL"
            md.voxel_size = vx
            md.adaptivity = 0.0
            bpy.ops.object.modifier_apply(modifier=md.name)
            if tris(ob) <= 1000000:
                used = vx
                break
        md = ob.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 14
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(ob.data)
        apply_big(ob)
        hi_tris = tris(ob)
        bo = new_obj("DT_Body", me, LOC)
        sel(bo)
        md = bo.modifiers.new("DT_rm", "REMESH")
        md.mode = "VOXEL"
        md.voxel_size = S["vox"][3]
        md.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=md.name)
        md = bo.modifiers.new("DT_sm", "SMOOTH")
        md.factor = 0.6
        md.iterations = 8
        bpy.ops.object.modifier_apply(modifier=md.name)
        smooth_all(bo.data)
        apply_big(bo)
        zs = [v.co.z for v in bo.data.vertices]
        return {"blockout_area": round(area, 2), "voxel_high": used, "tris_high0": hi_tris, "tris_body": tris(bo), "zmin": round(min(zs), 3), "zmax": round(max(zs), 3), "dims": [round(x, 2) for x in bo.dimensions]}
    
    
    # ---------------------------------------------------------------- Phase 2: detail (Displacement)
    def phase_detail():
        ob = OB("DT_High0")
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        A = [[0.0] * n for _ in range(6)]
        fn = S["disp"]
        for v in bm.verts:
            d, m = fn(v.co.copy(), v.normal.copy(), OFFS)
            v.co = v.co + v.normal * d
            for k in range(6):
                A[k][v.index] = m[k]
        bm.to_mesh(me)
        bm.free()
        for k in range(6):
            at = me.attributes.new("m%d" % k, "FLOAT", "POINT")
            at.data.foreach_set("value", A[k])
        me.update()
        return {"verts": n, "mask_means": [round(sum(a) / n, 3) for a in A]}
    
    
    result = {"shape": phase_shape(), "detail": phase_detail()}

##### PHASE lord_B.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    OFFS = [Vector((12.3, 4.7, 8.1)), Vector((3.1, 9.2, 5.5)), Vector((7.7, 1.9, 13.4)), Vector((21.0, 6.3, 2.2)), Vector((5.5, 17.1, 9.9)),
            Vector((2.4, 3.8, 15.6)), Vector((9.9, 11.1, 1.7)), Vector((14.2, 8.8, 6.1)), Vector((1.3, 5.9, 4.4)), Vector((18.8, 2.7, 10.5)), Vector((6.6, 13.3, 7.2)), Vector((11.4, 0.6, 3.3))]
    
    
    def clean_all():
        for ob in list(COL.objects):
            if not (ob.name.startswith("DT_") or ob.name == LOW_NAME):
                continue
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        for m in list(bpy.data.materials):
            if m.name.startswith(("MAT_DT_" + S["name"], "MAT_DT_HighBake", "MAT_DT_LowBake")):
                bpy.data.materials.remove(m)
        for im in list(bpy.data.images):
            if im.name.startswith(("DT_", "T_" + S["name"])):
                bpy.data.images.remove(im)
    
    
    def ell(bm, c, r, rot=(0, 0, 0), seg=24):
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix.Translation(c) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((r[0], r[1], r[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def tube(bm, pts, radii, nv=8):
        """Gebogene, verjuengte Roehre; Radius 0 = Spitze; geschlossene Enden. Gibt neue Vertices zurueck."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        t0 = (pts[1] - pts[0]).normalized()
        ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
        nrm = ref.cross(t0).normalized()
        rings, allv = [], []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bn = t.cross(nrm)
            r = radii[i]
            if r <= 1e-5:
                rings.append([bm.verts.new(p)])
            else:
                rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * j / nv) + bn * math.sin(2 * math.pi * j / nv)) * r) for j in range(nv)])
            allv += rings[-1]
        fs = []
        for i in range(n - 1):
            a, b = rings[i], rings[i + 1]
            if len(a) == 1 and len(b) == 1:
                continue
            for j in range(nv):
                j2 = (j + 1) % nv
                try:
                    if len(b) == 1:
                        fs.append(bm.faces.new((a[j], a[j2], b[0])))
                    elif len(a) == 1:
                        fs.append(bm.faces.new((a[0], b[j2], b[j])))
                    else:
                        fs.append(bm.faces.new((a[j], a[j2], b[j2], b[j])))
                except ValueError:
                    pass
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                try:
                    fs.append(bm.faces.new(ring))
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(bm, faces=fs)
        return allv
    
    
    def prof(rs, t):
        if len(rs) == 1:
            return rs[0]
        x = t * (len(rs) - 1)
        i = min(int(x), len(rs) - 2)
        f = x - i
        f = f * f * (3 - 2 * f)
        return rs[i] * (1 - f) + rs[i + 1] * f
    
    
    def seg(bm, p1, p2, rs, n=7, nv=12):
        a, b = Vector(p1), Vector(p2)
        return tube(bm, [a + (b - a) * (k / (n - 1.0)) for k in range(n)], [prof(rs, k / (n - 1.0)) for k in range(n)], nv)
    
    
    def curve3(bm, p1, p2, p3, rs, n=8, nv=8):
        a, b, c = Vector(p1), Vector(p2), Vector(p3)
        pts, rr = [], []
        for k in range(n):
            t = k / (n - 1.0)
            pts.append(a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t)
            rr.append(prof(rs, t))
        return tube(bm, pts, rr, nv)
    
    
    def surf(c, r, d):
        """Punkt auf dem Ellipsoid (Mitte c, Radien r) in Richtung d."""
        d = Vector(d).normalized()
        k = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
        return Vector(c) + d / k
    
    
    def bez(pts, t):
        p = [Vector(x) for x in pts]
        while len(p) > 1:
            p = [p[i] * (1.0 - t) + p[i + 1] * t for i in range(len(p) - 1)]
        return p[0]
    
    
    def make_putf(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def putf(vs, fn):
            if cl is None:
                return
            for v in vs:
                c = fn(v.co)
                v[cl] = (c[0], c[1], c[2], 1.0)
                v[gl] = (0.0, 0.0, 0.0, 1.0)
    
        return putf
    
    
    def make_put(bm, colored):
        cl = bm.verts.layers.float_color.get("Color") if colored else None
        gl = bm.verts.layers.float_color.get("Glow") if colored else None
    
        def put(vs, col, glow=(0.0, 0.0, 0.0)):
            if cl is None:
                return
            for v in vs:
                k = 0.8 + 0.4 * (noise.noise(v.co * 9.0) * 0.5 + 0.5)
                v[cl] = (col[0] * k, col[1] * k, col[2] * k, 1.0)
                v[gl] = (glow[0], glow[1], glow[2], 1.0)
    
        return put
    
    def finger(bm, putf, base, d, up, lens, r, curl, fn, cfn):
        """Knochenfinger: Phalangen (lens[:-1]) + Kralle (lens[-1]); Segmente biegen sich um curl rad in Richtung up."""
        d = Vector(d).normalized()
        up = Vector(up).normalized()
        pts = [Vector(base)]
        ang = 0.0
        for ln in lens:
            dv = (d * math.cos(ang) + up * math.sin(ang)).normalized()
            pts.append(pts[-1] + dv * ln)
            ang += curl
        n = len(pts)
        rad = [r * (1.0 - 0.45 * i / (n - 2.0)) for i in range(n - 1)]
        vs = tube(bm, pts[:-1], rad, 6)
        for q in pts[1:-2]:
            vs += ell(bm, q, (r * 1.2, r * 1.2, r * 1.2), seg=6)
        putf(vs, fn)
        putf(tube(bm, pts[-2:], [rad[-1] * 0.95, 0.0], 5), cfn)
    
    
    def ellb(bm, c, ax, rp, ra, seg=14):
        """Ellipsoid mit Achse ax (Laenge ra) und Querradius rp; Querachsen aus ax abgeleitet."""
        ax = Vector(ax).normalized()
        ref = Vector((1, 0, 0)) if abs(ax.x) < 0.9 else Vector((0, 1, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        g = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=1.0)
        m = Matrix(((u.x, w.x, ax.x, c[0]), (u.y, w.y, ax.y, c[1]), (u.z, w.z, ax.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((rp[0], rp[1], ra, 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=g["verts"])
        return g["verts"]
    
    
    def boxb(bm, c, sz, xa, za, bev=0.02):
        """Abgefaster Quader in Basis (xa, za): sz = (x, y, z)-Ausdehnung."""
        xa = Vector(xa).normalized()
        za = Vector(za)
        za = (za - xa * za.dot(xa)).normalized()
        ya = za.cross(xa)
        g = bmesh.ops.create_cube(bm, size=1.0)
        vs = g["verts"]
        fs0 = list({f for v in vs for f in v.link_faces})
        m = Matrix(((xa.x, ya.x, za.x, c[0]), (xa.y, ya.y, za.y, c[1]), (xa.z, ya.z, za.z, c[2]), (0, 0, 0, 1))) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        bmesh.ops.transform(bm, matrix=m, verts=vs)
        es = list({e for v in vs for e in v.link_edges})
        r = bmesh.ops.bevel(bm, geom=es, offset=min(bev, min(sz) * 0.4), offset_type="OFFSET", segments=1, affect="EDGES")
        return list({v for f in fs0 + r["faces"] if f.is_valid for v in f.verts})
    
    
    def spike(bm, put, p, d, ln, r, col, glow=(0.0, 0.0, 0.0), nv=5, bend=None):
        d = Vector(d).normalized()
        p = Vector(p)
        b = Vector(bend) if bend is not None else Vector((0, 0, 0))
        put(tube(bm, [p, p + d * ln * 0.5 + b * ln * 0.25, p + d * ln + b * ln], [r, r * 0.7, 0.0], nv), col, glow)
    
    
    def etop(el, x, y):
        """Oberkante z der Ellipsoid-Liste el [(c, r)] bei (x, y) plus Normale (Naeherung)."""
        best = None
        for c, r in el:
            q = 1.0 - ((x - c[0]) / r[0]) ** 2 - ((y - c[1]) / r[1]) ** 2
            if q > 0.0:
                z = c[2] + r[2] * math.sqrt(q)
                if best is None or z > best[0]:
                    best = (z, c, r)
        if best is None:
            return None
        z, c, r = best
        n = Vector(((x - c[0]) / r[0] ** 2, (y - c[1]) / r[1] ** 2, (z - c[2]) / r[2] ** 2)).normalized()
        return Vector((x, y, z)), n
    
    
    def plate(bm, putf, el, x, y, w, ln, th, fn, bev=0.02, sink=0.012, yaw=0.0):
        """Basaltplatte aufgelegt auf die Oberflaeche der Ellipsoid-Liste el bei (x, y)."""
        r = etop(el, x, y)
        if r is None:
            return
        p, n = r
        xa = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        xa = (xa - n * xa.dot(n)).normalized()
        putf(boxb(bm, p - n * sink + n * th * 0.5, (w, ln, th), xa, n, bev), fn)
    
    
    def obs_dc(co):
        c = lerp3((0.008, 0.008, 0.014), (0.07, 0.07, 0.1), max(0.0, _fr(co, 8.0, (5, 3, 9))) ** 1.5)
        return lerp3(c, (0.1, 0.03, 0.03), sstep(0.7, 0.85, _fr(co, 4.0, (2, 6, 1))) * 0.35)
    
    
    def hex_col(bm, putf, base, d, ln, r, fn, top=0.85, nv=6, bend=(0.0, 0.0, 0.0)):
        """Basaltsaeule: sechskantiges Prisma mit leicht verjuengtem, gekapptem Ende."""
        d = Vector(d).normalized()
        b = Vector(bend)
        base = Vector(base)
        putf(tube(bm, [base, base + d * ln * 0.5 + b * ln * 0.25, base + d * ln + b * ln, base + d * (ln + 0.001) + b * ln], [r, r * 0.95, r * top, 0.0], nv), fn)
    
    
    def teeth_arc(bm, put, cx, cy, rx, ry, z0, ex, n, ln, rnd, up, base_fn=None, col=None, a0=-0.95, a1=0.95, rim=0.9):
        """Zahnreihe auf einem Halbellipsen-Rand (Mitte cx,cy; Front bei -y)."""
        for k in range(n):
            a = a0 + (a1 - a0) * k / (n - 1.0)
            x = cx + rx * rim * math.sin(a)
            y = cy - ry * rim * math.cos(a)
            z = z0(x, y) if callable(z0) else z0
            l_ = ln * (0.75 + 0.5 * rnd.random()) * (1.0 + 0.5 * (abs(a) < 0.12))
            put(tube(bm, [Vector((x, y, z)), Vector((x, y - 0.1 * l_, z + (l_ if up else -l_)))], [ex, 0.0], 4), col if col is not None else TOOTH)
    
    
    
    def limb_plates(bm, putf, a, b, rs, n, fn, th=0.035, wk=1.5, up=(0, 0, 1)):
        """Platten auf der Oberseite eines seg() von a nach b."""
        a, b = Vector(a), Vector(b)
        ax = (b - a).normalized()
        u = Vector(up)
        u = (u - ax * u.dot(ax)).normalized()
        xa = ax.cross(u).normalized()
        for k in range(n):
            t = (k + 0.5) / n
            r = prof(rs, t)
            putf(boxb(bm, a + (b - a) * t + u * (r + 0.004), (r * wk, (b - a).length / n * 0.85, th), xa, u, 0.015), fn)
    
    
    def splate(bm, putf, c, r, d, w, ln, th, fn, bev=0.02, tilt=0.0):
        """Platte auf der Ellipsoid-Oberflaeche (Mitte c, Radien r) in Richtung d, waagerecht ausgerichtet."""
        p = surf(c, r, d)
        n = Vector(((p[0] - c[0]) / r[0] ** 2, (p[1] - c[1]) / r[1] ** 2, (p[2] - c[2]) / r[2] ** 2)).normalized()
        xa = n.cross(Vector((0, 0, 1)))
        if xa.length < 0.2:
            xa = Vector((1, 0, 0))
        xa = (xa.normalized() * math.cos(tilt) + n.cross(xa.normalized()) * math.sin(tilt)).normalized()
        putf(boxb(bm, p - n * 0.012 + n * th * 0.5, (w, ln, th), xa, n, bev), fn)
    
    def wing(bm, putf, sx, R0, E, W, F, bone_r, fn, mfn, sag=0.1):
        """Fledermausflügel: Arm R0-E-W, Fingerknochen W->F[i], Membran zwischen den Fingern (zerfranst)."""
        putf(seg(bm, R0, E, [bone_r * 1.3, bone_r, bone_r * 0.9], n=6, nv=7), fn)
        putf(seg(bm, E, W, [bone_r * 0.9, bone_r * 0.7, bone_r * 0.7], n=6, nv=7), fn)
        for f in F:
            mid = (W + f) * 0.5 + Vector((0, 0.05, 0.1))
            putf(curve3(bm, W, mid, f, [bone_r * 0.65, bone_r * 0.45, 0.0], n=8, nv=5), fn)
        for i in range(len(F) - 1):
            A, B = F[i], F[i + 1]
            grid = []
            for j in range(7):
                row = []
                for ii in range(6):
                    u = ii / 5.0
                    t = (0.12 + 0.88 * j / 6.0) * (1.0 - 0.2 * math.sin(math.pi * u))
                    P = W + ((A - W) * (1.0 - u) + (B - W) * u) * t
                    P.y += sag * math.sin(math.pi * u) * t
                    row.append(P)
                grid.append(row)
            for off, rev in ((0.007, sx > 0), (-0.007, sx < 0)):
                vs = [[bm.verts.new(P + Vector((0, off, 0))) for P in row] for row in grid]
                for j in range(6):
                    for ii in range(5):
                        if j >= 4 and noise.noise(Vector((ii * 0.9 + i * 2.0, j * 0.8, sx * 3.0 + 1.7))) > 0.35:
                            continue
                        q = (vs[j][ii], vs[j][ii + 1], vs[j + 1][ii + 1], vs[j + 1][ii])
                        try:
                            bm.faces.new(q[::-1] if rev else q)
                        except ValueError:
                            pass
                bmesh.ops.delete(bm, geom=[v for row in vs for v in row if not v.link_faces], context="VERTS")
                putf([v for row in vs for v in row if v.is_valid], mfn)
    
    
    
    
    EMB, EMB2 = (1.0, 0.22, 0.04), (1.0, 0.45, 0.08)
    TOOTH = (0.3, 0.26, 0.19)
    
    
    def _fr(co, sc, off, o=3):
        return 0.5 + 0.5 * noise.fractal(co * sc + Vector(off), 0.5, 2.0, o)
    
    
    def rock_dc(co):
        c = lerp3((0.03, 0.03, 0.034), (0.17, 0.16, 0.155), _fr(co, 6.0, (2, 7, 3)))
        c = lerp3(c, (0.11, 0.05, 0.035), sstep(0.6, 0.8, _fr(co, 3.0, (5, 1, 8))) * 0.5)
        return lerp3(c, (0.012, 0.012, 0.013), sstep(0.55, 0.75, _fr(co, 10.0, (1, 4, 2))) * 0.6)
    
    
    def char_dc(co):
        c = lerp3((0.012, 0.01, 0.01), (0.08, 0.055, 0.048), _fr(co, 7.0, (3, 1, 6)))
        return lerp3(c, (0.12, 0.04, 0.025), sstep(0.62, 0.82, _fr(co, 3.0, (8, 2, 4))) * 0.5)
    
    
    def horn_dc(co):
        return lerp3((0.014, 0.012, 0.012), (0.17, 0.125, 0.09), max(0.0, _fr(co, 9.0, (4, 4, 1), 2)) ** 1.6)
    
    
    def tooth_dc(co):
        return lerp3((0.12, 0.1, 0.07), (0.34, 0.29, 0.2), _fr(co, 14.0, (6, 2, 5), 2))
    
    
    def ember_g(co):
        return mul3(EMB, 0.75 + 0.25 * noise.noise(co * 14.0))
    
    
    P = dict(name="Daemonenfuerst", x=33.0, rough=0.5, ems=2.4, vox=(0.0058, 0.0068, 0.0085, 0.0112), edge=(0.34, 0.17, 0.14), edge_k=0.6, ao=0.9, sym=False, k=1.35)
    
    # DAEMONENFUERST: gehoernter Daemon, Fledermausfluegel, Obsidianruestung, Glutriss im Brustpanzer, Skorpionschwanz, Saegeschwert
    LD_PE = (Vector((0.0, 0.02, 0.95)), (0.29, 0.2, 0.18))
    LD_AB = (Vector((0.0, 0.0, 1.22)), (0.25, 0.18, 0.25))
    LD_CH = (Vector((0.0, -0.03, 1.58)), (0.37, 0.24, 0.34))
    LD_HD = (Vector((0.0, -0.14, 2.08)), (0.14, 0.17, 0.14))
    LD_SN = (Vector((0.0, -0.3, 2.04)), (0.09, 0.12, 0.07))
    LD_JW = (Vector((0.0, -0.27, 1.9)), (0.08, 0.11, 0.04))
    LD_SH = (0.47, 0.0, 1.78)
    LD_ARM = ((0.47, 0.0, 1.78), (0.62, -0.08, 1.4), (0.62, -0.3, 1.12))
    LD_LEG = ((0.17, 0.0, 0.95), (0.2, -0.14, 0.55), (0.2, 0.08, 0.2))
    LD_TAIL = ((0.0, 0.15, 0.92), (0.0, 0.95, 0.12), (0.0, 1.1, 0.7))
    LD_HORN = ((0.09, -0.12, 2.18), (0.27, -0.06, 2.36), (0.22, -0.22, 2.62))
    
    
    def ld_pts(sx, L):
        return [Vector((sx * q[0], q[1], q[2])) for q in L]
    
    
    def ld_horn_near(p):
        if p.z < 2.15 or abs(p.x) < 0.05:
            return 0.0
        sx = 1.0 if p.x > 0 else -1.0
        best = 9.0
        a, b, c = [Vector((sx * q[0], q[1], q[2])) for q in LD_HORN]
        for k in range(9):
            t = k / 8.0
            q = a * (1 - t) ** 2 + b * 2 * t * (1 - t) + c * t * t
            d = (p - q).length
            if d < best:
                best = d
        return 1.0 if best < 0.075 and p.z > 2.2 else 0.0
    
    OBS = (0.02, 0.02, 0.035)
    
    
    def wmem_dc(co):
        t = _fr(co, 14.0, (3, 8, 1), 3)
        return lerp3((0.04, 0.008, 0.012), (0.3, 0.06, 0.05), max(0.0, t) ** 1.3)
    
    
    def COL_FN(p, nr, m, ao, cav, O):
        t = m[5]
        base = lerp3((0.05, 0.012, 0.016), (0.24, 0.06, 0.05), t * (0.55 + 0.45 * (0.5 + 0.5 * noise.fractal(p * 6.0 + O[6], 0.5, 2.0, 3))))
        base = mul3(base, 1.0 - 0.5 * m[3])
        base = lerp3(base, (0.014, 0.004, 0.006), m[2] * 0.8)
        base = lerp3(base, (0.01, 0.003, 0.004), clamp(m[0] * 1.3) * 0.8)
        base = mul3(base, 1.0 - 0.5 * clamp(-cav))
        g = sstep(0.6, 1.0, m[0]) * 0.5 * m[4]
        if ld_horn_near(p) > 0.5:
            base = horn_dc(p)
            g = 0.0
        return base, mul3(EMB, clamp(g))
    
    
    def DETAILS(bm, colored):
        put = make_put(bm, colored)
        putf = make_putf(bm, colored)
        rnd = random.Random(77)
        HC = horn_dc
        CH, AB, SHc, HD = LD_CH, LD_AB, Vector(LD_SH), LD_HD
        # Brustpanzer: zwei Haelften mit Glutriss
        cc = surf(CH[0], CH[1], (0.0, -1.0, 0.1))
        zig = [(0.0, 0.17), (0.03, 0.09), (-0.03, 0.0), (0.03, -0.09), (0.0, -0.17)]
        for k in range(4):
            a, b = zig[k], zig[k + 1]
            mid = cc + Vector(((a[0] + b[0]) / 2.0, -0.012, (a[1] + b[1]) / 2.0 + 0.03))
            ang = math.atan2(b[0] - a[0], a[1] - b[1])
            put(boxb(bm, mid, (0.016, 0.02, 0.1), Vector((math.cos(ang), 0, math.sin(ang))), Vector((0, -1, 0)), 0.004), (0.4, 0.07, 0.02), mul3(EMB, 1.0))
        for sx in (-1, 1):
            splate(bm, putf, CH[0], CH[1], (sx * 0.32, -1.0, 0.12), 0.2, 0.42, 0.06, obs_dc, tilt=sx * 0.12)
            splate(bm, putf, CH[0], CH[1], (sx * 1.0, -0.6, 0.55), 0.2, 0.2, 0.05, obs_dc)
            splate(bm, putf, CH[0], CH[1], (sx * 1.0, -0.3, -0.35), 0.2, 0.2, 0.05, obs_dc)
        for k in range(3):
            splate(bm, putf, AB[0], AB[1], (0.0, -1.0, 0.7 - 0.7 * k), 0.3, 0.1, 0.045, obs_dc)
        splate(bm, putf, LD_PE[0], LD_PE[1], (0.0, -1.0, -0.2), 0.26, 0.2, 0.05, obs_dc)
        for sx in (-1, 1):
            S0, E0, W0 = ld_pts(sx, LD_ARM)
            H0, K0, A0 = ld_pts(sx, LD_LEG)
            # Schulterpanzer mit Dornen
            sh = Vector((sx * LD_SH[0], LD_SH[1], LD_SH[2]))
            splate(bm, putf, sh, (0.17, 0.16, 0.15), (sx * 0.7, 0.0, 1.0), 0.3, 0.26, 0.07, obs_dc, tilt=sx * 0.35)
            splate(bm, putf, sh, (0.17, 0.16, 0.15), (sx * 1.0, 0.0, 0.2), 0.24, 0.22, 0.06, obs_dc, tilt=sx * 0.2)
            for k in range(3):
                spike(bm, put, sh + Vector((sx * (0.1 + 0.05 * k), -0.04 + 0.05 * k, 0.12 - 0.02 * k)), (sx * (0.5 + 0.2 * k), 0.1 * k, 1.0), 0.2 - 0.03 * k, 0.03, OBS)
            limb_plates(bm, putf, S0, E0, [0.12, 0.1], 2, obs_dc, 0.04, 1.4)
            limb_plates(bm, putf, E0, W0, [0.1, 0.075], 2, obs_dc, 0.04, 1.45)
            spike(bm, put, E0 + Vector((sx * 0.08, 0.06, 0.0)), (sx * 1.0, 0.7, 0.1), 0.17, 0.03, OBS)
            limb_plates(bm, putf, H0, K0, [0.15, 0.1], 2, obs_dc, 0.04, 1.4, up=(0, -0.6, 1))
            limb_plates(bm, putf, K0, A0, [0.1, 0.06], 2, obs_dc, 0.035, 1.5, up=(0, -0.6, 1))
            spike(bm, put, K0 + Vector((0, -0.09, 0.0)), (0.0, -1.0, 0.35), 0.13, 0.03, OBS)
            # Zehen mit Krallen
            for k in range(3):
                spike(bm, put, Vector((sx * 0.2 + (k - 1) * 0.055, -0.2, 0.05)), ((k - 1) * 0.35, -1.0, -0.05), 0.13, 0.026, (0.3, 0.26, 0.19))
            spike(bm, put, Vector((sx * 0.2, 0.08, 0.1)), (0.0, 1.0, 0.1), 0.1, 0.025, (0.3, 0.26, 0.19))
            # Auge
            E = HD[0] + Vector((sx * 0.065, -0.135, 0.03))
            put(ell(bm, E, (0.034, 0.02, 0.02), seg=8), (0.004, 0.003, 0.003))
            put(ell(bm, E + Vector((0, -0.008, 0)), (0.027, 0.012, 0.011), rot=(0, 0, sx * 0.4), seg=8), (0.5, 0.1, 0.02), mul3(EMB, 1.0))
            # Brauenwulst, Wangendorn, Ohrflosse
            splate(bm, putf, HD[0], HD[1], (sx * 0.5, -1.0, 0.6), 0.1, 0.06, 0.04, obs_dc, tilt=sx * 0.3)
            spike(bm, put, HD[0] + Vector((sx * 0.12, -0.04, -0.05)), (sx * 1.0, 0.3, -0.2), 0.11, 0.022, (0.3, 0.26, 0.19))
            put(tube(bm, [HD[0] + Vector((sx * 0.13, 0.03, 0.02)), HD[0] + Vector((sx * 0.22, 0.1, 0.11)), HD[0] + Vector((sx * 0.27, 0.16, 0.2))], [0.03, 0.02, 0.0], 4), (0.12, 0.025, 0.03))
        # Maul: Glut und Zaehne
        jc, jr = LD_JW
        put(ell(bm, Vector((0.0, -0.3, 1.96)), (0.065, 0.085, 0.012), seg=8), (0.35, 0.05, 0.02), mul3(EMB, 1.0))
        teeth_arc(bm, put, 0.0, -0.27, 0.075, 0.1, 1.98, 0.008, 7, 0.04, rnd, False, col=(0.3, 0.26, 0.19))
        teeth_arc(bm, put, 0.0, -0.27, 0.075, 0.1, 1.935, 0.008, 7, 0.045, rnd, True, col=(0.3, 0.26, 0.19))
        # Brauen-Hoerner und Kinndorn
        for sx in (-1, 1):
            put(tube(bm, [HD[0] + Vector((sx * 0.07, -0.1, 0.12)), HD[0] + Vector((sx * 0.14, -0.15, 0.2)), HD[0] + Vector((sx * 0.16, -0.2, 0.29))], [0.022, 0.016, 0.0], 5), (0.3, 0.26, 0.19))
        spike(bm, put, Vector((0.0, -0.36, 1.87)), (0.0, -0.5, -1.0), 0.09, 0.02, (0.3, 0.26, 0.19))
        # Linke Hand: Krallen
        S0, E0, W0 = ld_pts(-1, LD_ARM)
        hb = W0 + Vector((0, -0.1, -0.09))
        for k in range(4):
            finger(bm, putf, hb + Vector(((k - 1.5) * 0.04, 0.0, 0.0)), (0.0, -1.0, -0.2), (0, 0, -1), [0.06, 0.05, 0.075], 0.018, 0.4, HC, HC)
        # Rechte Hand mit Schwert
        R0, RE, RW = ld_pts(1, LD_ARM)
        gx, gy = RW.x, RW.y - 0.06
        put(tube(bm, [Vector((gx, gy, RW.z - 0.2)), Vector((gx, gy, RW.z + 0.1))], [0.022, 0.022], 6), (0.03, 0.02, 0.02))
        put(ell(bm, Vector((gx, gy, RW.z - 0.22)), (0.035, 0.035, 0.035), seg=8), (0.03, 0.02, 0.02))
        putf(boxb(bm, Vector((gx, gy, RW.z + 0.12)), (0.24, 0.05, 0.04), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.008), obs_dc)
        putf(boxb(bm, Vector((gx, gy, RW.z + 0.55)), (0.085, 0.024, 0.8), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.004), obs_dc)
        put(tube(bm, [Vector((gx, gy, RW.z + 0.95)), Vector((gx, gy, RW.z + 1.1))], [0.042, 0.0], 4), (0.03, 0.03, 0.05))
        put(boxb(bm, Vector((gx, gy - 0.014, RW.z + 0.52)), (0.014, 0.012, 0.66), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.003), (0.4, 0.07, 0.02), mul3(EMB, 0.9))
        for k in range(7):
            z = RW.z + 0.27 + k * 0.1
            for sd in (-1, 1):
                spike(bm, put, Vector((gx + sd * 0.04, gy, z)), (sd * 1.0, 0.0, 0.5), 0.045, 0.014, OBS, nv=4)
        # Schwanz: Stachel und Kamm
        for k in range(6):
            t = 0.15 + k * 0.13
            q = bez(LD_TAIL, t)
            spike(bm, put, q + Vector((0, 0, 0.04)), (0.0, 0.25, 1.0), 0.1 - 0.008 * k, 0.025, OBS)
        tp = Vector(LD_TAIL[2])
        put(tube(bm, [tp - Vector((0, 0.0, 0.03)), tp + Vector((0.0, -0.04, 0.12)), tp + Vector((0.0, -0.12, 0.28))], [0.05, 0.04, 0.0], 6), (0.3, 0.26, 0.19))
        put(ell(bm, tp + Vector((0.0, 0.0, 0.0)), (0.05, 0.05, 0.05), seg=8), (0.08, 0.02, 0.02))
        # Rueckendornen
        for k in range(4):
            spike(bm, put, Vector((0.0, 0.2 - 0.0 * k, 1.05 + 0.2 * k)), (0.0, 1.0, 0.5), 0.1 + 0.01 * k, 0.025, OBS)
        # Fluegel
        for sx in (-1, 1):
            R = Vector((sx * 0.1, 0.17, 1.72))
            E = Vector((sx * 0.55, 0.3, 2.25))
            W = Vector((sx * 0.98, 0.3, 2.5))
            F = [Vector((sx * 1.5, 0.44, 2.35)), Vector((sx * 1.4, 0.46, 1.8)), Vector((sx * 1.05, 0.42, 1.38)), Vector((sx * 0.6, 0.32, 1.2))]
            wing(bm, putf, sx, R, E, W, F, 0.028, obs_dc, wmem_dc, sag=0.08)
            spike(bm, put, W + Vector((0, 0.0, 0.0)), (sx * 0.4, -0.2, 1.0), 0.14, 0.022, (0.3, 0.26, 0.19))
    
    S = dict(**P, col=COL_FN, details=DETAILS)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def phase_paint():
        ob = new_obj("DT_High", OB("DT_High0").data.copy(), LOC)
        me = ob.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        n = len(bm.verts)
        M = []
        for k in range(6):
            arr = [0.0] * n
            me.attributes["m%d" % k].data.foreach_get("value", arr)
            M.append(arr)
        cl = bm.verts.layers.float_color.new("Color")
        gl = bm.verts.layers.float_color.new("Glow")
        bvh = BVHTree.FromBMesh(bm)
        NR = 7
        dirs = []
        for i in range(NR):
            z = math.sqrt((i + 0.5) / NR)
            ph = i * 2.399963
            s = math.sqrt(max(0.0, 1 - z * z))
            dirs.append((s * math.cos(ph), s * math.sin(ph), z))
        fn = S["col"]
        ak = S["ao"]
        EDGE, EK = S["edge"], S["edge_k"]
        for v in bm.verts:
            i = v.index
            p = v.co
            nr = v.normal
            up0 = Vector((0, 0, 1)) if abs(nr.z) < 0.9 else Vector((0, 1, 0))
            t = up0.cross(nr).normalized()
            bn = nr.cross(t)
            o = p + nr * 0.012
            occ = 0
            for dx, dy, dz in dirs:
                if bvh.ray_cast(o, t * dx + bn * dy + nr * dz, 0.42)[0] is not None:
                    occ += 1
            ao = 1.0 - occ / float(NR)
            cav = 0.0
            le = v.link_edges
            if le:
                avg = Vector((0, 0, 0))
                ml = 0.0
                for e in le:
                    avg += e.other_vert(v).co
                    ml += e.calc_length()
                avg /= len(le)
                ml /= len(le)
                cav = clamp((avg - p).dot(nr) / max(ml, 1e-5) * 3.5, -1.0, 1.0)
            m = [M[k][i] for k in range(6)]
            base, glow = fn(p, nr, m, ao, cav, OFFS)
            if EK > 0.0:
                wr = clamp(max(cav, 0.0) * 1.3) * EK * (0.4 + 0.6 * (noise.noise(p * 17.0 + OFFS[1]) * 0.5 + 0.5))
                base = lerp3(base, EDGE, wr)
            aoc = (1.0 - ak) + ak * (ao ** 1.3)
            base = mul3(base, aoc)
            v[cl] = (clamp(base[0]), clamp(base[1]), clamp(base[2]), 1.0)
            v[gl] = (clamp(glow[0]), clamp(glow[1]), clamp(glow[2]), 1.0)
        S["details"](bm, True)
        bm.to_mesh(me)
        bm.free()
        for k in list(me.attributes.keys()):
            if len(k) == 2 and k.startswith("m") and k[1].isdigit():
                me.attributes.remove(me.attributes[k])
        me.color_attributes.active_color = me.color_attributes["Color"]
        smooth_all(me)
        return {"tris_high": tris(ob)}
    
    
    # ---------------------------------------------------------------- Phase 4: low (Spielmodell) + UV
    def phase_low():
        kill(LOW_NAME)
        bo = OB("DT_Body")
        det = bmesh.new()
        S["details"](det, False)
        det_me = bpy.data.meshes.new("DT_det")
        det.to_mesh(det_me)
        det.free()
        det_tris = sum(len(p.vertices) - 2 for p in det_me.polygons)
        bpy.data.meshes.remove(det_me)
        body_tris = tris(bo)
        low = new_obj(LOW_NAME, bo.data.copy(), LOC)
        sel(low)
        md = low.modifiers.new("DT_dec", "DECIMATE")
        md.decimate_type = "COLLAPSE"
        md.ratio = max(0.005, (LOW_TARGET - det_tris) / float(body_tris))
        md.use_collapse_triangulate = True
        md.use_symmetry = bool(S.get("sym", True))
        md.symmetry_axis = "X"
        bpy.ops.object.modifier_apply(modifier=md.name)
        bm = bmesh.new()
        bm.from_mesh(low.data)
        S["details"](bm, False)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
        bm.to_mesh(low.data)
        bm.free()
        low.data.validate()
        smooth_all(low.data)
        sel(low)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.006, area_weight=0.5)
        bpy.ops.uv.pack_islands(rotate=True, margin=0.005)
        bpy.ops.object.mode_set(mode="OBJECT")
        me = low.data
        uvl = me.uv_layers.active
        ua = 0.0
        for p in me.polygons:
            pts = [uvl.data[li].uv for li in p.loop_indices]
            for q in range(1, len(pts) - 1):
                a, b, c = pts[0], pts[q], pts[q + 1]
                ua += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) * 0.5
        zs = [v.co.z for v in me.vertices]
        return {"tris_low": tris(low), "det_tris": det_tris, "uv_area_used": round(ua, 3), "zmin": round(min(zs), 3), "dims": [round(x, 2) for x in low.dimensions]}
    
    
    result = {"paint": phase_paint(), "low": phase_low()}

##### PHASE lord_C.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    import bmesh
    import math
    import random
    import time
    from mathutils import Vector, Matrix, Euler, noise
    from mathutils.bvhtree import BVHTree
    
    TEX = 1024
    LOW_TARGET = 12000
    SC = bpy.context.scene
    T0 = time.time()
    bpy.ops.wm.save_mainfile()
    _a = bpy.context.active_object
    if _a is not None and _a.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    
    # ---------------------------------------------------------------- helpers
    def get_col():
        c = bpy.data.collections.get("COL_DetailTest")
        if c is None:
            c = bpy.data.collections.new("COL_DetailTest")
            bpy.data.collections["COL_PumpSmash"].children.link(c)
        return c
    
    
    COL = get_col()
    
    
    def OB(name):
        return bpy.data.objects[name]
    
    
    def sel(ob):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
    
    
    def tris(ob):
        return sum(len(p.vertices) - 2 for p in ob.data.polygons)
    
    
    def new_obj(name, me, loc=(0.0, -24.0, 0.0)):
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        me.name = name
        ob = bpy.data.objects.new(name, me)
        COL.objects.link(ob)
        ob.location = loc
        return ob
    
    
    def kill(name):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    
    
    def sstep(a, b, x):
        t = max(0.0, min(1.0, (x - a) / (b - a)))
        return t * t * (3.0 - 2.0 * t)
    
    
    def clamp(v, a=0.0, b=1.0):
        return max(a, min(b, v))
    
    
    def lerp3(a, b, t):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
    
    
    def mul3(a, k):
        return (a[0] * k, a[1] * k, a[2] * k)
    
    
    def smooth_all(me):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    
    
    P = dict(name="Daemonenfuerst", x=33.0, rough=0.5, ems=2.4, vox=(0.0058, 0.0068, 0.0085, 0.0112), edge=(0.34, 0.17, 0.14), edge_k=0.6, ao=0.9, sym=False, k=1.35)
    
    S = dict(**P)
    LOW_NAME = "SM_Monster_" + S["name"] + "_Detail"
    LOC = (S["x"], -24.0, 0.0)
    
    def new_img(name, col, cs):
        old = bpy.data.images.get(name)
        if old is not None:
            bpy.data.images.remove(old)
        im = bpy.data.images.new(name, TEX, TEX, alpha=False)
        im.generated_color = col
        im.colorspace_settings.name = cs
        return im
    
    
    def phase_bake():
        low = OB(LOW_NAME)
        high = OB("DT_High")
        hm = bpy.data.materials.new("MAT_DT_HighBake")
        hm.use_nodes = True
        nt = hm.node_tree
        nt.nodes.clear()
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        em = nt.nodes.new("ShaderNodeEmission")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(vc.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])
        high.data.materials.clear()
        high.data.materials.append(hm)
        lm = bpy.data.materials.new("MAT_DT_LowBake")
        lm.use_nodes = True
        low.data.materials.clear()
        low.data.materials.append(lm)
        lt = lm.node_tree
        tgt = lt.nodes.new("ShaderNodeTexImage")
        tgt.name = "BAKE_T"
        nm = S["name"]
        im_n1 = new_img("DT_N1", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        im_c = new_img("T_" + nm + "_BaseColor", (0.02, 0.02, 0.02, 1.0), "sRGB")
        im_g = new_img("T_" + nm + "_Emissive", (0.0, 0.0, 0.0, 1.0), "sRGB")
        im_n2 = new_img("T_" + nm + "_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
        old_engine = SC.render.engine
        SC.render.engine = "CYCLES"
        old_samples = SC.cycles.samples
        SC.cycles.samples = 8
        SC.cycles.device = "CPU"
        bk = SC.render.bake
        old_bk = (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space)
        times = {}
    
        def run(kind, img, selected):
            t = time.time()
            tgt.image = img
            lt.nodes.active = tgt
            bk.use_selected_to_active = selected
            bpy.ops.object.select_all(action="DESELECT")
            if selected:
                high.select_set(True)
            low.select_set(True)
            bpy.context.view_layer.objects.active = low
            bpy.ops.object.bake(type=kind)
            times[img.name] = round(time.time() - t, 1)
    
        try:
            bk.target = "IMAGE_TEXTURES"
            bk.use_clear = True
            bk.margin = 6
            bk.cage_extrusion = 0.08
            bk.max_ray_distance = 0.18
            bk.normal_space = "TANGENT"
            run("NORMAL", im_n1, True)
            run("EMIT", im_c, True)
            vc.layer_name = "Glow"
            run("EMIT", im_g, True)
            for nd in [x for x in lt.nodes if x.type == "BSDF_PRINCIPLED"]:
                lt.nodes.remove(nd)
            pb = lt.nodes.new("ShaderNodeBsdfPrincipled")
            lo = next(nd for nd in lt.nodes if nd.type == "OUTPUT_MATERIAL")
            lt.links.new(pb.outputs["BSDF"], lo.inputs["Surface"])
            nmn = lt.nodes.new("ShaderNodeNormalMap")
            nmn.uv_map = low.data.uv_layers.active.name
            imn = lt.nodes.new("ShaderNodeTexImage")
            imn.image = im_n1
            lt.links.new(imn.outputs["Color"], nmn.inputs["Color"])
            tc = lt.nodes.new("ShaderNodeTexCoord")
            n_fine = lt.nodes.new("ShaderNodeTexNoise")
            n_fine.inputs["Scale"].default_value = 140.0
            n_fine.inputs["Detail"].default_value = 8.0
            n_fine.inputs["Roughness"].default_value = 0.62
            n_mid = lt.nodes.new("ShaderNodeTexNoise")
            n_mid.inputs["Scale"].default_value = 38.0
            n_mid.inputs["Detail"].default_value = 5.0
            for nn in (n_fine, n_mid):
                lt.links.new(tc.outputs["Object"], nn.inputs["Vector"])
            h1 = lt.nodes.new("ShaderNodeMath")
            h1.operation = "MULTIPLY_ADD"
            h1.inputs[1].default_value = 0.6
            lt.links.new(n_fine.outputs["Fac"], h1.inputs[0])
            lt.links.new(n_mid.outputs["Fac"], h1.inputs[2])
            bmp = lt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.9
            bmp.inputs["Distance"].default_value = 0.004
            lt.links.new(h1.outputs["Value"], bmp.inputs["Height"])
            lt.links.new(nmn.outputs["Normal"], bmp.inputs["Normal"])
            lt.links.new(bmp.outputs["Normal"], pb.inputs["Normal"])
            run("NORMAL", im_n2, False)
        finally:
            SC.render.engine = old_engine
            SC.cycles.samples = old_samples
            (bk.use_selected_to_active, bk.margin, bk.cage_extrusion, bk.max_ray_distance, bk.use_clear, bk.target, bk.normal_space) = old_bk
        return {"bake_s": times, "engine_back": SC.render.engine}
    
    
    # ---------------------------------------------------------------- Phase 6: final (Material, aufraeumen, Export)
    def phase_final():
        low = OB(LOW_NAME)
        nm = S["name"]
        im_c = bpy.data.images["T_" + nm + "_BaseColor"]
        im_g = bpy.data.images["T_" + nm + "_Emissive"]
        im_n = bpy.data.images["T_" + nm + "_Normal"]
        low.data.materials.clear()
        m = bpy.data.materials.new("MAT_DT_" + nm)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        pb = nt.nodes.new("ShaderNodeBsdfPrincipled")
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(pb.outputs["BSDF"], outn.inputs["Surface"])
        pb.inputs["Roughness"].default_value = S["rough"]
        pb.inputs["Metallic"].default_value = 0.0
        for im, k in ((im_c, "c"), (im_g, "g"), (im_n, "n")):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.name = "TEX_" + k
            nd.image = im
        nmn = nt.nodes.new("ShaderNodeNormalMap")
        nmn.uv_map = low.data.uv_layers.active.name
        nt.links.new(nt.nodes["TEX_c"].outputs["Color"], pb.inputs["Base Color"])
        nt.links.new(nt.nodes["TEX_g"].outputs["Color"], pb.inputs["Emission Color"])
        pb.inputs["Emission Strength"].default_value = S["ems"]
        nt.links.new(nt.nodes["TEX_n"].outputs["Color"], nmn.inputs["Color"])
        nt.links.new(nmn.outputs["Normal"], pb.inputs["Normal"])
        low.data.materials.append(m)
        for im in (im_c, im_g, im_n):
            im.pack()
        for k in ("DT_High",):
            kill(k)
        for mn in ("MAT_DT_HighBake", "MAT_DT_LowBake"):
            mm = bpy.data.materials.get(mn)
            if mm is not None:
                bpy.data.materials.remove(mm)
        n1 = bpy.data.images.get("DT_N1")
        if n1 is not None:
            bpy.data.images.remove(n1)
        ks = S.get("k", 1.0)
        if ks != 1.0:
            sel(low)
            low.scale = (ks, ks, ks)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        zmin = min(v.co.z for v in low.data.vertices)
        sel(low)
        low.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
        low.data.update()
        low.location = LOC
        return {"tris": tris(low), "zmin": round(zmin, 4), "mats": len(low.data.materials), "images": [(im.name, im.size[0], im.size[1]) for im in (im_c, im_g, im_n)]}
    
    
    result = {"bake": phase_bake(), "final": phase_final()}

##### PHASE pv_all.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    from mathutils import Vector
    
    NAMES = ["SM_Monster_Salamander_Detail", "SM_Monster_Hoellenhund_Detail", "SM_Monster_Feuertitan_Detail", "SM_Monster_Daemonenfuerst_Detail"]
    CX, DIST, CZ, TZ, LENS = 24.5, 24.0, 4.0, 1.6, 36.0
    SC = bpy.context.scene
    COL = bpy.data.collections["COL_DetailTest"]
    cam_prev = SC.camera
    res = (SC.render.resolution_x, SC.render.resolution_y, SC.render.resolution_percentage)
    excl = {}
    lcs = {}
    
    
    def walk(lc):
        lcs[lc.name] = lc
        for ch in lc.children:
            walk(ch)
    
    
    walk(bpy.context.view_layer.layer_collection)
    for nm, lc in lcs.items():
        if nm.startswith("COL_") and nm not in ("COL_PumpSmash", "COL_DetailTest"):
            excl[nm] = lc.exclude
            lc.exclude = True
    hid = {}
    for ob in COL.objects:
        if ob.type == "MESH" and ob.name not in NAMES:
            hid[ob.name] = ob.hide_render
            ob.hide_render = True
    tmp = []
    Y0 = -24.0
    cd = bpy.data.cameras.new("DT_tmp_cam")
    cd.lens = LENS
    co = bpy.data.objects.new("DT_tmp_cam", cd)
    COL.objects.link(co)
    co.location = (CX, Y0 - DIST, CZ)
    co.rotation_euler = (Vector((CX, Y0, TZ)) - Vector(co.location)).to_track_quat("-Z", "Y").to_euler()
    tmp.append(co)
    for nm, off, en, col, sz in (("key", (-6.0, -7.0, 7.0), 1900.0, (1.0, 0.82, 0.62), 5.0), ("rim", (7.5, 7.0, 4.5), 1500.0, (0.45, 0.6, 1.0), 5.0), ("fill", (3.0, -9.5, -4.0), 260.0, (0.7, 0.75, 1.0), 5.0)):
        loc = Vector((CX + off[0], Y0 + off[1], 1.2 + off[2]))
        ld = bpy.data.lights.new("DT_tmp_" + nm, "AREA")
        ld.energy = en
        ld.color = col
        ld.size = sz
        lo = bpy.data.objects.new("DT_tmp_" + nm, ld)
        COL.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((CX, Y0, 1.5)) - loc).to_track_quat("-Z", "Y").to_euler()
        tmp.append(lo)
    try:
        SC.camera = co
        SC.render.resolution_x = 2000
        SC.render.resolution_y = 800
        SC.render.resolution_percentage = 100
        bpy.ops.render.render()
        bpy.data.images["Render Result"].save_render(filepath="C:/Users/bindl/OneDrive/Dokumente/Anatomie app/Liegestuetz-Spiel/blender/renders/detail_e3b.png")
    finally:
        SC.camera = cam_prev
        SC.render.resolution_x, SC.render.resolution_y, SC.render.resolution_percentage = res
        for nm, ex in excl.items():
            lcs[nm].exclude = ex
        for nm, h in hid.items():
            bpy.data.objects[nm].hide_render = h
        for o in tmp:
            dat = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if isinstance(dat, bpy.types.Camera):
                bpy.data.cameras.remove(dat)
            else:
                bpy.data.lights.remove(dat)
    result = {"render": "C:/Users/bindl/OneDrive/Dokumente/Anatomie app/Liegestuetz-Spiel/blender/renders/detail_e3b.png", "camera_back": SC.camera.name if SC.camera else None, "res_back": [SC.render.resolution_x, SC.render.resolution_y], "engine": SC.render.engine}

##### PHASE ems.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    
    out = {}
    for nm, val in (("Salamander", 1.4), ("Feuertitan", 1.3)):
        m = bpy.data.materials["MAT_DT_" + nm]
        pb = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        pb.inputs["Emission Strength"].default_value = val
        out[nm] = pb.inputs["Emission Strength"].default_value
    result = out

##### PHASE exp_salamander.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    
    ob = bpy.data.objects["SM_Monster_Salamander_Detail"]
    loc = ob.location.copy()
    if bpy.context.active_object is not None and bpy.context.active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    ob.location = (0.0, 0.0, 0.0)
    try:
        bpy.ops.export_scene.gltf(filepath="C:/Users/bindl/OneDrive/Dokumente/Anatomie app/Liegestuetz-Spiel/models/salamander.glb", export_format="GLB", use_selection=True, export_image_format="JPEG", export_jpeg_quality=75, export_yup=True, export_apply=True)
    finally:
        ob.location = loc
    result = {"exported": "salamander.glb", "loc_back": [round(x, 2) for x in ob.location]}

##### PHASE exp_hoellenhund.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    
    ob = bpy.data.objects["SM_Monster_Hoellenhund_Detail"]
    loc = ob.location.copy()
    if bpy.context.active_object is not None and bpy.context.active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    ob.location = (0.0, 0.0, 0.0)
    try:
        bpy.ops.export_scene.gltf(filepath="C:/Users/bindl/OneDrive/Dokumente/Anatomie app/Liegestuetz-Spiel/models/hoellenhund.glb", export_format="GLB", use_selection=True, export_image_format="JPEG", export_jpeg_quality=75, export_yup=True, export_apply=True)
    finally:
        ob.location = loc
    result = {"exported": "hoellenhund.glb", "loc_back": [round(x, 2) for x in ob.location]}

##### PHASE exp_feuertitan.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    
    ob = bpy.data.objects["SM_Monster_Feuertitan_Detail"]
    loc = ob.location.copy()
    if bpy.context.active_object is not None and bpy.context.active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    ob.location = (0.0, 0.0, 0.0)
    try:
        bpy.ops.export_scene.gltf(filepath="C:/Users/bindl/OneDrive/Dokumente/Anatomie app/Liegestuetz-Spiel/models/feuertitan.glb", export_format="GLB", use_selection=True, export_image_format="JPEG", export_jpeg_quality=75, export_yup=True, export_apply=True)
    finally:
        ob.location = loc
    result = {"exported": "feuertitan.glb", "loc_back": [round(x, 2) for x in ob.location]}

##### PHASE exp_daemonenfuerst.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    
    ob = bpy.data.objects["SM_Monster_Daemonenfuerst_Detail"]
    loc = ob.location.copy()
    if bpy.context.active_object is not None and bpy.context.active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    ob.location = (0.0, 0.0, 0.0)
    try:
        bpy.ops.export_scene.gltf(filepath="C:/Users/bindl/OneDrive/Dokumente/Anatomie app/Liegestuetz-Spiel/models/daemonenfuerst.glb", export_format="GLB", use_selection=True, export_image_format="JPEG", export_jpeg_quality=75, export_yup=True, export_apply=True)
    finally:
        ob.location = loc
    result = {"exported": "daemonenfuerst.glb", "loc_back": [round(x, 2) for x in ob.location]}

##### PHASE cleanup.py
if False:  # Dokumentation, nicht als Ganzes ausfuehren
    import bpy
    
    COL = bpy.data.collections["COL_DetailTest"]
    for ob in list(COL.objects):
        if ob.name.startswith("DT_"):
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    for me in list(bpy.data.meshes):
        if me.users == 0 and me.name.startswith("DT_"):
            bpy.data.meshes.remove(me)
    for m in list(bpy.data.materials):
        if m.users == 0 and m.name.startswith("MAT_DT_"):
            bpy.data.materials.remove(m)
    for im in list(bpy.data.images):
        if im.users == 0 and im.name.startswith(("DT_", "T_Salamander", "T_Hoellenhund", "T_Feuertitan", "T_Daemonenfuerst")):
            bpy.data.images.remove(im)
    for cd in list(bpy.data.cameras):
        if cd.users == 0 and cd.name.startswith("DT_"):
            bpy.data.cameras.remove(cd)
    for ld in list(bpy.data.lights):
        if ld.users == 0 and ld.name.startswith("DT_"):
            bpy.data.lights.remove(ld)
    SC = bpy.context.scene
    bpy.ops.wm.save_mainfile()
    mine = ("Salamander", "Hoellenhund", "Feuertitan", "Daemonenfuerst")
    info = {}
    for nm in mine:
        ob = bpy.data.objects["SM_Monster_" + nm + "_Detail"]
        info[nm] = {"tris": sum(len(p.vertices) - 2 for p in ob.data.polygons), "loc": [round(x, 1) for x in ob.location], "dims": [round(x, 2) for x in ob.dimensions], "mats": [m.name for m in ob.data.materials], "col": [c.name for c in ob.users_collection]}
    result = {
        "info": info,
        "dot001": [o.name for o in bpy.data.objects if ".001" in o.name] + [m.name for m in bpy.data.materials if ".001" in m.name] + [i.name for i in bpy.data.images if ".001" in i.name],
        "DT_left": [o.name for o in bpy.data.objects if o.name.startswith("DT_")],
        "engine": SC.render.engine,
        "res": [SC.render.resolution_x, SC.render.resolution_y],
        "cam": SC.camera.name if SC.camera else None,
    }
