"""Native-resolution colony field and the ecology event strip for NII-7."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from .disasters import in_region
from .observer import world_label
from .pixel_font import draw_text

BLACK, WHITE = 0, 255
NEAREST = Image.Resampling.NEAREST if hasattr(Image, 'Resampling') else Image.NEAREST
# The Pi displays about one frame every 180 ticks. Keep fresh event locations
# visible over several refreshes; the two captions always retain the last event.
MARKER_TICKS = 540


def draw_colony_header(draw, colonies):
    draw_text(draw, (163, 21), f'ROUND {colonies.round}  DAY {colonies.day}/14  GEN {colonies.generation}')
    draw_text(draw, (163, 29), 'PREV ' + (colonies.last_result or '--'))


def latest_events(world):
    latest = {}
    for event in world.colony_events:
        kind = event['kind']
        if kind in ('birth', 'kill') and (kind not in latest or event['tick'] >= latest[kind]['tick']):
            latest[kind] = event
    return latest


def _event_mark(draw, x, y, kind, unit):
    """Use opaque symbols with both inks so each survives on either substrate."""
    radius = 5 * unit
    bounds = (x - radius, y - radius, x + radius, y + radius)
    inner = radius - unit
    if kind == 'birth':
        draw.ellipse(bounds, fill=WHITE)
        draw.ellipse((x-inner, y-inner, x+inner, y+inner), outline=BLACK, width=unit)
        draw.line((x-2*unit, y, x+2*unit, y), fill=BLACK, width=unit)
        draw.line((x, y-2*unit, x, y+2*unit), fill=BLACK, width=unit)
    else:
        draw.rectangle(bounds, fill=WHITE)
        draw.rectangle((x-inner, y-inner, x+inner, y+inner), fill=BLACK)
        arm = 2 * unit
        draw.line((x-arm, y-arm, x+arm, y+arm), fill=WHITE, width=unit)
        draw.line((x-arm, y+arm, x+arm, y-arm), fill=WHITE, width=unit)


def draw_colony_footer(draw, world, compact, latest):
    top, bottom = (202, 239) if compact else (264, 299)
    draw.rectangle((4, top, 395, bottom), outline=BLACK)
    draw.line((199, top, 199, top+20), fill=BLACK)
    draw.line((4, top+21, 395, top+21), fill=BLACK)
    for kind, x, label in (('birth', 9, 'BIRTHS'), ('kill', 204, 'KILLS')):
        count = world.metrics.get(kind, 0) - world.colony_baseline[kind]
        _event_mark(draw, x+6, top+8, kind, 1)
        draw_text(draw, (x+16, top+3), f'{label} {count}', scale=2)
        event = latest.get(kind)
        if event:
            verb = 'BRED' if kind == 'birth' else 'KILLED'
            detail = (f"#{event['id']} {verb} #{event['other']}  T{event['tick']}"
                      f"  X{event['x']} Y{event['y']}")
        else:
            detail = 'NO RECORDED ' + kind.upper()
        draw_text(draw, (x, top+15), detail)
    counts = world.recent_counts()
    ecological = (f'EPOCH {world.epoch_name}  TICK {world.tick}  PACKS {len(world.groups())}'
                  f"  COOP {counts.get('cooperate', 0)}  MUT {counts.get('mutation', 0)}"
                  f'  JEV-HINT {world.jev_hints}')
    draw_text(draw, (9, top+23), ecological)
    conditions = world_label(world)
    if world.active_event:
        conditions = world.active_event['kind'] + ' / ' + conditions
    draw_text(draw, (9, top+30), conditions[:95])


def _mark_locations(field, world, latest):
    width, height = field.size
    unit = max(1, round(width / 288))

    def location(x, y):
        return (int((x + .5) * width / world.width), int((y + .5) * height / world.height))

    draw = ImageDraw.Draw(field)
    if world.disaster:
        for y in range(world.height):
            for x in range(world.width):
                if (x+y) % 2 or not in_region(world, x, y):
                    continue
                neighbours = (((x+1) % world.width, y), ((x-1) % world.width, y),
                              (x, (y+1) % world.height), (x, (y-1) % world.height))
                if not all(in_region(world, nx, ny) for nx, ny in neighbours):
                    px, py = location(x, y)
                    draw.rectangle((px-unit, py-unit, px+unit, py+unit), fill=WHITE)
                    draw.rectangle((px, py, px+unit-1, py+unit-1), fill=BLACK)
    for shelter in world.shelters:
        x, y = location(shelter['x'], shelter['y'])
        size = 2 * unit
        draw.rectangle((x-size, y-size, x+size, y+size), fill=WHITE, outline=BLACK, width=unit)

    radius = 5 * unit
    markers = {}
    for kind, event in latest.items():
        if 0 <= world.tick - event['tick'] <= MARKER_TICKS:
            x, y = location(event['x'], event['y'])
            markers[kind] = (max(radius, min(width-1-radius, x)),
                             max(radius, min(height-1-radius, y)))
    if len(markers) == 2:
        bx, by = markers['birth']
        kx, ky = markers['kill']
        spacing = 2 * radius + unit
        if abs(bx-kx) < spacing and abs(by-ky) < spacing:
            # Separate collocated marks, including at the field boundaries.
            left = max(radius, min((bx+kx-spacing)//2, width-1-radius-spacing))
            markers['birth'] = (left if bx <= kx else left+spacing, by)
            markers['kill'] = (left+spacing if bx <= kx else left, ky)
    for kind, (x, y) in markers.items():
        _event_mark(draw, x, y, kind, unit)


def paste_colony_field(output, box, world, latest):
    left, top, right, bottom = box
    cells = np.asarray(world.colonies.cells)
    rows, columns = cells.shape
    scale = min((right-left)/columns, (bottom-top)/rows)
    size = (max(1, round(columns*scale)), max(1, round(rows*scale)))
    x = left + (right-left-size[0])//2
    y = top + (bottom-top-size[1])//2
    # Pillow 5 on the Pi misreads boolean NumPy buffers as packed bit rows.
    # Supply one explicit luminance byte per cell before packing the binary image.
    pixels = (cells == 0).astype(np.uint8) * 255
    field = Image.fromarray(pixels).convert('1', dither=0).resize(size, NEAREST)
    _mark_locations(field, world, latest)
    border = max(1, round(size[0] / 288))
    ImageDraw.Draw(output).rectangle((x-border, y-border, x+size[0]+border-1, y+size[1]+border-1),
                                     outline=BLACK, width=border)
    output.paste(field, (x, y))
