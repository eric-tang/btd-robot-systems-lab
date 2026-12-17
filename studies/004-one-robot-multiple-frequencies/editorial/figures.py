"""Render Study 004 editorial SVGs from the verified laboratory recording.
python figures.py PATH_TO_STUDY_DIRECTORY [DESTINATION]  (NumPy, SciPy)
"""
import csv,gzip,hashlib,json,math,sys
from pathlib import Path
from html import escape
import numpy as np
from scipy.spatial.transform import Rotation as Rot
root=Path(sys.argv[1])
dest=Path(sys.argv[2] if len(sys.argv)>2 else '.')
dest.mkdir(exist_ok=True,parents=True)
co=root/'companion-tf2'
run=root/'formal/results/run-A'
meta=json.loads((co/'results/comparison.json').read_text())
src=co/'inputs/chain.json'
c=json.loads(src.read_text())
for f,h in {**{run/k:v for k,v in meta['inputs_sha256'].items()},src:meta['chain_sha256']}.items():
    assert hashlib.sha256(f.read_bytes()).hexdigest()==h,f
q=np.load(gzip.open(run/'baseline_trace.npy.gz'))[:,1:4]
fr=list(csv.DictReader((run/'frames.csv').open()))
rows={(r['delivery'],r['method']):r for r in csv.DictReader((run/'releases_primary.csv').open()) if float(r['t_ms'])==7800}
def pose(a):
    p=np.zeros(3);R=np.eye(3);pts=[]
    for edge in c['edges']+[c['camera']]:
        p+=R @ edge['pos'];pts.append(p.copy()*1000)
        theta=a[edge['active_index']] if 'active_index' in edge else edge.get('lock',0.)
        R=R @ Rot.from_quat(np.roll(edge['quat_wxyz'],-1)).as_matrix()@Rot.from_rotvec([0,0,theta]).as_matrix()
    return np.array(pts),R
b=np.array([float(fr[233]['bearing_'+a]) for a in 'xyz'])
def ray(delays):
    pts,R=pose(q[7800-np.array(delays),np.arange(3)])
    v=R @ b
    return pts[-1],pts[-1]-v*pts[-1,2]/v[2]
assert int(max(int(r['frame']) for r in fr if float(r['delivery_tick_ms'])<=7800))==233
assert np.allclose([float(fr[i][f]) for i in (233,234) for f in ('exposure_ms','arrival_ms')],[7766+2/3,7786+2/3,7800,7820],rtol=0,atol=1e-7)
for pair,a,m in [('mixed latest',2.12,1.35),('mixed common',1.56,3.59),('reversed latest',1.74,7.35),('sync latest',0,5.15),('sync exposure',5.16,0)]:
    r=rows[tuple(pair.split())]
    assert [round(float(r[k]),2) for k in ('A_pos_mm','B_mm')]==[a,m]
ink='#1d3040';mid='#455c6c';muted='#536572';rail='#bdcad1';light='#e3eaee';white='#ffffff'
blue='#165fa8';orange='#ae461b';sky='#e8f3ff';peach='#fceee5'
def n(x):return f'{x:.3f}'.rstrip('0').rstrip('.') or '0'
s=[]
def start(num,h,title,desc):
    s.clear()
    s.extend([f'<svg xmlns="http://www.w3.org/2000/svg" width="660" height="{h}" viewBox="0 0 660 {h}" role="img" aria-labelledby="fig{num}t fig{num}d" font-family="Arial, Liberation Sans, sans-serif" stroke-linecap="round" stroke-linejoin="round">',f'<title id="fig{num}t">{escape(title)}</title><desc id="fig{num}d">{escape(desc)}</desc>'])
    box(0,0,660,h,white)
def tag(kind,attr,fill,stroke,w,extra=''):
    s.append(f'<{kind} {attr} fill="{fill}" stroke="{stroke}" stroke-width="{w}" {extra}/>')
def path(d,col=ink,w=2,fill='none',ex=''):
    tag('path',f'd="{d}"',fill,col,w,ex)
def dots(points):return ' '.join(n(p) for xy in points for p in xy)
def line(points,col=ink,w=2,dash=''):
    path('M'+dots(points),col,w,ex=f'stroke-dasharray="{dash}"' if dash else '')
