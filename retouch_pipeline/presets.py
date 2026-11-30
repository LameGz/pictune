from dataclasses import dataclass


@dataclass(frozen=True)
class Style:
    name: str
    description: str
    exposure: float
    warmth: float
    contrast: float
    color: float
    light: float


STYLES = {
    "smart_natural": Style("智能自然", "好气色，刚刚好的光", .08, .02, .04, .03, .055),
    "cinematic_landscape": Style("通透电影风光", "远山清晰，天空深蓝", -.02, -.13, .17, .12, .15),
    "fresh_portrait": Style("清透自然人像", "柔亮肤色，细节清晰", .23, .09, -.035, -.025, .045),
    "editorial_portrait": Style("杂志质感人像", "柔和侧光，深色暗部", -.03, -.08, .19, -.12, .19),
    "film_warm": Style("温柔胶片暖调", "柔和暗部，金色高光", .06, .46, -.12, -.09, .08),
    "commercial_noir": Style("高级商业暗调", "侧光勾勒，深邃有型", -.17, -.06, .20, -.07, .24),
}
