def text(value, label):
    if (not isinstance(value, str) or not value.strip() or len(value) > 254
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError(f'{label} must be nonempty text without control characters.')
    return value.strip()
