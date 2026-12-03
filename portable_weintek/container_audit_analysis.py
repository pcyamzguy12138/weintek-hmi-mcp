# Source: pcyamzguy12138/weintek-hmi-mcp
"""Complete bounded payload inventories/deltas, reusing public recognizers."""
from collections import Counter
from difflib import SequenceMatcher
import math
import re

if __package__:
    from . import native_candidates as candidates,native
else:
    import native_candidates as candidates,native

MAX_STRINGS=200000
MAX_ASSETS=10000
MAX_BLOCKS=100000
ADDRESS=re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*(?:\[\d+\])?)+|(?:(?:LB|LW|RW|RW_A|EM|HDW|HLW|PLW|PLB)(?:_Bit)?-?\d+|[46]x-\d+#\d+))$",re.I)


def inventory(payload):
    markers=payload.count(candidates.CMTP_MARKER)
    if markers>MAX_STRINGS:raise ValueError("CString marker budget exceeded before inventory allocation")
    for count,_ in enumerate(candidates.ASCII_RE.finditer(payload),1):
        if count+markers>MAX_STRINGS:raise ValueError("String candidate budget exceeded before inventory allocation")
    structured=candidates._structured_string_records(payload)
    if len(structured)>MAX_STRINGS:raise ValueError("Structured field inventory exceeds the explicit audit budget")
    strings,total=candidates._payload_strings(payload,MAX_STRINGS+1,min_characters=0)
    if total>MAX_STRINGS:raise ValueError("String inventory exceeds the explicit audit budget")
    assets,scan=candidates._extract_assets(payload,MAX_ASSETS+1)
    if len(assets)>MAX_ASSETS:raise ValueError("Asset inventory exceeds the explicit audit budget; not a complete comparison")
    # The public carver is only a framed PNG/JPEG recognizer, not an image
    # decoder or proof that the image is used by an actual HMI object.
    public=[{k:v for k,v in asset.items() if k!="data"} for asset in assets]
    return dict(structured=structured,strings=strings,stringCount=total,assets=public,assetData=assets,assetScan=scan,
                pngCrcFailures=sum(a["type"]=="png" and not a["crc_valid"] for a in assets))


def entropy(data):
    return -sum((n/len(data))*math.log2(n/len(data)) for n in Counter(data).values()) if data else 0.


def profile_model(payload,items,limit):
    records=items["structured"];layouts=[];macros=[];addresses={};occurrences=Counter();counts=Counter(r["text"] for r in records)
    for i,record in enumerate(records):
        occurrence=occurrences[record["text"]];occurrences[record["text"]]+=1
        candidate=candidates._text_layout_candidate(payload,records,i)
        if candidate["recognized"]:
            layouts.append(dict(candidate,occurrence_index=occurrence,structured_match_count=counts[record["text"]]))
        if i+1<len(records):
            following=records[i+1]
            if following["record_offset"]==record["record_end_exclusive"] and following["text"].lstrip().startswith("macro_command"):
                macros.append(dict(name=record["text"],nameOffset=record["record_offset"],sourceOffset=following["record_offset"],
                    bodySha256=native.digest(following["text"].encode()),candidateOnly=True))
        if len(record["text"])<=256 and ADDRESS.fullmatch(record["text"]):
            addresses.setdefault(record["text"],[]).append(record["record_offset"])
    palettes=candidates._dynamic_image_palette_candidates(payload);navigation=candidates._navigation_target_candidates(payload)
    named=[dict(name=r["text"],offset=r["record_offset"]) for r in records if re.fullmatch(r"WINDOW_[0-9]+",r["text"],re.I)]
    rows={"textLayouts":layouts,"macroCandidates":macros,"standaloneAddressCandidates":[dict(address=k,offsets=v,fieldCount=len(v),candidateOnly=True) for k,v in sorted(addresses.items())],
          "palettes":palettes,"navigation":navigation,"sourceNamedWindows":named}
    return dict(counts={k:len(v) for k,v in rows.items()},items={k:v[:limit] for k,v in rows.items()},
        omitted={k:max(0,len(v)-limit) for k,v in rows.items()},unknownObjects="not inferred from signatures",
        runtimeEnrichment=False,officialWindowAuditEnrichment=False)


def same_offsets(before,after,limit):
    rows=[];count=changed=0;start=None;n=max(len(before),len(after))
    for i in range(n+1):
        different=i<n and (i>=min(len(before),len(after)) or before[i]!=after[i])
        if different:
            changed+=1
            if start is None:start=i
        elif start is not None:
            count+=1
            if len(rows)<limit:rows.append(dict(start=start,endExclusive=i,before=before[start:min(i,start+24)].hex(),after=after[start:min(i,start+24)].hex()))
            start=None
    prefix=0;tail=0
    while prefix<min(len(before),len(after)) and before[prefix]==after[prefix]:prefix+=1
    while tail<min(len(before),len(after))-prefix and before[-1-tail]==after[-1-tail]:tail+=1
    return dict(identical=before==after,sizeDelta=len(after)-len(before),commonPrefix=prefix,commonSuffix=tail,
        changedBytesAtSameOffsets=changed-abs(len(after)-len(before)),changedBytesIncludingSizeDelta=changed,
        rangeCount=count,ranges=rows,truncated=count>len(rows),
        alignment="same offsets, not semantic object identity")


def blocks(before,after,size,limit):
    counts=[(len(b)+size-1)//size for b in (before,after)]
    if max(counts)>MAX_BLOCKS:return dict(supported=False,reason="bounded block-alignment budget exceeded",blockSize=size,blockCounts=counts)
    a=[before[i:i+size] for i in range(0,len(before),size)];b=[after[i:i+size] for i in range(0,len(after),size)]
    opcodes=SequenceMatcher(None,a,b,autojunk=True).get_opcodes();changed=[];total=matching=0
    for tag,i,z,j,k in opcodes:
        if tag=="equal":matching+=z-i;continue
        total+=1
        if len(changed)<limit:changed.append(dict(operation=tag,beforeStart=i*size,beforeEnd=min(z*size,len(before)),afterStart=j*size,afterEnd=min(k*size,len(after))))
    return dict(supported=True,blockSize=size,blockCounts=counts,matchingBlocks=matching,changedRegionCount=total,
                changedRegions=changed,truncated=total>len(changed),note="fixed-size sequence alignment is not object alignment")


def counter_delta(a,b,limit):
    added=b-a;removed=a-b
    rows=lambda c:[dict(value=k,count=v) for k,v in sorted(c.items())]
    ar,rr=rows(added),rows(removed)
    return dict(addedCount=sum(added.values()),removedCount=sum(removed.values()),addedDistinct=len(ar),removedDistinct=len(rr),
                added=ar[:limit],removed=rr[:limit],truncated=len(ar)>limit or len(rr)>limit,countsComplete=True)


def diff(a,b,ai,bi,size,limit):
    structured=lambda inv:Counter(r["text"] for r in inv["structured"])
    ascii_=lambda inv:Counter(r["text"] for r in inv["strings"] if r["encoding"]=="ascii")
    assets=lambda inv:Counter(r["sha256"] for r in inv["assets"])
    text_sets_a=set(structured(ai));text_sets_b=set(structured(bi))
    asset_sets_a=set(assets(ai));asset_sets_b=set(assets(bi))
    return dict(payloadIdentical=a==b,sameOffsets=same_offsets(a,b,limit),blockAlignment=blocks(a,b,size,limit),
        structuredDelta=counter_delta(structured(ai),structured(bi),limit),asciiDelta=counter_delta(ascii_(ai),ascii_(bi),limit),
        assetDelta=counter_delta(assets(ai),assets(bi),limit),
        distinctTextDelta=dict(addedCount=len(text_sets_b-text_sets_a),removedCount=len(text_sets_a-text_sets_b),
            added=sorted(text_sets_b-text_sets_a)[:limit],removed=sorted(text_sets_a-text_sets_b)[:limit]),
        distinctAssetDelta=dict(addedSha256=sorted(asset_sets_b-asset_sets_a)[:limit],removedSha256=sorted(asset_sets_a-asset_sets_b)[:limit],
            addedCount=len(asset_sets_b-asset_sets_a),removedCount=len(asset_sets_a-asset_sets_b)),completeInventory=True)
