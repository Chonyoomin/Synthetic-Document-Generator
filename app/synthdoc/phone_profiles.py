from typing import Literal

from pydantic import BaseModel, ConfigDict


PHONE_CATEGORIES = frozenset({'messaging', 'social_media', 'video_platform', 'video_comments', 'forum', 'customer_service', 'blog'})
ProfileName = Literal['iphone_island', 'iphone_notch', 'android_gesture', 'android_three_button']


class Geometry(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)
    x: int
    y: int
    width: int
    height: int


class SafeArea(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)
    top: int
    bottom: int
    left: int = 0
    right: int = 0


class PhoneDevice(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)
    profile: ProfileName
    profile_version: Literal[1] = 1
    os_family: Literal['ios', 'android']
    width: int
    height: int
    raster_scale: Literal[3] = 3
    safe_area: SafeArea
    cutout_shape: Literal['pill', 'notch', 'circle']
    cutout: Geometry
    status_style: Literal['ios', 'android']
    navigation_style: Literal['home_indicator', 'gesture', 'three_button']
    icon_bounds: dict[str, Geometry]


def phone_device(name='iphone_island'):
    profiles = {
        'iphone_island': ('ios', 393, 852, 59, 34, 'pill', (134, 11, 125, 37), 'home_indicator'),
        'iphone_notch': ('ios', 390, 844, 47, 34, 'notch', (114, 0, 162, 32), 'home_indicator'),
        'android_gesture': ('android', 360, 800, 28, 24, 'circle', (173, 7, 14, 14), 'gesture'),
        'android_three_button': ('android', 360, 800, 28, 48, 'circle', (173, 7, 14, 14), 'three_button'),
    }
    if name not in profiles:
        raise ValueError('Unknown phone device profile; choose iphone_island, iphone_notch, android_gesture or android_three_button')
    family, width, height, top, bottom, shape, cutout, navigation = profiles[name]
    y = 21 if name == 'iphone_island' else 18 if family == 'ios' else 7
    icons = {'time': (24 if family == 'ios' else 20, y - 2, 54, 18),
             'cellular': (width - 91, y, 18, 14), 'wifi': (width - 67, y, 18, 14),
             'battery': (width - 43, y, 25, 14)}
    return PhoneDevice(profile=name, os_family=family, width=width, height=height,
                       safe_area=SafeArea(top=top, bottom=bottom), cutout_shape=shape,
                       cutout=Geometry(**dict(zip(('x', 'y', 'width', 'height'), cutout))),
                       status_style=family, navigation_style=navigation,
                       icon_bounds={key: Geometry(**dict(zip(('x', 'y', 'width', 'height'), value))) for key, value in icons.items()})


def materialize_request_version(data, compatibility=False):
    from .forum_routing import materialize_forum_route
    from .ai_chatbot import default_ai_chatbot_request
    data = default_ai_chatbot_request(data)
    data = materialize_forum_route(data)
    visual = data.get('visual_parameters') or {}
    visual = dict(visual) if isinstance(visual, dict) else visual.model_dump(exclude_none=True)
    mobile_image = (data.get('category') in PHONE_CATEGORIES and visual.get('surface', 'mobile') == 'mobile'
                    and any(value in {'png','html'} for value in (data.get('output_formats') or ['png'])))
    if compatibility:
        if mobile_image:
            raise ValueError('Mobile screenshots require phone capture; use normal generate')
        if data.get('request_version', 1) != 1:
            raise ValueError('Compatibility commands support request_version: 1 only; use normal generate for version-2 phone requests')
        data.setdefault('request_version', 1)
    elif mobile_image:
        data['request_version'] = 2
        if 'width' in visual or 'height' in visual:
            profile = visual.get('device_profile')
            dimensions = (visual.get('width'), visual.get('height'))
            if profile is None:
                profile = {(393, 852): 'iphone_island', (390, 844): 'iphone_notch',
                           (360, 800): 'android_gesture'}.get(dimensions)
            if profile is None:
                raise ValueError('Mobile screenshot dimensions must match a phone profile; select device_profile')
            visual['device_profile'] = profile
            data['visual_parameters'] = visual
    else:
        data.setdefault('request_version', 1)
    return data
