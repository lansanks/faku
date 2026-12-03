"""Build smaller RGB tiles, with only the distinct states needed per region."""
import json
from shutil import copy2
from PIL import Image, ImageChops
import make_design_screen as design

OUT = design.ROOT / 'innox-240-design-compact'
# Split into non-overlapping regions around the three independent visual fields.
TILES = [(0,0,240,50), (0,50,99,82), (141,50,240,82),
         (0,82,240,86), (0,86,51,151), (189,86,240,151), (0,151,240,240)]


def generate():
    if (OUT/'UartTFT-II_Flash.bin').exists():
        raise SystemExit('Refusing to change a compiled project')
    for folder in ('Picture', 'Icon', 'Plugin'):
        (OUT/folder).mkdir(parents=True, exist_ok=True)
    for name in ('11.ini','LT268B_code.bin'):
        copy2(design.ROOT/'innox-240'/name, OUT/name)
    (OUT/'11.uiprj').write_text('Page0000:0010.bmp;0;RGBColor(0,0,0);\n', encoding='utf-8-sig')
    faces = [design.face(target=n).convert('RGB') for n in range(51)]
    faces[5].save(OUT/'Picture'/'0010.bmp')
    lines = ['Page:,0x0000,,0x0000,,0x0000,,0x0000,0010.bmp;RGBColor(0,0,0);0;Disable;0;0;Disable;']
    maps = []
    for i, box in enumerate(TILES):
        first = 1300 + 60*i
        seen, indices = {}, []
        for face in faces:
            tile = face.crop(box)
            key = tile.tobytes()
            if key not in seen:
                seen[key] = len(seen)
                tile.save(OUT/'Icon'/f'{first+seen[key]}.png', optimize=True)
            indices.append(seen[key])
        maps.append(indices)
        lines.append(design.icon(i, 0x2055+i, box, first, first+len(seen)-1, indices[5]))
    for n in range(51):
        design.face(current=n).crop(design.CURRENT).convert('RGB').save(OUT/'Icon'/f'{1100+n}.png')
    for m in range(2):
        design.face(mode=m).crop(design.MODE).convert('RGB').save(OUT/'Icon'/f'{1200+m}.png')
    lines.extend([design.icon(7,0x2052,design.CURRENT,1100,1150,5), design.icon(8,0x2053,design.MODE,1200,1201,0)])
    (OUT/'Plugin'/'Page0000.cfg').write_text('\n'.join(lines)+'\n', encoding='utf-8-sig')
    (OUT/'tile_map.json').write_text(json.dumps(maps) + '\n', encoding='ascii')
    copy2(design.ROOT/'innox-240-design'/'preview.png', OUT/'preview.png')
    # Validate the actual generated tiles, including regions not assigned to a widget.
    for target in range(51):
        out = faces[5].copy()
        for i, box in enumerate(TILES):
            with Image.open(OUT/'Icon'/f'{1300+60*i+maps[i][target]}.png') as img:
                out.paste(img, box[:2])
        assert ImageChops.difference(out, faces[target]).getbbox() is None, target
    pixels = sum((b[2]-b[0])*(b[3]-b[1])*len(set(m)) for b,m in zip(TILES,maps))
    print(f'{pixels:,} ring pixels instead of {51*240*240:,}; all 51 states match pixel for pixel')

if __name__ == '__main__':
    generate()
