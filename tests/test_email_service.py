from app.email_service import _aqi_html


def test_aqi_html_with_data():
    data = {"icon": "🟢", "level": "优", "aqi": 15}
    result = _aqi_html(data)
    assert "🟢" in result
    assert "优" in result
    assert "15" in result


def test_aqi_html_none():
    assert _aqi_html(None) == "无数据"


def test_aqi_html_empty():
    assert _aqi_html({}) == "无数据"
