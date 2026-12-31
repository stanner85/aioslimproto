aioslimproto
==================================

[![pypi_badge](https://img.shields.io/pypi/v/aioslimproto.svg)](https://pypi.python.org/pypi/aioslimproto)

**AIOSlimProto**


SLIMProto implementation in async python allows you to control squeezebox players (and compatibles).

Requires Python 3.11+ and uses asyncio.

### Kezzsim classic display branch

`ma-squeezelite-browse` extends Jeff Lawrence's fork with Boom and Squeezebox2/Classic
VFD output, front-panel input, native scrolling and visualization packets. Pair it with
[Kezzsim/server](https://github.com/Kezzsim/server/tree/dev-squeezelite-browse).

Hosts can pass `font_dir` to `SlimClient.configure_display` after fetching fonts, or
set `SLIMPROTO_FONT_DIR`. The directory uses LMS `standard[_n].1.font.bmp`,
`standard[_n].2.font.bmp` and `full[_n].2.font.bmp` (the `_n` suffix is for the Boom)
and `NotoSansCJKjp-Regular.otf`. Font files are external. The library makes no network
requests for them. Without these assets it uses bundled DejaVu. `SLIMPROTO_CLOCK_FORMAT=12h`
selects a twelve-hour clock, otherwise the clock uses 24-hour time in the host timezone.

For simple usage examples, see the example script in the scripts folder.


For a full reference implementation, see [Home Assistant](https://github.com/home-assistant/core/tree/dev/homeassistant/components/slimproto) and [Music Assistant](https://github.com/music-assistant/server/tree/main/music_assistant/providers/squeezelite)
