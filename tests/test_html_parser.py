from nba_sheet.services.html_parser import parse_html


def test_parse_html_returns_soup() -> None:
    soup = parse_html("<div><span>Hi</span></div>")
    assert soup.find("span").text == "Hi"
