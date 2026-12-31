"""
Manage the display of a SlimProto based player.

Provides support for rendering text using local truetype fonts.

Copyright 2010 Doug Winter
https://github.com/winjer/squeal/blob/master/src/squeal/player/display.py
"""

from __future__ import annotations

import asyncio
import os
import struct
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from .models import VisualisationType
from .vfd import render_vfd
from .visualisation import (
    NoVisualisation,
    SpectrumAnalyser,
    SpectrumAnalyserESP32,
    VUMeter,
    VUMeterESP32,
    WaveForm,
)

if TYPE_CHECKING:
    from .client import SlimClient

FONTDIR = os.path.join(os.path.dirname(__file__), "font")  # noqa: PTH120, PTH118
AVAILABLE_FONTS = [f[: -len(".ttf")] for f in os.listdir(FONTDIR) if f.endswith(".ttf")]  # noqa: PTH208

# ruff: noqa: FBT001,FBT002


class Font:
    """Representation of a font for Slimproto displays."""

    def __init__(self, name: str) -> None:
        """Initiatlzie Font."""
        self.filename = os.path.join(FONTDIR, name + ".ttf")  # noqa: PTH118
        self.cache: dict[int, ImageFont.FreeTypeFont] = {}

    def render(
        self,
        text: str,
        size: int = 15,
        linewidth: int = 320,
        lineheight: int = 0,
    ) -> Image:
        """Return a PIL image with this string rendered into it."""
        if size not in self.cache:
            self.cache[size] = ImageFont.truetype(self.filename, size)
        font: ImageFont.FreeTypeFont = self.cache[size]
        bbox = font.getbbox(text)
        height = lineheight or abs(bbox[1] - bbox[3]) + 2
        im = Image.new("1", (linewidth, height))
        draw = ImageDraw.Draw(im)
        draw.text((0, 0), text, font=font, fill=255)
        return im


