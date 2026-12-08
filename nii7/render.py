"""Monochrome pixel-art renderer for NII-7."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PIL import Image, ImageDraw

from . import cell_render
from .model import Agent
from .pixel_font import draw_text, text_size
from .simulation import World
from .sprites import sprite_for
from .observer import weather_label, world_label
from .disasters import in_region


LOGICAL_WIDTH = 400
LOGICAL_HEIGHT = 300
BLACK = 0
WHITE = 255


def logical_size_for_output(width: int, height: int) -> tuple[int, int]:
    return (LOGICAL_WIDTH, 240 if width >= height * 1.5 else LOGICAL_HEIGHT)


def _draw_sprite(
    draw: ImageDraw.ImageDraw,
    sprite: tuple[str, ...],
    x: int,
    y: int,
    scale: int = 1,
) -> None:
    for row_index, row in enumerate(sprite):
        for column_index, pixel in enumerate(row):
            if pixel == ".":
                continue
            px = x + column_index * scale
            py = y + row_index * scale
            draw.rectangle(
                (px, py, px + scale - 1, py + scale - 1),
                fill=BLACK if pixel == "X" else WHITE,
            )


def _number(value: Any, suffix: str = "") -> str:
    if value is None:
        return "--"
    return f"{int(round(float(value)))}{suffix}"


def format_free_space(value: Any) -> str:
    if value is None:
        return "--"
    gib = float(value) / (1024**3)
    if gib >= 1.0:
        return f"{gib:.0f}G" if gib >= 10 else f"{gib:.1f}G"
    return f"{int(float(value) / (1024**2))}M"


def format_disk_status(stats: dict[str, Any]) -> str:
    return f"D {_number(stats.get('disk'), '%')} {format_free_space(stats.get('disk_free'))}"


def format_status_time(value: datetime | None = None) -> str:
    return (value or datetime.now()).strftime("%H:%M")


def _uptime(seconds: Any) -> str:
    if seconds is None:
        return "--:--"
    seconds = int(seconds)
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    prefix = f"{days}D" if days else ""
    return f"{prefix}{hours:02d}:{minutes:02d}"


def _selected_agent(world: World) -> Agent | None:
    if not world.agents:
        return None
    return world.agents.get(world.focus_id) or max(world.agents.values(), key=lambda agent: (agent.fitness, agent.age, -agent.id))


def _draw_status(draw: ImageDraw.ImageDraw, stats: dict[str, Any]) -> None:
    draw.rectangle((0, 0, 399, 14), fill=BLACK)
    status = (
        f"PI3 CPU {_number(stats.get('cpu'), '%')} "
        f"{_number(stats.get('temp'), 'C')} "
        f"RAM {_number(stats.get('ram'), '%')} "
        f"{format_disk_status(stats)} "
        f"UP {_uptime(stats.get('uptime'))}"
    )
    draw_text(draw, (4, 5), status, fill=WHITE)
    live = f"LIVE {format_status_time()}"
    draw_text(draw, (395 - text_size(live)[0], 5), live, fill=WHITE)


def _draw_world(draw: ImageDraw.ImageDraw, world: World, compact: bool = False) -> None:
    origin_x, origin_y = 4, 36 if compact else 44
    cell_y = 3 if compact else 4
    world_height = 162 if compact else 216
    draw.rectangle((origin_x, origin_y, origin_x + 288, origin_y + world_height), outline=BLACK)
    for y in range(world.height):
        for x in range(world.width):
            resource = float(world.resources[y, x])
            px, py = origin_x + x * 3, origin_y + y * cell_y
            if resource > 0.67 and (x + y) % 2 == 0:
                draw.point((px + 1, py + 1), fill=BLACK)
            elif resource < 0.18 and (x * 3 + y) % 7 == 0:
                draw.point((px, py + 2), fill=BLACK)
    # Bounded hazard outline and public shelters use the same binary palette.
    if world.disaster:
        for y in range(world.height):
            for x in range(world.width):
                if in_region(world,x,y) and not all(in_region(world,(x+dx)%world.width,(y+dy)%world.height)
                        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))):
                    if (x+y)%2==0:draw.point((origin_x+x*3+1,origin_y+y*cell_y+1),fill=BLACK)
    for shelter in world.shelters:
        px,py=origin_x+shelter['x']*3,origin_y+shelter['y']*cell_y
        draw.rectangle((max(origin_x,px-2),max(origin_y,py-2),min(origin_x+287,px+3),min(origin_y+world_height-1,py+3)),outline=BLACK)
    # Short dotted links reveal actual nearby group membership without drawing
    # long lines across the toroidal border.
    for members in world.groups().values():
        for agent in members:
            earlier=[b for b in members if b.id<agent.id and abs(b.x-agent.x)<=6 and abs(b.y-agent.y)<=6]
            if not earlier:continue
            other=min(earlier,key=lambda b:world.distance(agent,b))
            x1,y1=origin_x+agent.x*3+1,origin_y+agent.y*cell_y+1
            x2,y2=origin_x+other.x*3+1,origin_y+other.y*cell_y+1
            steps=max(abs(x2-x1),abs(y2-y1),1)
            for step in range(0,steps,3):
                draw.point((round(x1+(x2-x1)*step/steps),round(y1+(y2-y1)*step/steps)),fill=BLACK)
    glyphs={'GRAZER':('.XXX.','XXXXX','XOXOX','.XXX.','.X.X.'),
            'OMNI':('X...X','.XXX.','XXOXX','.XXX.','X.X.X'),
            'HUNTER':('X...X','XX.XX','XXXXX','XOXOX','.XXX.')}
    for agent in world.agents.values():
        px,py=origin_x+agent.x*3-1,origin_y+agent.y*cell_y-1
        _draw_sprite(draw,glyphs[agent.diet],px,py)
        if agent.id==world.focus_id:
            draw.rectangle((max(origin_x,px-2),max(origin_y,py-2),min(origin_x+288,px+4),min(origin_y+world_height,py+4)),outline=BLACK)
    draw.rectangle((origin_x, origin_y, origin_x + 288, origin_y + world_height), outline=BLACK)


def _draw_inspector(draw: ImageDraw.ImageDraw, world: World, compact: bool = False) -> None:
    offset = 8 if compact else 0
    left, top, right, bottom = 296, 44 - offset, 395, 198 if compact else 260
    draw.rectangle((left, top, right, bottom), outline=BLACK)
    agent = _selected_agent(world)
    draw_text(draw, (302, 49 - offset), "SPECIMEN")
    if agent is None:
        draw_text(draw, (302, 66 - offset), "NO CULTURE")
        return
    draw.rectangle((309, 55 - offset, 361, 107 - offset), outline=BLACK)
    _draw_sprite(draw, sprite_for(agent), 311, 57 - offset, scale=4)
    draw_text(draw, (302, 113 - offset), f"ID {agent.id:04d}")
    draw_text(draw, (302, 122 - offset), f"LINE {agent.lineage:03d} G{agent.generation:02d}")
    draw_text(draw, (302, 131 - offset), f"NRG {int(agent.energy):03d} A{agent.age:04d}")
    draw_text(draw, (302, 140 - offset), agent.state[:12])
    draw_text(draw,(302,142 if compact else 151),agent.strategy+' / '+agent.stance)
    draw_text(draw,(302,152 if compact else 161),agent.diet+' G'+str(agent.group_id or '-'))
    draw_text(draw,(302,162 if compact else 172),'MUT '+agent.mutation+' I'+str(round(agent.thermal*9)))
    for y,label,value in [(173 if compact else 183,'HP',agent.health),(182 if compact else 194,'EN',agent.energy)]:
        draw_text(draw,(302,y),label)
        draw.rectangle((320,y,385,y+5),outline=BLACK)
        fill_width=int(max(0.,min(100.,value))/100*62)
        if fill_width:draw.rectangle((322,y+1,321+fill_width,y+4),fill=BLACK)
    draw_text(draw,(302,192 if compact else 205),'KILL {} KIDS {}'.format(agent.kills,agent.children))
    if not compact:
        for index,key in enumerate(agent.keys):
            y=218+index*11
            draw_text(draw,(302,y),'K'+str(index+1))
            draw.rectangle((320,y,385,y+4),outline=BLACK)
            width=int(key/255*62)
            if width:draw.rectangle((322,y+1,320+width,y+3),fill=BLACK)


def _draw_footer(draw: ImageDraw.ImageDraw, world: World, compact: bool = False) -> None:
    top, bottom = (203, 239) if compact else (265, 295)
    draw.rectangle((4, top, 395, bottom), outline=BLACK)
    counts=world.recent_counts()
    draw_text(draw,(9,208 if compact else 269),
              'PACKS {} COOP {} HUNTS {} BIRTHS {} MUT {} HOMES {}'.format(len(world.groups()),counts.get('cooperate',0),counts.get('kill',0),counts.get('birth',0),counts.get('mutation',0),len(world.shelters)))
    draw_text(
        draw,
        (9, 218 if compact else 279),
        'GRAZE {} OMNI {} HUNT {} / {}  JEV-HINT {}'.format(
            sum(a.diet=='GRAZER' for a in world.agents.values()),sum(a.diet=='OMNI' for a in world.agents.values()),
            sum(a.diet=='HUNTER' for a in world.agents.values()),
            world.active_event['kind'] if world.active_event else 'CALM',world.jev_hints),
    )
    meaningful=[event for event in world.events if 'CENSUS' not in event and 'HABITAT LOCKS' not in event]
    event = meaningful[-1] if meaningful else (world.events[-1] if world.events else "AWAITING FIRST CULTURE")
    if world.disaster or (world.tick//180)%3!=0:
        event=world_label(world)
    draw_text(draw, (9, 228 if compact else 289), event[-94:])


def render_frame(
    world: World,
    stats: dict[str, Any],
    width: int = 800,
    height: int = 600,
) -> Image.Image:
    logical_width, logical_height = logical_size_for_output(width, height)
    compact = logical_height == 240
    logical = Image.new("1", (logical_width, logical_height), WHITE)
    draw = ImageDraw.Draw(logical)
    _draw_status(draw, stats)
    colonies = getattr(world, "colonies", None)
    draw_text(draw, (5, 20), "NII-7/PETRI" if colonies is None else "NII-7/CELLS", scale=2)
    draw_text(draw, (99, 21), weather_label(world))
    draw_text(draw, (99, 29), "WEATHER MET.NO")
    if colonies is None:
        draw_text(draw, (163, 22), f"EPOCH {world.epoch_name}")
        draw_text(draw, (163, 30), f"CYCLE {world.tick:06d}")
    else:
        cell_render.draw_colony_header(draw, colonies)
    draw_text(draw, (306, 22), f"POP {len(world.agents):03d}/{world.max_agents}")
    draw_text(draw, (306, 30), f"GEN {max((a.generation for a in world.agents.values()), default=0):03d}")
    if colonies is None:
        _draw_world(draw, world, compact)
    _draw_inspector(draw, world, compact)
    if colonies is None:
        _draw_footer(draw, world, compact)
    else:
        latest = cell_render.latest_events(world)
        cell_render.draw_colony_footer(draw, world, compact, latest)

    nearest = Image.Resampling.NEAREST if hasattr(Image, "Resampling") else Image.NEAREST
    if compact:
        scaled = logical.resize((width, height), nearest)
    else:
        scale = max(1, min(width // logical_width, height // logical_height))
        scaled = logical.resize((logical_width * scale, logical_height * scale), nearest)
    output = Image.new("1", (width, height), WHITE)
    offset_x = (width - scaled.width) // 2
    offset_y = (height - scaled.height) // 2
    output.paste(scaled, (offset_x, offset_y))
    if colonies is not None:
        # Compose on the output, where a physical 800x480 panel has exactly
        # three pixels per colony cell in both directions.
        x_scale, y_scale = scaled.width / logical_width, scaled.height / logical_height
        top, bottom = (36, 198) if compact else (44, 260)
        box = (offset_x + round(4 * x_scale), offset_y + round(top * y_scale),
               offset_x + round(292 * x_scale), offset_y + round(bottom * y_scale))
        cell_render.paste_colony_field(output, box, world, latest)
    return output
