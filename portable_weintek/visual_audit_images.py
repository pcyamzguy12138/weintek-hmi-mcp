# Source: pcyamzguy12138/weintek-hmi-mcp
"""Compare two supplied PNGs and optionally export visual differences."""
if __package__:
    from .visual_audits import _path, _sha, _destination, _finish
else:
    from visual_audits import _path, _sha, _destination, _finish


def run(args):
    from PIL import Image, ImageChops, ImageDraw, ImageStat

    first, second = _path(args["first"]), _path(args["second"])
    montage = args.get("montage", True)
    if type(montage) is not bool:
        raise ValueError("montage must be a boolean")
    hashes = [_sha(first), _sha(second)]
    with Image.open(first) as a, Image.open(second) as b:
        if a.format != "PNG" or b.format != "PNG":
            raise ValueError("Image audit accepts PNG screenshots only")
        if a.size != b.size:
            raise ValueError("Screenshot sizes differ; no automatic resize/alignment is performed")
        if not 0 < a.width * a.height <= 16_000_000:
            raise ValueError("Screenshot exceeds the 16-million-pixel comparison limit")
        baseline, current = a.convert("RGB"), b.convert("RGB")
    diff = ImageChops.difference(baseline, current)
    red, green, blue = diff.split()
    any_channel = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    total = baseline.width * baseline.height
    changed = total - any_channel.histogram()[0]
    # Same visible-change threshold as the established screenshot comparator.
    visible = total - sum(diff.convert("L").histogram()[:6])
    bbox = diff.getbbox()
    result = dict(ok=True, mode="images", first=str(first), second=str(second),
                  inputSha256=hashes, size=list(baseline.size), comparisonSpace="RGB; alpha ignored",
                  identical=changed == 0, changedPixels=changed, changedFraction=changed / total,
                  visibleChangedPixels=visible, visibleChangedFraction=visible / total,
                  visibleGrayThreshold=6, changeBounds=list(bbox) if bbox else None,
                  meanAbsoluteDifference=sum(ImageStat.Stat(diff).mean) / 3,
                  semanticEquivalenceVerified=False)
    if [_sha(first), _sha(second)] != hashes:
        raise ValueError("Screenshot input changed during comparison")
    folder = _destination(args.get("dest"), (first, second))
    if folder is not None:
        enhanced = diff.point(lambda value: min(255, value * 4))
        overlay = current.copy()
        if bbox:
            left, top, right, bottom = bbox
            ImageDraw.Draw(overlay).rectangle((left, top, right-1, bottom-1), outline="red",
                                             width=max(2, min(current.size) // 300))
        exports = {}
        for name, image in (("difference_raw", diff), ("difference", enhanced),
                            ("current_with_change_bounds", overlay)):
            path = folder / (name + ".png")
            image.save(path)
            exports[name] = str(path)
        if montage:
            width, height = baseline.size
            panel = Image.new("RGB", (width * 3, height + 24), "white")
            draw = ImageDraw.Draw(panel)
            for i, (name, image) in enumerate((("First", baseline), ("Second", current),
                                               ("Difference x4", enhanced))):
                draw.text((i*width + 4, 6), name, fill="black")
                panel.paste(image, (i*width, 24))
            path = folder / "montage.png"
            panel.save(path)
            exports["montage"] = str(path)
        result["exports"] = exports
    return _finish(result, folder)