def box(x,y,w,h,fill,rad=0,stroke='none',sw=1):
    tag('rect',f'x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{rad}"',fill,stroke,sw)
def circ(x,y,r,fill,stroke='none',sw=1):
    tag('circle',f'cx="{n(x)}" cy="{n(y)}" r="{n(r)}"',fill,stroke,sw)
def txt(x,y,t,size=21,col=ink,anchor='start',bold=False,extra=''):
    s.append(f'<text x="{n(x)}" y="{n(y)}" text-anchor="{anchor}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{col}" {extra}>{escape(t)}</text>')
def group(transform='',extra=''):
    s.append(f'<g transform="{transform}" {extra}>')
def end():s.append('</g>')
def write(name):
    (dest/name).write_text('\n'.join(s+['</svg>'])+'\n')
def arrow(x,y,angle,col,sz=7):
    group(f'translate({n(x)} {n(y)}) rotate({n(angle)})')
    path(f'M0 0 L{-sz*1.45} {-sz*.69} L{-sz*1.45} {sz*.69} Z',col,1,col);end()
def dim(x1,x2,y,col,sz=6):
    line([(x1,y),(x2,y)],col,1.6)
    arrow(x1,y,180,col,sz);arrow(x2,y,0,col,sz)
def camera(x,y,rot=0,scale=1,col=ink):
    group(f'translate({n(x)} {n(y)}) rotate({rot}) scale({scale})')
    box(-21,-16,42,25,white,4,col,2.4)
    box(-13,9,26,6,col,1);box(-10,15,20,5,white,1,col,2)
    box(-16,-11,19,5,light,1)
    circ(12,-7,2.4,col)
    for j in (-13,-7,-1):line([(j,-1),(j,3)],col,1.4)
    end()
def target(x,y,r=9):
    circ(x,y,r,white,ink,2)
    line([(x-r-4,y),(x+r+4,y)],ink,2);line([(x,y-r-4),(x,y+r+4)],ink,2)
def arm():
    pts,R=pose(q[7800])
    p=[(206+1.04*x,306-1.04*z) for x,_,z in pts]
    a,b0,e,w,g,_,cam=p
    # Orthographic projection. Hardware outlines are schematic.
    line([(33,306),(630,306)],mid,2)
    for i in range(42,625,13):line([(i,307),(i-7,314)],rail,1.25)
    path('M183 299H314V305H183Z',ink,2,light)
    path('M199 298L206 264L218 252H276L286 265L293 298Z',ink,2.3,'#f2f6fa')
    box(211,246,70,14,'#cddae3',2,ink,2)
    box(216,261,61,8,white,1,ink,1.8);box(219,274,54,23,light,2,mid,1.6)
    for x in range(228,269,8):line([(x,281),(x,290)],mid,2)
    def link(P,Q,W):
        x,y=P; u,v=Q;D=math.hypot(u-x,v-y)
        group(f'translate({n(x)} {n(y)}) rotate({n(math.degrees(math.atan2(v-y,u-x)))})')
        box(0,-W/2,D,W,'#d6e1e9',5,ink,2.5)
        box(0,-W/2,D,W-5,'#eff4f7',5,ink,1.8)
        if D>90:
            box(23,-W/2+5,D-46,W-14,white,5,mid,1.2)
            line([(31,-2),(D-31,-2)],rail,2)
            for xx in (16,D-16):circ(xx,-2,2.5,mid)
        end()
    link(a,b0,41);link(b0,e,28);link(e,w,26);link(w,g,24);link(g,cam,18)
    for x,y in (b0,e,w):
        circ(x,y,19,white,ink,2.7);circ(x,y,14,light,mid,1.4)
        for m in range(4):circ(x+10*math.cos(m*math.pi/2),y+10*math.sin(m*math.pi/2),1.6,mid)
        circ(x,y,5,blue)
    circ(*g,12,white,ink,2.2);circ(*g,6,light,mid,1.5)
    camera(*cam,14,1.04)
    # callouts
    for xy,label,dx,dy,tx,ty,anchor in [(e,'Elbow',-23,-2,38,81,'start'),(w,'Wrist',23,-1,424,42,'start'),(b0,'Shoulder',-31,8,36,230,'start'),(cam,'Camera',24,1,520,100,'start')]:
        x,y=xy; ex=tx-10 if dx>0 else tx+len(label)*11.2+9
        line([(x+dx,y+dy),((x+dx+ex)/2,ty-6),(ex,ty-6)],muted,1.55)
        txt(tx,ty,label,22,ink,anchor)
    line([(cam[0]+29,148),(cam[0]-31,148)],blue,2.6)
    arrow(cam[0]-31,148,180,blue,8)
    txt(cam[0]+41,155,'Sweep',20,blue)
    mx=206+1.04*300
    target(mx,306)
    txt(mx+25,289,'Mark',20)
    line([(mx+13,285),(mx+5,291)],mid,1.4)
