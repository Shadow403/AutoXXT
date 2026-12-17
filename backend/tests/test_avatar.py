"""学习通头像解析测试。"""
from app.services.chaoxing import extract_avatar_url


def test_extract_avatar_from_profile_html() -> None:
    html = '<img class="icon-head" src="https://photo.chaoxing.com/p/900000001_80"><img class="head-img" src="https://photo.chaoxing.com/p/900000001_80">'
    assert extract_avatar_url(html, "900000001") == "https://photo.chaoxing.com/p/900000001_80"


def test_extract_avatar_protocol_relative_and_fallback() -> None:
    assert extract_avatar_url('<img class="head-img" src="//photo.chaoxing.com/p/123_80">', "123") == "https://photo.chaoxing.com/p/123_80"
    assert extract_avatar_url("<html></html>", "123") == "https://photo.chaoxing.com/p/123_100"
    assert extract_avatar_url("<html></html>") == ""
