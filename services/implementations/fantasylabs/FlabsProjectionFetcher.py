# services/implementations/fantasylabs/FlabsProjectionFetcher.py


class FlabsProjectionFetcher:
    def __init__(self, session, logger, cloudfront_resolver, metadata_service):
        self.session = session
        self.logger = logger
        self.cloudfront_resolver = cloudfront_resolver
        self.metadata_service = metadata_service

    def fetch(self):
        metadata = self.metadata_service.fetch()
        path = metadata["path"]

        cloudfront_root = self.cloudfront_resolver.resolve()

        # Build final URL
        url = f"{cloudfront_root}/{path}"
        self.logger.info(f"Downloading projections from: {url}")

        resp = self.session.get(url, timeout=10)
        resp.raise_for_status()

        json_data = resp.json()
        return json_data, metadata
