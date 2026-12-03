# Source: pcyamzguy12138/weintek-hmi-mcp
"""Public single-channel UINT16 sampling definitions decoded from runtime bytes."""
import re

if __package__:
    from .runtime_records import block, number, text, unique, binding
else:
    from runtime_records import block, number, text, unique, binding

COMMENT = b"object-comment-restore-table"
HISTORY = b"DATA_LOG\0\0\x01"
CHANNEL = bytes.fromhex("020020010000000100040000000000000000")


def decode(data, devs):
    at = unique(data, COMMENT)
    if number(data, at - 2) != len(COMMENT):
        raise ValueError("unsupported sampling-name table framing")
    pos = at + len(COMMENT)
    count = number(data, pos + 8, "I")
    if count > 8 or number(data, pos + 4, "I") != 0:
        raise ValueError("unsupported public sampling-name table")
    pos, names = pos + 12, []
    for index in range(count):
        if number(data, pos) != index:
            raise ValueError("sampling-name IDs are not sequential")
        value, pos = text(data, pos + 2)
        names.append(value)
    if len(set(names)) != count:
        raise ValueError("duplicate sampling names")
    pos = unique(data, HISTORY) + len(HISTORY)
    if number(data, pos) != count:
        raise ValueError("sampling-name and history counts disagree")
    pos, history = pos + 2, []
    for index in range(count):
        if number(data, pos) != index + 1:
            raise ValueError("history IDs are not sequential")
        code, size = block(data, pos + 2, 2)
        if not 1 <= size <= 63:
            raise ValueError("unsupported history-file length")
        name = block(data, pos + 4, size).decode("ascii")
        if not re.fullmatch(r"[A-Za-z0-9_ -]+", name):
            raise ValueError("unsupported history-file name")
        history.append(dict(historyId=index + 1, historyFile=name, storageCode=code))
        pos += 4 + size
    candidates = []
    marker = b"DL\x6e\0\0\0\0"
    for match in re.finditer(re.escape(marker), data):
        start = match.start()
        if (not count or start < 19 or data[start - 19:start - 17] != b"ES"
                or number(data, start - 17) != 17):
            continue
        groups = []
        try:
            for index in range(count):
                at = start + index * 112
                r = block(data, at, 112)
                if r[:7] != marker or r[82:85] != b"\x02\x01\0" or r[94:] != CHANNEL:
                    raise ValueError("unsupported single-channel sampling descriptor")
                period = number(r, 74, "I")
                if period not in {*range(100, 1000, 100), *range(1000, 10000, 1000)}:
                    raise ValueError("unsupported sampling period")
                groups.append(dict(index=index + 1, name=names[index], **binding(r, 7, devs),
                                   periodMs=period, dataType="UINT16", channelCount=1,
                                   recordOffset=at, recordBytes=112, **history[index],
                                   unsupportedFields=["retention days", "channel display label",
                                                      "sampling timing/persistence"]))
            if data[start + count * 112:start + count * 112 + 2] in (b"EL", b"RC"):
                candidates.append(groups)
        except ValueError:
            continue
    if count and len(candidates) != 1:
        raise ValueError("supported sampling DL table is missing or ambiguous")
    if not count and marker in data:
        raise ValueError("zero-group metadata conflicts with a DL record")
    return candidates[0] if count else []
