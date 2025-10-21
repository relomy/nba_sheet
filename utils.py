def to_float(val, default=0.0):
    if val is None:
        return default
    s = str(val).strip()
    if s in ("", "-", "—", "NA", "N/A", "null", "None"):
        return default
    # strip currency, commas
    s = s.replace("$", "").replace(",", "")
    # handle percents like "12.3%"
    if s.endswith("%"):
        try:
            return float(s[:-1]) / 100.0
        except ValueError:
            return default
    try:
        return float(s)
    except ValueError:
        return default


def to_int(val, default=0):
    if val is None:
        return default
    s = str(val).strip()
    if s in ("", "-", "—", "NA", "N/A", "null", "None"):
        return default
    s = s.replace("$", "").replace(",", "")
    try:
        # Some feeds give "7200.0" – cast via float first, then int
        return int(float(s))
    except ValueError:
        return default