def fig1():
    start(1,584,'Three joints, three measurement times','The simulated arm moves its camera left. At 7,800 ms the latest shoulder, elbow and wrist samples are from 7,800, 7,795 and 7,790 ms. All three histories reach 7,790 ms.')
    arm()
    x=lambda t:208+(t-7790)*38
    for t in (7790,7795,7800):txt(x(t),362,f'{t:,}',21,ink,'middle',True)
    txt(30,362,'Time (ms)',20,muted)
    box(196,375,24,136,peach,9)
    for t in (7795,7800):line([(x(t),376),(x(t),509)],light,1.6,'4 5')
    for i,(name,t0) in enumerate([('Shoulder',7800),('Elbow',7795),('Wrist',7790)]):
        r=rows['mixed','latest']
        assert t0==7800-float(r['age_'+name.lower()+'_ms'])
        y=395+i*47
        txt(30,y+7,name)
        line([(150,y),(x(t0),y)],rail,2)
        for t in range(7789,t0):circ(x(t),y,3.5,muted)
        circ(x(t0),y,8,blue)
        circ(x(7790),y,11,'none',orange,2.8)
    circ(91,546,8,blue);txt(111,553,'Newest reading',21,blue)
    circ(343,546,11,'none',orange,2.8);txt(365,553,'Latest shared time',21,orange)
    write('01-joint-history.svg')
fig1()

def fig2():
    start(2,421,'One picture, two directions of tilt','Relative to the true sightline, a fresh shoulder and delayed wrist move the ray back toward the mark. With the delays reversed the tilt increases the miss. Blue and orange distances are 1.35 and 7.35 mm.')
    position=[]
    line([(330,25),(330,338)],light,1.8)
    for i,(name,delay,col) in enumerate([('mixed',[0,5,10],blue),('reversed',[10,5,0],orange)]):
        r=rows[name,'latest']
        P,H=ray(delay)
        assert np.allclose(H[:2]-[300,0],[float(r['B_x_mm']),float(r['B_y_mm'])],rtol=0,atol=1e-8)
        assert all(float(r['age_'+joint+'_ms'])==dt for joint,dt in zip(('shoulder','elbow','wrist'),delay))
        midx=i*330+165
        # At camera height, horizontal displacement from a line through the true
        # mark parallel to the exposure bearing equals the position-only error.
        mark=i*330+263
        base=258
        origin=mark+float(r['mech_position_x_mm'])*26
        hit=mark+float(r['B_x_mm'])*26
        position.append((origin,mark,midx,P[2]))
        y=base-P[2]*.76
        txt(midx,40,('Shoulder fresh','Wrist fresh')[i],24,ink,'middle',True)
        txt(midx,68,('Wrist 10 ms late','Shoulder 10 ms late')[i],20,mid,'middle')
        line([(mark,102),(mark,base)],rail,1.65,'3 6')
        txt(mark,95,'Mark',19,mid,'middle')
        line([(midx-132,base),(midx+132,base)],mid,2)
        for j in range(20):
            z=midx-121+13*j
            line([(z,base+1),(z-6,base+7)],rail,1.1)
        line([(origin,y+7),(origin,base)],mid,2.2,'6 6')
        circ(origin,base,4,white,mid,2)
        group(extra='class="tilt"')
        line([(origin,y),(hit,base)],col,3.5)
        arrow(origin+.66*(hit-origin),y+.66*(base-y),math.degrees(math.atan2(base-y,hit-origin)),col,10)
        circ(hit,base,6,col)
        end()
        camera(origin,y-4,0,.84)
        target(mark,base,8)
        group(extra='class="tilt"')
        for t in (mark,hit):line([(t,base+15),(t,base+43)],mid,1.3)
        dim(hit,mark,base+33,col,5)
        txt(midx,331,f"{float(r['B_mm']):.2f} mm",28,col,'middle',True)
        end()
    group(extra='class="tilt"')
    line([(64,370),(108,370)],mid,2.4,'6 6');txt(120,377,'Position only',21,ink)
    line([(326,370),(369,370)],blue,3);line([(326,377),(369,377)],orange,3);txt(382,377,'Position and tilt',21,ink)
    end()
    txt(330,407,'Sideways offsets enlarged',18,muted,'middle')
    write('02-viewing-rays.svg')
    # Optional control in the private HTML proof. Keep the recorded positions,
    # with the true direction as in the formal signed-error decomposition.
    group(extra='class="position"')
    for i,(origin,m,center,h) in enumerate(position):
        for t in (m,origin):line([(t,273),(t,301)],mid,1.3)
        dim(origin,m,291,mid,5)
        txt(center,331,f"{(m-origin)/26:.2f} mm",28,mid,'middle',True)
    txt(330,376,'Horizontal miss with the tilt error removed',21,ink,'middle')
    end()
    opt='\n'.join(s[s.index('<g transform="" class="position">'):])
    # Both states in one file, for the website's two-button plate: class "tilt" (default) and "position".
    write('02-viewing-rays-interactive.svg')
    return opt
