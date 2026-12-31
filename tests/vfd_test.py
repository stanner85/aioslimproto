"""Regression checks for 32-row SlimProto hardware."""

import struct
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image
import pytest

from aioslimproto.display import SlimProtoDisplay
from aioslimproto.models import VisualisationType
from aioslimproto.visualisation import SpectrumAnalyser, VUMeter


@pytest.mark.asyncio
async def test_progress_does_not_restart_firmware_scroll() -> None:
    """The changing time overlay only needs a background frame."""
    client = Mock(device_type="squeezebox2", send_frame=AsyncMock())
    display = SlimProtoDisplay(client, 320, VisualisationType.VU_METER_DIGITAL)
    display.native_scroll = True
    await display.set_visualization()
    frame = Image.new("1", (320, 32)), Image.new("1", (400, 32))
    with patch("aioslimproto.display.render_vfd", return_value=frame):
        await display.set_lines("Artist", "Song", progress=(1, 60))
        assert client.send_frame.await_args.args[0] == b"grfg"
        client.send_frame.reset_mock()
        await display.set_lines("Artist", "Song", progress=(2, 60))
        await display.set_lines("Artist", "Song", progress=(2, 60))
        client.send_frame.assert_awaited_once_with(
            b"grfg", struct.pack("!HH", 1, 278) + bytes(1280)
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("model", "width", "visible"), [("boom", 160, 145), ("squeezebox2", 320, 278)]
)
async def test_visualizer_viewport(model: str, width: int, visible: int) -> None:
    """Small meters leave a margin; menus use the entire screen."""
    client = Mock(device_type=model, send_frame=AsyncMock())
    display = SlimProtoDisplay(client, width, VisualisationType.SPECTRUM_SMALL)
    await display.set_visualization()
    packet = client.send_frame.await_args.args[1]
    assert packet[:2] == bytes([2, 11])
    await display._scroll_title(Image.new("1", (500, 32)))  # noqa: SLF001
    assert client.send_frame.await_args.args[1][:4] == struct.pack("!HH", 1, visible)
    await display.set_visualization(show=False)
    await display._scroll_title(Image.new("1", (500, 32)))  # noqa: SLF001
    assert client.send_frame.await_args.args[1][:4] == struct.pack("!HH", 1, width)


@pytest.mark.asyncio
async def test_native_scroll() -> None:
    """LMS grfs offsets are bytes, while viewport and wrap lengths are columns."""
    client = Mock(device_type="boom", send_frame=AsyncMock())
    display = SlimProtoDisplay(client, 160)
    title = Image.new("1", (361, 32), 255)
    await display._scroll_title(title)  # noqa: SLF001
    first, second, background = client.send_frame.await_args_list
    assert first.args[0] == second.args[0] == b"grfs"
    assert first.args[1][:18] == struct.pack("!BBIIHHHH", 1, 1, 1500, 33, 2, 0, 402, 0)
    assert second.args[1][16:18] == struct.pack("!H", 1280)
    assert first.args[1][18:] + second.args[1][18:] == (
        b"\xff" * (361 * 4) + bytes(41 * 4) + b"\xff" * 640
    )
    assert background.args == (b"grfg", struct.pack("!HH", 1, 160) + bytes(640))


@pytest.mark.asyncio
async def test_boom_frame() -> None:
    """Keep top and bottom pixels in their correct wire positions."""
    client = Mock(device_type="boom", send_frame=AsyncMock())
    display = SlimProtoDisplay(client, 160)
    await display.set_brightness(6)
    client.send_frame.assert_awaited_once_with(b"grfb", b"\x0b\x02")
    display.image.putpixel((0, 0), 255)
    display.image.putpixel((159, 31), 255)
    await display._render_display()  # noqa: SLF001
    client.send_frame.assert_awaited_with(
        b"grfe", b"\0\0c\0\x80" + bytes(638) + b"\x01"
    )


@pytest.mark.asyncio
async def test_redraw_after_clear_and_resize(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cached minute must redraw after a clear or resolution change."""
    monkeypatch.delenv("SLIMPROTO_FONT_DIR", raising=False)
    client = Mock(device_type="boom", send_frame=AsyncMock())
    display = SlimProtoDisplay(client, 160)
    await display.set_lines(fullscreen="18:34")
    await display.set_lines(fullscreen="18:34")
    assert client.send_frame.await_count == 1
    await display.clear()
    await display.set_lines(fullscreen="18:34")
    assert display.image.getbbox() is not None
    display.width = 320
    await display.set_lines(fullscreen="18:34")
    assert display.image.getbbox() is not None
    assert len(client.send_frame.call_args.args[1]) == 1284


@pytest.mark.parametrize("channels", [0, 1])
def test_visualizer_lengths(channels: int) -> None:
    """The visu length counts 32-bit parameters after the two-byte header."""
    for effect in (VUMeter(channels=channels), SpectrumAnalyser(channels=channels)):
        frame = effect.pack()
        assert len(frame) == 2 + 4 * frame[1]
