"""Command-line entry point for previews and unattended panel operation."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from pathlib import Path
from typing import Sequence

from .display import PNGDisplay, WaveshareDisplay
from .persistence import load_world, save_world
from .director import EventDirector
from .events import start_event
from .disasters import advance_calendar
from .colony_session import advance_round
from .render import render_frame
from .simulation import World
from .system_stats import SystemStats
from .weather import WeatherFeed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NII-7 autonomous artificial life")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--png", type=Path, help="write one preview frame to this PNG")
    output.add_argument("--hardware", action="store_true", help="run on the e-paper panel")
    parser.add_argument("--steps", type=int, default=900, help="simulation steps before PNG output")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--state", type=Path, default=Path(os.getenv("NII7_STATE", "world.json")))
    parser.add_argument(
        "--frame-seconds", type=int, default=int(os.getenv("NII7_FRAME_SECONDS", "10"))
    )
    parser.add_argument(
        "--full-refresh-seconds",
        type=int,
        default=int(os.getenv("NII7_FULL_REFRESH_SECONDS", "21600")),
    )
    parser.add_argument("--epd-module", default=os.getenv("NII7_EPD_MODULE", "epd4in2"))
    parser.add_argument(
        "--refresh-mode",
        choices=("full", "fast", "white-first"),
        default=os.getenv("NII7_REFRESH_MODE", "full"),
    )
    parser.add_argument("--colonies", action="store_true", help="enable the two-week colony edition")
    parser.add_argument("--once", action="store_true", help="show one hardware frame and exit")
    return parser


def _run_png(path: Path, steps: int, seed: int, colonies=False) -> None:
    world = World(seed=seed)
    if colonies:
        advance_round(world, 0)
    for i in range(max(0, steps)):
        if colonies:
            advance_round(world, i)
        world.step()
    stats = SystemStats().snapshot()
    display = PNGDisplay(path)
    display.show(render_frame(world, stats, display.width, display.height))
    print(
        f"CYCLE {world.tick:06d} POP {len(world.agents):03d} "
        f"BIRTHS {world.total_births:06d} PNG {path}",
        flush=True,
    )


def _run_hardware(args: argparse.Namespace) -> None:
    world = load_world(args.state, seed=args.seed, strict=True)
    shared_dir = Path(os.getenv("NII7_SHARED_STATE_DIR", str(Path(args.state).parent)))
    director = EventDirector.from_environment(shared_dir)
    feed = WeatherFeed.from_environment(shared_dir)
    display_options = {"black_prime": True} if os.getenv("NII7_BLACK_PRIME", "0") == "1" else {}
    display = WaveshareDisplay(
        args.epd_module,
        rotate_180=os.getenv("NII7_VFLIP", "0") == "1",
        full_refresh_seconds=args.full_refresh_seconds,
        refresh_mode=args.refresh_mode,
        **display_options,
    )
    stats = SystemStats()
    frame_seconds = max(1, args.frame_seconds)
    backoff = 1
    next_frame = 0.0
    last_director_status = None
    last_weather_status = None

    def stop(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            started = time.monotonic()
            world.weather = feed.poll(time.time())
            weather_status=(world.weather['status'],world.weather['observed_at'])
            if weather_status!=last_weather_status:
                print('WEATHER_STATUS {} temp={:.1f} rain={:.1f} wind={:.1f}'.format(
                    world.weather['status'],world.weather['temperature'],world.weather['rain'],world.weather['wind']),flush=True)
                last_weather_status=weather_status
            now = time.time()
            new_round = advance_round(world, now) if args.colonies or world.colonies is not None else False
            if advance_calendar(world, now) or new_round:
                save_world(world,args.state)
            proposal = director.poll(world)
            if director.hint_count>world.jev_hints:
                world.jev_hints=director.hint_count
                print('JEV_HINT count={} choice={}'.format(world.jev_hints,director.last_choice),flush=True)
            if director.status!=last_director_status:
                print('JEV_STATUS {}'.format(director.status),flush=True)
                last_director_status=director.status
            if proposal:
                start_event(world, proposal, source='JEV')
            world.step()
            if world.tick % 300 == 0:
                save_world(world, args.state)
            if started >= next_frame:
                while True:
                    try:
                        image = render_frame(world, stats.snapshot(), display.width, display.height)
                        refresh_started = time.monotonic()
                        display.show(image)
                        refresh_seconds = time.monotonic() - refresh_started
                        print(
                            f"DISPLAY_OK cycle={world.tick} driver={display.module_name} "
                            f"resolution={display.width}x{display.height} "
                            f"refresh_seconds={refresh_seconds:.1f}",
                            flush=True,
                        )
                        next_frame = time.monotonic() + frame_seconds
                        backoff = 1
                        break
                    except Exception as error:
                        print(f"display retry in {backoff}s: {error}", file=sys.stderr, flush=True)
                        time.sleep(backoff)
                        backoff = min(60, backoff * 2)
            if args.once:
                break
            time.sleep(max(0.0, 1.0 - (time.monotonic() - started)))
    except KeyboardInterrupt:
        pass
    finally:
        director.close()
        feed.close()
        try:
            save_world(world, args.state)
        finally:
            try:
                display.sleep()
            except Exception as error:
                print(f"display sleep failed: {error}", file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.png is not None:
        _run_png(args.png, args.steps, args.seed, args.colonies)
    else:
        _run_hardware(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
