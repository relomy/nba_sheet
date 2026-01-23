import re

from bs4 import BeautifulSoup


class FlabsCloudfrontResolver:
    CLOUDFRONT_PATTERN = re.compile(r"//([a-zA-Z0-9\-]+\.cloudfront\.net)/")

    def __init__(self, session, logger):
        self.session = session
        self.logger = logger

    def resolve(self) -> str:
        """
        Fetches the FantasyLabs NBA Models page and extracts the CloudFront root domain
        from the <link> stylesheet reference.
        """
        url = "https://www.fantasylabs.com/nba/player-models/"
        self.logger.info("Requesting player models page to detect CloudFront domain…")

        resp = self.session.get(url, timeout=10)
        resp.raise_for_status()

        html = resp.text
        soup = BeautifulSoup(html, "html.parser")

        # Find <link> tags with hrefs containing cloudfront
        for link in soup.find_all("link", href=True):
            href = link.get("href") or ""
            match = self.CLOUDFRONT_PATTERN.search(str(href))
            if match:
                domain = match.group(1)
                cloudfront_root = f"https://{domain}"
                self.logger.info(f"Detected CloudFront domain: {cloudfront_root}")
                return cloudfront_root

        raise RuntimeError("CloudFront domain not found in FantasyLabs HTML.")
