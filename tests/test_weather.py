from app.weather import (
    WMO_CODES_CN,
    aqi_to_level,
    build_suggestion,
    deg_to_wind_dir,
    is_severe_weather,
    weather_code_to_cn,
    weather_code_to_icon,
)


def test_weather_code_to_cn():
    assert weather_code_to_cn(0) == "晴朗"
    assert weather_code_to_cn(95) == "雷暴"
    assert weather_code_to_cn(999) == "未知"


def test_weather_code_to_icon():
    assert weather_code_to_icon(0) == "☀️"
    assert weather_code_to_icon(95) == "⛈️"
    assert weather_code_to_icon(999) == "🌅"


def test_aqi_to_level():
    icon, label = aqi_to_level(10)
    assert label == "优"
    icon, label = aqi_to_level(50)
    assert label == "中等"
    icon, label = aqi_to_level(200)
    assert label == "极差"


def test_is_severe_weather():
    assert is_severe_weather(95) is True
    assert is_severe_weather(96) is True
    assert is_severe_weather(99) is True
    assert is_severe_weather(0) is False
    assert is_severe_weather(61) is False


def test_deg_to_wind_dir():
    assert deg_to_wind_dir(0) == "北"
    assert deg_to_wind_dir(90) == "东"
    assert deg_to_wind_dir(180) == "南"
    assert deg_to_wind_dir(270) == "西"


def test_build_suggestion_hot():
    result = build_suggestion(35, 0)
    texts = [s["text"] for s in result]
    assert any("高温" in t for t in texts)


def test_build_suggestion_rainy():
    result = build_suggestion(25, 61)
    texts = [s["text"] for s in result]
    assert any("带伞" in t for t in texts)


def test_build_suggestion_cold():
    result = build_suggestion(-5, 0)
    texts = [s["text"] for s in result]
    assert any("严寒" in t or "厚外套" in t for t in texts)


def test_build_suggestion_uv():
    result = build_suggestion(25, 0, uv_index=7)
    texts = [s["text"] for s in result]
    assert any("防晒" in t for t in texts)


def test_all_wmo_codes_have_cn():
    for code in WMO_CODES_CN:
        assert weather_code_to_cn(code) != "未知"