class SlimProtoDisplay:
    """Representation of a Slimproto display."""

    disabled: bool = False
    native_scroll: bool = False
    font_dir: str | None = None
    _reserved: int = 0
    _last_reserved: int = 0
    _last_progress: tuple[int, int] | None = None
    _scrolling: bool = False
    height: int = 32
    last_brightness: int = -1
    last_line_one: str = ""
    last_line_two: str = ""
    last_fullscreen_line: str = ""

    class Transition:
        """Model for a Transition."""

        clear = "c"
        push_left = "r"
        push_right = "l"
        push_up = "u"
        push_down = "d"
        bump_left = "L"
        bump_right = "R"
        bump_down = "U"
        bump_up = "D"

    class AnimateState:
        """Model for a AnimateState."""

        none = 0
        client = 1
        scheduled = 2
        server_brief = 5
        clear_scroll = 6

    class ScrollState:
        """Model for a ScrollState."""

        none = 0
        server_normal = 1
        server_ticker = 2

    def __init__(
        self,
        player: SlimClient,
        width: int = 128,
        visualisation_type: VisualisationType = VisualisationType.SPECTRUM_ANALYZER,
    ) -> None:
        """Initialize."""
        self.player = player
        self.width = width
        self.visualisation_type = visualisation_type
        # NOTE: height can only be 32, its not adjustable
        self.image = Image.new("1", (width, 32))
        self.fonts: dict[str, Font] = {}
        for f in AVAILABLE_FONTS:
            self.fonts[f] = Font(f)

    async def clear(self) -> None:
        """Clear the display."""
        self.image = Image.new("1", (self.width, 32))
        self._scrolling = False
        self.last_line_one = self.last_line_two = self.last_fullscreen_line = ""
        await self._render_display()

    async def show_volume(self, level: int) -> None:
        """Display a numeric level with a proportional bar on the second line."""
        self._scrolling = False
        label = f"Volume: {level}"
        frame = await asyncio.to_thread(
            render_vfd, self.width, label, "", "", font_dir=self.font_dir
        )
        if frame is None:
            await self.set_lines("Volume", str(level))
            return
        self.image = frame[0]
        self.last_line_one = self.last_line_two = self.last_fullscreen_line = ""
        draw = ImageDraw.Draw(self.image)
        draw.rectangle((0, 15, self.width - 1, 29), outline=255)
        filled = round((self.width - 6) * level / 100)
        if filled > 0:
            draw.rectangle((3, 18, 2 + filled, 26), fill=255)
        await self._render_display()

    async def set_lines(
        self,
        line_one: str = "",
        line_two: str = "",
        fullscreen: str = "",
        *,
        progress: tuple[int, int] | None = None,
    ) -> None:
        """Set (predefined) text lines on display."""
        content = (line_one, line_two, fullscreen)
        same_content = (
            self._last_reserved == self._reserved
            and self.image.width == self.width
            and content
            == (
                self.last_line_one,
                self.last_line_two,
                self.last_fullscreen_line,
            )
        )
        if same_content and self._last_progress == progress:
            return
        image = None
        scrolling = None
        vfd = self.player.device_type in ("boom", "squeezebox2")
        if vfd:
            frame = await asyncio.to_thread(
                render_vfd,
                self.width,
                *content,
                scroll=self.native_scroll,
                viewport=self.width - self._reserved,
                font_dir=self.font_dir,
                progress=progress,
            )
            if frame:
                image, scrolling = frame
        if image is None:
            font = self.fonts["DejaVu-Sans-Condensed-Bold"]
            image = Image.new("1", (self.width, 32))
            if fullscreen:
                if vfd and ":" in fullscreen:
                    size = 26 if line_one else 36
                    clock = font.render(fullscreen, size, self.width, 48)
                    clock = clock.crop(clock.getbbox())
                    top = 0 if line_one else (32 - clock.height) // 2
                    image.paste(clock, ((self.width - clock.width) // 2, top))
                    if line_one:
                        date = self.fonts["DejaVu-Sans"].render(
                            line_one, 10, self.width, 14
                        )
                        date = date.crop(date.getbbox())
                        image.paste(
                            date, ((self.width - date.width) // 2, 32 - date.height)
                        )
                else:
                    image = font.render(fullscreen, 22, self.width, 32)
            else:
                image.paste(
                    self.fonts["DejaVu-Sans"].render(line_one, 11, self.width, 14)
                )
                size = 16 if vfd or len(line_two) <= self.width / 8 else 12
                image.paste(font.render(line_two, size, self.width, 18), (0, 14))
        self.image = image
        self._last_progress = progress
        self._last_reserved = self._reserved
        self.last_line_one, self.last_line_two, self.last_fullscreen_line = content
        if scrolling is not None:
            if self._scrolling and same_content:
                await self._scroll_background()
            else:
                await self._scroll_title(scrolling)
            self._scrolling = True
            return
        self._scrolling = False
        await self._render_display()

    async def _scroll_title(self, title: Image.Image) -> None:
        """Send LMS's wrapped title strip, then the background that starts motion."""
        width = self.image.width
        strip = title.transpose(Image.Transpose.TRANSPOSE).tobytes()
        # The firmware accepts ten screen widths, including one repeated viewport.
        # LMS pads with 40 columns and aligns the wrap to a two-pixel step.
        end = min(title.width + 42 - title.width % 2, width * 9)
        data = strip[: end * 4].ljust(end * 4, b"\0") + strip[: width * 4]
        pause = 1500 if self.player.device_type == "boom" else 3600
        header = struct.pack("!BBIIHHH", 1, 1, pause, 33, 2, 0, end)
        for offset in range(0, len(data), 1280):
            chunk = struct.pack("!H", offset) + data[offset : offset + 1280]
            await self.player.send_frame(b"grfs", header + chunk)
        await self._scroll_background()

    async def _scroll_background(self) -> None:
        """Refresh the fixed row without resetting the firmware's scroll position."""
        width = self.image.width
        background = self.image.transpose(Image.Transpose.TRANSPOSE).tobytes()
        await self.player.send_frame(
            b"grfg", struct.pack("!HH", 1, width - self._reserved) + background
        )

    async def _render_display(
        self,
        transition: str = Transition.clear,
        offset: int = 0,
        param: int = 0,
    ) -> None:
        """Render display and send it to the player."""
        # grfe stores columns left to right, top pixel in the most significant bit.
        bitmap = self.image.transpose(Image.Transpose.TRANSPOSE).tobytes()
        data = struct.pack("!Hcb", offset, transition.encode(), param) + bitmap
        await self.player.send_frame(b"grfe", data)

    async def set_brightness(self, brightness: int) -> None:
        """Set brightness of display."""
        brightness = max(brightness, 0)
        boom = self.player.device_type == "boom"
        brightness = min(brightness, 6 if boom else 4)
        if self.last_brightness == brightness:
            return
        # Boom automatic brightness: (21 - sensitivity) in high byte, minimum in low.
        value = 0x0B02 if brightness == 6 else brightness
        if self.player.device_type == "squeezebox2":
            value = (65535, 0, 1, 3, 4)[brightness]
        await self.player.send_frame(b"grfb", struct.pack("!H", value))
        self.last_brightness = brightness

    async def set_visualization(self, show: bool = True) -> None:
        """Show visualization."""
        esp32 = self.player.device_type == "squeezeesp32"
        self._reserved = 0
        if show:
            if self.visualisation_type == VisualisationType.SPECTRUM_ANALYZER and esp32:
                data = SpectrumAnalyserESP32(width=self.width).pack()
            elif self.visualisation_type == VisualisationType.VU_METER_ANALOG and esp32:
                data = VUMeterESP32(VUMeter.Style.analog, self.width).pack()
            elif (
                self.visualisation_type == VisualisationType.VU_METER_DIGITAL and esp32
            ):
                data = VUMeterESP32(VUMeter.Style.digital, self.width).pack()
            elif self.player.device_type in ("boom", "squeezebox2"):
                data = self._vfd_visualization()
            elif self.visualisation_type == VisualisationType.SPECTRUM_ANALYZER:
                data = SpectrumAnalyser().pack()
            elif self.visualisation_type == VisualisationType.VU_METER_ANALOG:
                data = VUMeter(VUMeter.Style.analog).pack()
            elif self.visualisation_type == VisualisationType.VU_METER_DIGITAL:
                data = VUMeter(VUMeter.Style.digital).pack()
            elif self.visualisation_type == VisualisationType.WAVEFORM:
                data = WaveForm().pack()
            else:
                data = NoVisualisation().pack()
            await self.player.send_frame(b"visu", data)
        else:
            # disable visualization
            await self.player.send_frame(b"visu", NoVisualisation().pack())

    def _vfd_visualization(self) -> bytes:
        """Build LMS Boom and Squeezebox2 visualization layouts."""
        boom = self.player.device_type == "boom"
        if self.visualisation_type == VisualisationType.SPECTRUM_ANALYZER:
            size = 80 if boom else 160
            bar = 3 if boom else 4
            return SpectrumAnalyser(
                left=SpectrumAnalyser.SpectrumChannel(
                    0, size, bar_width=bar, cap_grey=1
                ),
                right=SpectrumAnalyser.SpectrumChannel(
                    81 if boom else 160,
                    size,
                    orientation=SpectrumAnalyser.SpectrumChannel.Orientation.rtl,
                    bar_width=bar,
                    cap_grey=1,
                ),
            ).pack()
        if self.visualisation_type == VisualisationType.SPECTRUM_SMALL:
            self._reserved = 15 if boom else 42
            return SpectrumAnalyser(
                channels=SpectrumAnalyser.Channels.mono,
                bandwidth=SpectrumAnalyser.Bandwidth.low,
                left=SpectrumAnalyser.SpectrumChannel(
                    146 if boom else 280,
                    16 if boom else 40,
                    bar_width=2 if boom else 4,
                    bar_space=0 if boom else 1,
                    clipping=0,
                ),
            ).pack()
        if self.visualisation_type == VisualisationType.VU_METER_DIGITAL:
            self._reserved = 15 if boom else 42
            size = 6 if boom else 18
            return VUMeter(
                VUMeter.Style.digital,
                left=VUMeter.VUMeterChannel(146 if boom else 280, size),
                right=VUMeter.VUMeterChannel(154 if boom else 302, size),
            ).pack()
        if not boom and self.visualisation_type == VisualisationType.VU_METER_ANALOG:
            return VUMeter(VUMeter.Style.analog).pack()
        if self.visualisation_type == VisualisationType.WAVEFORM:
            return WaveForm().pack()
        return NoVisualisation().pack()
