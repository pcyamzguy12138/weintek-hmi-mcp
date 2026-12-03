# Source: pcyamzguy12138/weintek-hmi-mcp
"""Actual off/on/off crop, neighbour-pixel and explicitly pinned PNG checks."""
from pathlib import Path
import math
import re


def sample_background(image, rect):
    """Sample outside the inclusive object edge; require all eight independent pixels to agree."""
    l,t,r,b=box(rect,image.size);w,h=image.size
    points=[(x,y) for x in (l-2,(l+r)//2,r+2) for y in (t-2,(t+b)//2,b+2)
            if x!=(l+r)//2 or y!=(t+b)//2]
    if not all(0<=x<w and 0<=y<h for x,y in points):raise ValueError("Artwork touches canvas edge; specify the background RGB")
    colors={image.getpixel(p) for p in points}
    if len(colors)!=1:raise ValueError("Non-uniform artwork surround; specify the background RGB")
    return list(colors.pop())


def compose(glyph,size,background,fit):
    from PIL import Image,ImageChops
    if fit=="vendor-inclusive-premultiplied":
        glyph=glyph.resize(size,Image.Resampling.NEAREST)
        premul=Image.merge("RGB",glyph.convert("RGBa").split()[:3])
        back=Image.composite(Image.new("RGB",size,tuple(background)),Image.new("RGB",size),ImageChops.invert(glyph.getchannel("A")))
        return ImageChops.add(premul,back)
    if fit=="stretch":glyph=glyph.resize(size,Image.Resampling.BILINEAR)
    elif fit=="vendor-inclusive-nearest":
        glyph=glyph.resize((size[0]+1,size[1]+1),Image.Resampling.NEAREST).crop((0,0,*size))
    elif fit!="native" or glyph.size!=size:raise ValueError("Original glyph dimensions do not match explicit native fit")
    flat=Image.new("RGB",size,tuple(background));flat.paste(glyph,mask=glyph.getchannel("A"))
    return flat


def painted(rect,size,fit):
    l,t,r,b=box(rect,size)
    return box((l,t,r+1,b+1),size) if fit=="vendor-inclusive-premultiplied" else (l,t,r,b)


def observe_art(frames,rect,states,background,fit):
    """Separate independent visual observations, even when no tap changed the screen."""
    from PIL import Image,ImageChops
    from hashlib import sha256
    images=[]
    for path in frames:
        with Image.open(path) as image:images.append(image.convert("RGB"))
    if len(images)!=3 or len({im.size for im in images})!=1 or len(states)!=2:raise ValueError("Expected three frames and two states")
    bounds=box(rect,images[0].size);paint=painted(bounds,images[0].size,fit);crops=[im.crop(paint) for im in images]
    sampled=background=="sample-surround"
    rgb=sample_background(images[0],bounds) if sampled else background
    if not isinstance(rgb,list) or len(rgb)!=3 or any(type(x)!=int or not 0<=x<=255 for x in rgb):raise ValueError("Expected RGB background")
    refs=[]
    for s in states:
        path=Path(s["path"])
        if sha256(path.read_bytes()).hexdigest()!=s["sha256"]:raise ValueError("Original PNG differs from receipt")
        with Image.open(path) as img:
            if img.format!="PNG" or img.width*img.height>8_000_000:raise ValueError("Unsupported PNG")
            refs.append(compose(img.convert("RGBA"),crops[0].size,rgb,fit))
    exact=[[i for i,ref in enumerate(refs) if ImageChops.difference(im,ref).getbbox() is None] for im in crops]
    return dict(background=rgb,backgroundSource="uniform-surround" if sampled else "explicit",paintRect=list(paint),
                exactOriginalStates=exact,initialOffVerified=exact[0]==[0],middleOnVerified=exact[1]==[1],
                targetChangeBounds=ImageChops.difference(crops[0],crops[1]).getbbox(),
                frameChangeBounds=ImageChops.difference(images[0],images[1]).getbbox(),
                restoredFullFrame=ImageChops.difference(images[0],images[2]).getbbox() is None)


def box(value, size):
    if (not isinstance(value, (list, tuple)) or len(value) != 4 or
            any(type(v) is not int for v in value) or
            not 0 <= value[0] < value[2] <= size[0] or not 0 <= value[1] < value[3] <= size[1]):
        raise ValueError("Invalid evidence rectangle")
    return tuple(value)


def compare_states(frames, target, linked, dest, originals=None):
    from PIL import Image, ImageChops, ImageStat
    if __package__:
        from .vendor import sha256
    else:
        from vendor import sha256

    images = []
    for file in frames:
        with Image.open(file) as image:
            images.append(image.convert("RGB"))
    if len(images) != 3 or len({im.size for im in images}) != 1:
        raise ValueError("Need three actual same-size off/on/off frames")
    source_target = box(target,images[0].size)
    target = painted(source_target,images[0].size,originals.get("fit") if isinstance(originals,dict) else None)
    allowed = [target, *[box(b, images[0].size) for b in linked]]
    crops, outside = [], []
    for i, image in enumerate(images):
        file = Path(dest) / ("glyph-" + ("off", "on", "off-again")[i] + ".png")
        image.crop(target).save(file)
        crops.append(dict(path=str(file), sha256=sha256(file)))
    change = ImageChops.difference(images[0], images[1])
    restored = ImageChops.difference(images[0], images[2])
    for difference in (change, restored):
        masked = difference.copy()
        for rect in allowed:
            masked.paste((0, 0, 0), rect)
        outside.append(masked.getbbox())
    changed_target = change.crop(target).getbbox() is not None
    if not change.getbbox() or outside[0] or restored.getbbox() or outside[1]:
        raise ValueError("No state change, changed neighbour pixels, or off state was not exactly restored")
    result = dict(offOnOff=True, targetChanged=changed_target, neighboursUnchanged=True,
                  restoredExactly=True, changeBounds=list(change.getbbox()), crops=crops,
                  specifiedOriginalsVerified=False)
    if originals is not None:
        if not isinstance(originals, dict) or set(originals) != {"states", "rect", "background", "fit", "max_mean_error", "min_margin"}:
            raise ValueError("Original glyph contract requires states, rect, background, fit and error/margin bounds")
        states = originals["states"]
        if not isinstance(states, list) or len(states) != 2 or any(set(s) != {"path", "sha256"} for s in states):
            raise ValueError("Need two independently supplied SHA-pinned original PNG states")
        if (any(not isinstance(s["sha256"],str) or not re.fullmatch(r"[0-9a-fA-F]{64}",s["sha256"]) for s in states)
                or originals["fit"] not in ("native","stretch","vendor-inclusive-nearest","vendor-inclusive-premultiplied")
                or not isinstance(originals["background"],list) or len(originals["background"])!=3
                or any(type(v) is not int or not 0<=v<=255 for v in originals["background"])
                or any(type(originals[k]) not in (int,float) or not math.isfinite(originals[k]) for k in ("max_mean_error","min_margin"))
                or not 0<=originals["max_mean_error"]<=32 or not 0<originals["min_margin"]<=255):
            raise ValueError("Original glyph matching requires finite bounded error/margin and RGB values")
        rect = painted(originals["rect"], images[0].size, originals["fit"])
        if not (target[0]<=rect[0]<rect[2]<=target[2] and target[1]<=rect[1]<rect[3]<=target[3]):
            raise ValueError("Original glyph evidence must be inside the actual switch target")
        refs = []
        for state in states:
            file = Path(state["path"]).resolve(strict=True)
            if sha256(file).lower() != state["sha256"].lower():
                raise ValueError("Specified original PNG hash differs")
            with Image.open(file) as image:
                if image.format != "PNG":raise ValueError("Original must be PNG")
                if not 0<image.width*image.height<=8_000_000:raise ValueError("Original glyph is too large")
                glyph = image.convert("RGBA")
            size = (rect[2]-rect[0], rect[3]-rect[1])
            refs.append(compose(glyph,size,originals["background"],originals["fit"]))
        errors = [[sum(ImageStat.Stat(ImageChops.difference(im.crop(rect), ref)).mean)/3 for ref in refs]
                  for im in images]
        for scores, expected in zip(errors, (0, 1, 0)):
            if (scores[expected] > originals["max_mean_error"] or
                    scores[1-expected] - scores[expected] < originals["min_margin"]):
                raise ValueError("Full glyph crop does not distinguish the specified original states: " + repr(errors))
        result.update(specifiedOriginalsVerified=True, frameMeanErrors=errors, originalStates=states)
    return result
