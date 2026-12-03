# Source: pcyamzguy12138/weintek-hmi-mcp
"""Explicit BOOL state projection and optional same-origin PNG composition.

Composition produces ONE PNG per selected state, not native layer records.
Source image order is bottom-to-top. No offsets, sizes or state values inferred.
"""
import io

if __package__:
    from . import art_library, native
else:
    import art_library, native


MAX_PIXELS = 4_000_000


def selection(count, indices=None):
    if type(count) is not int or not 1 <= count <= 4096:raise ValueError("invalid source state count")
    if indices is None:
        if count != 2:raise ValueError("BOOL artwork requires exactly two states (two-state target); explicitly supply state_indices to project a multi/single-state resource")
        return [0,1]
    if (not isinstance(indices,list) or len(indices) != 2
            or any(type(i) is not int or not 0 <= i < count for i in indices)):
        raise ValueError("state_indices must contain exactly two in-range integer indexes (BOOL values 0, 1)")
    return list(indices)


def compose(pngs):
    if not pngs:raise ValueError("empty image layers")
    infos = [art_library._png(p) for p in pngs]
    if any(i["bitDepth"] != 8 for i in infos):raise ValueError("composite is qualified only for 8-bit PNG layers; no silent 16-bit conversion")
    sizes = {(i["width"],i["height"]) for i in infos}
    if len(sizes) != 1:raise ValueError("composite requires equal-size, same-origin PNG layers; no offsets or resize inferred")
    w,h = next(iter(sizes))
    if w*h > MAX_PIXELS:raise ValueError("composite exceeds 4 million pixel canvas budget")
    try:from PIL import Image
    except ImportError as exc:raise ValueError("layer_mode=composite requires optional Pillow on the consuming machine") from exc
    out = Image.new("RGBA",(w,h),(0,0,0,0))
    for png in pngs:
        with Image.open(io.BytesIO(png)) as im:
            out.alpha_composite(im.convert("RGBA"))
    stream = io.BytesIO();out.save(stream,format="PNG",compress_level=9)
    data = stream.getvalue();art_library._png(data)
    return data


def prepare(states,indices=None,layer_mode="reject"):
    """states is list[list[PNG bytes]]. Return two images and honest provenance."""
    if layer_mode not in ("reject","composite"):raise ValueError("layer_mode must be reject or composite")
    chosen = selection(len(states),indices);output = [];details = []
    for i in chosen:
        layers = states[i]
        if not layers:raise ValueError("selected state has no images")
        if len(layers) > 1 and layer_mode != "composite":
            raise ValueError("multiple PNG layers require explicit layer_mode=composite; native multilayer controls are not qualified")
        for layer in layers:art_library._png(layer)
        flat = layers[0] if len(layers) == 1 else compose(layers)
        output.append(flat)
        details.append(dict(sourceState=i,sourceImageSha256=[native.digest(p) for p in layers],
                            sourceLayerCount=len(layers),composited=len(layers)>1,outputSha256=native.digest(flat)))
    if len({(art_library._png(p)["width"],art_library._png(p)["height"]) for p in output}) != 1:
        raise ValueError("two imported states must have the same pixel size")
    return output,dict(sourceStateCount=len(states),stateIndices=chosen,layerMode=layer_mode,
                       layerOrder="FLBX order, bottom-to-top; equal-size origin (0,0)",
                       stateImages=details,nativeStateCount=2,nativeLayersPerState=1,
                       nativeMultilayerControl=False,nativeMultistateControl=False)
