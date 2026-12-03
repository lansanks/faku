"""Generate a display-only 240x240 project from the pinned repository design."""
from math import radians, sin, cos
from pathlib import Path
from shutil import copy2
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'innox-240-design'
S = 3
ORANGE = '#ff5b23'
CURRENT = (51, 86, 189, 151)
MODE = (99, 50, 141, 82)


def font(n, condensed=False):
    return ImageFont.truetype('C:/Windows/Fonts/' + ('impact.ttf' if condensed else 'arialbd.ttf'), n*S)


def face(target=None, current=None, mode=None, transparent=False):
    im = Image.new('RGBA', (240*S,)*2, (0,0,0,0) if transparent else '#080808')
    d = ImageDraw.Draw(im)
    def box(x,y,w,h):
        return tuple(round(v*S) for v in (x,y,x+w,y+h))
    def pt(i,r):
        a = radians(i*5.4-135)
        return (120+r*sin(a))*S,(120-r*cos(a))*S
    if not transparent:
        d.ellipse(box(2,2,236,236), fill='#101012', outline='#424246', width=S)
        d.ellipse(box(40,40,160,160), fill='#0d0d0f', outline='#3d2e28', width=S)
        d.text((120*S,166*S), 'kg', font=font(15), anchor='mm', fill='#aaaab1')
    if target is not None:
        for i in range(51):
            major = i%10 == 0
            d.line((*pt(i,97),*pt(i,106 if major else 102)), fill=ORANGE if i <= target else '#59595e', width=(2 if major else 1)*S)
            if major:
                d.text(pt(i,113), str(i//10), font=font(8), anchor='mm', fill='#ff713f' if i <= target else '#aaaab2')
        # Draw all positions, restoring the previous marker on every update.
        for i in range(51):
            x,y = pt(i,88)
            d.ellipse((x-S,y-S,x+S,y+S), fill='#211b1a')
        x,y = pt(target,88)
        d.ellipse((x-2*S,y-2*S,x+2*S,y+2*S), fill=ORANGE)
    if current is not None:
        d.text((120*S,118*S), f'{current//10}.{current%10}', font=font(61,True), anchor='mm', fill='#f6f6f7')
    if mode == 0:
        for x,y,w,h in [(103,62,4,10),(109,58,5,18),(114,65,12,4),(126,58,5,18),(133,62,4,10)]:
            d.rounded_rectangle(box(x,y,w,h), radius=S, fill=ORANGE)
    if mode == 1:
        for dy in (0,8):
            d.polygon([((x+107)*S,(y+54+dy)*S) for x,y in [(1,9),(13,0),(25,9),(25,14),(13,5),(1,14)]], fill=ORANGE)
    return im.resize((240,)*2, Image.Resampling.LANCZOS)


def icon(i, addr, rect, first, last, default, fmt=''):
    x,y,r,b = rect
    return f'icon_{i}:0xFFFF,2,0x{addr:04X},2,{x},{y},{r-x},{b-y},{first}.png,{last}.png,{fmt},{default},0,{last-first},icon_{i},Disable;'


def main():
    if (OUT/'UartTFT-II_Flash.bin').exists():
        raise SystemExit('Compiled image exists; move the built project before regenerating')
    OUT.mkdir(exist_ok=True)
    for d in ('Picture','Icon','Plugin'):
        (OUT/d).mkdir(exist_ok=True)
    for n in ('11.ini','LT268B_code.bin'):
        copy2(ROOT/'innox-240'/n, OUT/n)
    (OUT/'11.uiprj').write_text('Page0000:0010.bmp;0;RGBColor(0,0,0);\n', encoding='utf-8-sig')
    face().convert('RGB').save(OUT/'Picture'/'0010.bmp')
    for n in range(51):
        # Opaque ring erases old ticks; transparent holes preserve the other icons.
        ring = face(target=n)
        for tile in (CURRENT, MODE):
            ring.paste((0,0,0,0), tile)
        ring.save(OUT/'Icon'/f'{1000+n}.png')
        face(current=n).crop(CURRENT).convert('RGB').save(OUT/'Icon'/f'{1100+n}.png')
    for m in range(2):
        face(mode=m).crop(MODE).convert('RGB').save(OUT/'Icon'/f'{1200+m}.png')
    lines = ['Page:,0x0000,,0x0000,,0x0000,,0x0000,0010.bmp;RGBColor(0,0,0);0;Disable;0;0;Disable;',
             icon(0,0x2054,(0,0,240,240),1000,1050,5,'softpng'),
             icon(1,0x2052,CURRENT,1100,1150,5), icon(2,0x2053,MODE,1200,1201,0)]
    (OUT/'Plugin'/'Page0000.cfg').write_text('\n'.join(lines)+'\n', encoding='utf-8-sig')
    preview = Image.new('RGB',(480,240))
    preview.paste(face(5,5,0),(0,0))
    preview.paste(face(50,45,1),(240,0))
    preview.save(OUT/'preview.png')


if __name__ == '__main__':
    main()
