import requests

DEFAULT_HEADERS = {
    "Accept": "*/*",
    "Accept-Encoding": "gzip, deflate, sdch",
    "Accept-Language": "en-US,en;q=0.8",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "Pragma": "no-cache",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_10_5) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/48.0.2564.97 Safari/537.36"
    ),
}


def get_html(endpoint, headers=None):
    headers = headers or DEFAULT_HEADERS
    response = requests.get(endpoint, headers=headers, timeout=30)
    if response.status_code != 200:
        raise Exception(f"Requests status != 200. It is: {response.status_code}")
    return response.text
