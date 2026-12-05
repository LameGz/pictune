# GlassMeter film simulations

The 30 original 33³ sRGB film simulations are by **GlassMeter by Glass Works**
(TrondW), distributed under [CC BY 4.0](LICENSE.txt).

- Project: https://github.com/TrondW/glassmeter-film-looks
- Original LUTs: https://github.com/TrondW/glassmeter-film-looks/tree/main/luts/cube-srgb-33
- Creator: https://glass-works.ai

PicTune quantized the original samples to 12-bit fixed point and converted them
to gzip-compressed PLUT v1 (16-bit red-axis deltas, two byte planes). It averages
minor ASCII rounding differences between channels in the monochrome sources
before quantizing. The catalog adds localized display names and scene tags.
Film names are their owners' trademarks.

## SpektraLab print simulations

PicTune adapted two spektrafilm negative/print pairs by Andrea Volpato using
the SpektraLab renderer by JamesQiu2005 and contributors. Both derived LUTs
are licensed under CC BY-SA 4.0. [Source and modifications](CHANGELOG.txt) ·
[Original licence](SPEKTRAFILM_LICENSE.txt)