def fig3():
    start(3,368,'Two questions, one joint history','At the 7,800 ms check, the newest delivered frame was exposed 33⅓ ms earlier. The next picture arrives at 7,820 ms. Locate the mark at exposure and the tip now.')
    def x(t):return 81+(t-(7766+2/3))*9.3
    a,b0,now,future=map(x,(7766+2/3,7786+2/3,7800,7820))
    # Both pictures use one time scale, with idealized exposure to arrival.
    box(now,75,245,244,'#f3f6f8',3)
    txt(a,40,'7,766⅔',22,blue,'middle',True)
    txt(now,40,'7,800',22,orange,'middle',True)
    txt(future,40,'7,820',22,ink,'middle',True)
    txt(a,66,'Exposure',19,blue,'middle')
    txt(now,66,'Now',19,orange,'middle',True)
    txt(future,66,'Arrival',19,mid,'middle')
    for u,col in [(a,blue),(now,orange)]:line([(u,78),(u,315)],col,1.7,'4 5')
    line([(future,78),(future,272)],rail,1.65,'4 5')
    for i,(xx,xx2,yy,cc) in enumerate([(a,b0,135,blue),(now,future,222,mid)]):
        txt((xx+xx2)*.5,yy-21,'Frame '+str(233+i),21,ink,'middle',True)
        line([(xx,yy),(xx2-6,yy)],cc,3)
        arrow(xx2-4,yy,0,cc,9)
        circ(xx,yy,6.5,cc)
        circ(xx2,yy,5,white,cc,2.3)
        txt((xx+xx2)*.5-12,yy+31,'20 ms',20,cc,'middle')
    txt(482,136,'Future',20,mid,'middle')
    txt(b0,165,'Arrives',18,mid,'middle')
    dim(a+1,now-9,222,blue,7)
    txt((a+now)/2,204,'Image age',20,blue,'middle')
    txt((a+now)/2,253,'33⅓ ms',23,blue,'middle',True)
    line([(32,292),(628,292)],mid,1.8)
    for time in range(7762,7826):
        xx=x(time)
        if 31<xx<629:
            h=8 if not time%5 else 4
            line([(xx,292-h),(xx,292+h)],mid if time<=7800 else rail,1.5)
    for xx,col,label in [(a,blue,'Mark'),(now,orange,'Tip')]:
        circ(xx,292,8,col,white,2)
        txt(xx,342,label,24,col,'middle',True)
    txt(624,342,'Time (ms)',19,mid,'end')
    write('03-exposure.svg')
optional=fig2()
fig3()
